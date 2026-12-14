"""S3 domain services: resources, tunnels, storage, environments, runs, metrics, files and git."""

import json
import math
import signal
import hashlib
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
from yulong import execution, resources, transport
from yulong.core import Error, check, now, remote_path, settings
from yulong.orchestration import controller, queue
from yulong.workspace import bindings
from .store import change, clean, exact, get, remind, required, resolve, save, unpack

SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
SAFE_KEY = re.compile(r"^[A-Za-z0-9_.:/-]{1,64}$")
REMOTE_FS = r"""
def browse(q):
    root=Path(q["root"]).resolve()
    require(root==Path(q["root"]),"PATH_ESCAPE")
    target=(root/q["rel"]).resolve() if q.get("rel") else root
    require(target==root or root in target.parents,"PATH_ESCAPE")
    if q["op"]=="browse":
        require(target.is_dir(),"INVALID_DIRECTORY")
        entries=[]
        for p in sorted(target.iterdir(),key=lambda x:(not x.is_dir(),x.name.lower()))[:200]:
            if p.is_symlink():
                entries.append({"name":p.name,"kind":"symlink","size":0})
            else:
                st=p.stat()
                entries.append({"name":p.name,"kind":"dir" if p.is_dir() else "file","size":st.st_size})
        return {"root":str(root),"path":str(target),"entries":entries,"truncated":len(list(target.iterdir()))>200}
    if q["op"]=="preview":
        require(target.is_file() and not target.is_symlink(),"INVALID_FILE")
        size=target.stat().st_size
        if size>65536:
            return {"path":str(target),"size":size,"truncated":True,"content":None}
        return {"path":str(target),"size":size,"truncated":False,"content":target.read_bytes().decode("utf-8",errors="replace")}
    if q["op"]=="storage_check":
        require(root.is_dir(),"INVALID_DIRECTORY")
        disk=shutil.disk_usage(root)
        return {"ok":True,"writable":os.access(root,os.W_OK|os.X_OK),"free_bytes":disk.free,"total_bytes":disk.total}
OPS["browse"]=browse
OPS["preview"]=browse
OPS["storage_check"]=browse
"""


def ssh_profiles():
    cfg = os.getenv("YULONG_SSH_CONFIG")
    candidates = (
        [Path(cfg)]
        if cfg
        else [settings() / "ssh_config", Path.home() / ".ssh" / "config"]
    )
    aliases = []
    for path in candidates:
        if not path.is_file() or path.is_symlink():
            continue
        try:
            for line in path.read_text(errors="replace").splitlines():
                line = line.strip()
                if line.lower().startswith("host ") and not line.startswith("#"):
                    for token in line.split()[1:]:
                        if (
                            "*" not in token
                            and "?" not in token
                            and not token.startswith("!")
                        ):
                            if token not in aliases:
                                aliases.append(token)
        except OSError:
            continue
    return aliases


def _resource_view(db, r):
    prof = json.loads(r["profile_summary"]) if r["profile_summary"] else {}
    return dict(**r, **queue.budget(db, r["id"]), profile=prof)


def connect_server(db, q):
    alias = required(q, "alias")
    ssh_alias = clean(q.get("ssh_alias", ""), 253).strip() or None
    host = clean(q.get("host", ""), 253).strip() or None
    user = clean(q.get("user", ""), 128).strip() or None
    port = int(q["port"]) if q.get("port") not in (None, "") else None
    key_file = clean(q.get("identity_file", ""), 512).strip() or None
    r = resources.register(
        db,
        alias,
        ssh_alias=ssh_alias,
        host=host,
        port=port,
        user=user,
        provider=q.get("provider") or "ssh",
        instance=q.get("instance") or None,
        identity_file=key_file,
    )
    if q.get("inspect", True):
        try:
            r = resources.inspect_resource(db, r["id"])
            with db.tx():
                resolve(db, r["id"], "Resource unreachable", "connected")
        except Error as exc:
            with db.tx():
                db.event("resource", r["id"], "connect_failed", "error", code=exc.code)
                remind(db, None, r["id"], "Resource unreachable")
            raise
    return _resource_view(db, r)


def probe_resource(db, q):
    rid = required(q, "id")
    try:
        r = resources.inspect_resource(db, rid)
        with db.tx():
            resolve(db, r["id"], "Resource unreachable", "probed")
        return _resource_view(db, r)
    except Error as exc:
        with db.tx():
            db.event("resource", rid, "probe_failed", "error", code=exc.code)
            remind(db, None, rid, "Resource unreachable")
        raise


def resource_slots(db, q):
    rid = required(q, "id")
    return queue.capacity(db, rid, int(q["slots"]))


def release_resource(db, q):
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    rid = required(q, "id")
    return _resource_view(db, resources.mark(db, rid, "released"))


def storage(db, q):
    name = required(q, "name")
    kind = q.get("storage_kind") or "local"
    check(kind in ("local", "remote"), "INVALID_STORAGE")
    rid = q.get("resource_id") or None
    path_str = clean(q.get("path", ""), 1024).strip()
    check(path_str, "INVALID_PATH")
    if kind == "local":
        p = Path(path_str).expanduser()
        check(
            p.is_absolute() and p.is_dir() and not p.is_symlink(), "INVALID_DIRECTORY"
        )
        path_str = str(p.resolve())
        rid = None
    else:
        check(rid, "RESOURCE_REQUIRED")
        resources.active(db, rid, False)
        remote_path(path_str)
    return save(
        db,
        "storage",
        None,
        name,
        "Available",
        dict(
            storage_kind=kind, resource_id=rid, path=path_str, capabilities="Not tested"
        ),
    )


def test_storage(db, q):
    sid = required(q, "id")
    st = get(db, "storage", sid, None)
    check(st["state"] != "Unregistered", "STORAGE_UNAVAILABLE")
    if st["storage_kind"] == "local":
        p = Path(st["path"])
        check(p.is_dir() and not p.is_symlink(), "MISSING")
        disk = shutil.disk_usage(p)
        info = dict(
            ok=True,
            writable=os.access(p, os.W_OK | os.X_OK),
            free_bytes=disk.free,
            total_bytes=disk.total,
        )
    else:
        info = resources.call(
            db, st["resource_id"], "storage_check", REMOTE_FS, root=st["path"]
        )
    with db.tx():
        return change(
            db,
            st,
            q,
            "probe",
            "Available" if info.get("ok") else "Unreachable",
            checked_at=now(),
            writable=info.get("writable"),
            free_bytes=info.get("free_bytes"),
            total_bytes=info.get("total_bytes"),
        )


def unregister_storage(db, q):
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    st = get(db, "storage", required(q, "id"), None)
    return change(db, st, q, "unregister", "Unregistered")


def _process_identity(pid):
    if not isinstance(pid, int) or pid <= 1:
        return None
    root = Path("/proc") / str(pid)
    try:
        if root.stat().st_uid != os.getuid() or (root / "exe").resolve().name != "ssh":
            return None
        started = (root / "stat").read_text().rsplit(")", 1)[-1].split()[19]
        boot = Path("/proc/sys/kernel/random/boot_id").read_bytes()
        return hashlib.sha256(
            boot + started.encode() + (root / "cmdline").read_bytes()
        ).hexdigest()
    except (OSError, IndexError):
        return None


def _stop_owned(t):
    check(
        t.get("owner")
        and hasattr(os, "pidfd_open")
        and hasattr(signal, "pidfd_send_signal"),
        "OWNERSHIP_UNKNOWN",
    )
    with os.fdopen(os.pidfd_open(t["pid"]), "rb", buffering=0) as handle:
        check(_process_identity(t["pid"]) == t["owner"], "OWNERSHIP_UNKNOWN")
        signal.pidfd_send_signal(handle.fileno(), signal.SIGTERM)


def tunnel(db, q):
    action = q.get("action") or "create"
    if action == "create":
        rid = required(q, "resource_id")
        resources.active(db, rid)
        local_port = int(q["local_port"])
        remote_port = int(q["remote_port"])
        check(1024 <= local_port <= 65535 and 1 <= remote_port <= 65535, "INVALID_PORT")
        mode = q.get("mode") or "local"
        check(mode in ("local", "reverse"), "INVALID_TUNNEL")
        rhost = clean(q.get("remote_host") or "127.0.0.1", 128).strip()
        check(re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", rhost), "INVALID_ENDPOINT")
        with db.tx():
            return save(
                db,
                "tunnel",
                None,
                required(q, "name"),
                "Stopped",
                dict(
                    resource_id=rid,
                    mode=mode,
                    bind_addr="127.0.0.1",
                    local_port=local_port,
                    remote_host=rhost,
                    remote_port=remote_port,
                    pid=None,
                ),
            )
    t = get(db, "tunnel", required(q, "id"), None)
    check(t["revision"] == q.get("base"), "REVISION_CONFLICT")
    if action == "status":
        state = "Stopped"
        if t.get("pid") and Path("/proc", str(t["pid"])).exists():
            state = (
                "Process observed"
                if t.get("owner") and t["owner"] == _process_identity(t["pid"])
                else "Ownership unknown"
            )
        with db.tx():
            return change(
                db,
                get(db, "tunnel", t["id"], None),
                q,
                "status",
                state,
                pid=None if state == "Stopped" else t["pid"],
                observed_at=now(),
            )
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    if action == "start":
        check(not t.get("pid"), "TUNNEL_ACTIVE")
        check(
            t["mode"] == "local"
            and hasattr(os, "pidfd_open")
            and hasattr(signal, "pidfd_send_signal"),
            "UNSUPPORTED_TUNNEL",
        )
        _, ep = resources.active(db, t["resource_id"])
        resources.call(db, t["resource_id"], "identity")
        spec = (
            f"{t['bind_addr']}:{t['local_port']}:{t['remote_host']}:{t['remote_port']}"
        )
        key = ep.get("credential_ref")
        argv = [
            "ssh",
            "-oControlPath=none",
            "-oClearAllForwardings=no",
            *transport.base()[1:],
            "-N",
            "-oExitOnForwardFailure=yes",
            "-L",
            spec,
            *(["-oIdentitiesOnly=yes", "-i", key] if key else []),
            *transport.destination(ep),
        ]
        with db.tx():
            t = get(db, "tunnel", t["id"], None)
            check(t["revision"] == q["base"], "REVISION_CONFLICT")
            with open(os.devnull, "wb") as dev:
                proc = subprocess.Popen(
                    argv,
                    stdin=subprocess.DEVNULL,
                    stdout=dev,
                    stderr=dev,
                    start_new_session=True,
                )
            try:
                proc.wait(timeout=1.2)
                raise Error("TUNNEL_START_FAILED")
            except subprocess.TimeoutExpired:
                owner = _process_identity(proc.pid)
                if not owner:
                    proc.terminate()
                    raise Error("OWNERSHIP_UNKNOWN")
            try:
                return change(
                    db,
                    t,
                    q,
                    "start",
                    "Process observed",
                    owner=owner,
                    pid=proc.pid,
                    started_at=now(),
                )
            except BaseException:
                proc.terminate()
                raise
    if action == "stop":
        with db.tx():
            t = get(db, "tunnel", t["id"], None)
            check(t["revision"] == q["base"], "REVISION_CONFLICT")
            if t.get("pid"):
                _stop_owned(t)
            return change(db, t, q, "stop", "Stop requested", ended_at=now())
    check(False, "UNKNOWN_ACTION")


def environment(db, pid, q):
    exact(db, pid)
    name = required(q, "name")
    rid = q.get("resource_id") or None
    workdir = clean(q.get("workdir", ""), 1024).strip()
    check(workdir, "INVALID_DIRECTORY")
    py = clean(q.get("python_path", ""), 512).strip() or None
    cfg = clean(q.get("config_path", ""), 256).strip() or None
    pkgs = [
        x.strip() for x in clean(q.get("packages", ""), 512).split(",") if x.strip()
    ]
    binding_id = None
    if rid:
        resources.active(db, rid, False)
        remote_path(workdir)
        b = bindings.bind(db, pid, rid, workdir, q.get("role") or "workspace")
        binding_id = b["id"]
    else:
        p = Path(workdir).expanduser()
        check(
            p.is_absolute() and p.is_dir() and not p.is_symlink(), "INVALID_DIRECTORY"
        )
        workdir = str(p.resolve())
        b = bindings.bind(db, pid, None, workdir, q.get("role") or "workspace")
        binding_id = b["id"]
    with db.tx():
        has_default = db.rows(
            "SELECT id FROM record WHERE kind='environment' AND project_id=? AND state='Active' AND json_extract(details,'$.default')=1",
            pid,
        )
        return save(
            db,
            "environment",
            pid,
            name,
            "Active",
            dict(
                resource_id=rid,
                binding_id=binding_id,
                workdir=workdir,
                python_path=py,
                config_path=cfg,
                packages=pkgs,
                role=q.get("role") or "workspace",
                default=not has_default,
                readiness="unknown",
                checks=[],
            ),
        )


def default_env(db, pid, q):
    env = get(db, "environment", required(q, "id"), pid)
    check(env["state"] == "Active", "ENVIRONMENT_UNAVAILABLE")
    for row in db.rows(
        "SELECT * FROM record WHERE kind='environment' AND project_id=? AND id IS NOT ?",
        pid,
        env["id"],
    ):
        other = unpack(row)
        if other.get("default"):
            change(
                db,
                other,
                dict(base=other["revision"]),
                "unset_default",
                other["state"],
                default=False,
            )
    return change(db, env, q, "set_default", "Active", default=True)


def detach_env(db, pid, q):
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    env = get(db, "environment", required(q, "id"), pid)
    return change(db, env, q, "detach", "Detached", default=False)


def readiness(db, pid, q):
    env = get(db, "environment", required(q, "id"), pid)
    check(env["state"] == "Active", "ENVIRONMENT_UNAVAILABLE")
    checks = []
    ts = now()
    rid = env.get("resource_id")
    if rid:
        try:
            r = resources.inspect_resource(db, rid)
            checks.append(
                dict(
                    item="SSH & Identity",
                    status="ready",
                    detail=r["alias"],
                    checked_at=ts,
                )
            )
        except Error as exc:
            checks.append(
                dict(
                    item="SSH & Identity",
                    status="blocked",
                    detail=exc.code,
                    checked_at=ts,
                )
            )
            with db.tx():
                return change(
                    db,
                    env,
                    q,
                    "readiness",
                    env["state"],
                    readiness="blocked",
                    checks=checks,
                    checked_at=ts,
                )
    else:
        checks.append(
            dict(item="Local Host", status="ready", detail="local", checked_at=ts)
        )
    b = db.get("binding", env["binding_id"]) if env.get("binding_id") else None
    if env.get("python_path") and b:
        try:
            prof = bindings.observe(
                db,
                b,
                env["python_path"],
                env.get("config_path"),
                env.get("packages") or (),
            )
            checks.append(
                dict(
                    item="Directory & Writable",
                    status="ready" if prof.get("writable") else "blocked",
                    detail=env["workdir"],
                    checked_at=ts,
                )
            )
            git_status = (
                "ready"
                if prof.get("git_commit") and not prof.get("dirty")
                else "unknown"
            )
            checks.append(
                dict(
                    item="Git / Code",
                    status=git_status,
                    detail=prof.get("git_commit") or "non-git",
                    checked_at=ts,
                )
            )
            pkg_ok = all((prof.get("environment") or {}).get("packages", {}).values())
            checks.append(
                dict(
                    item="Python & Packages",
                    status="ready" if pkg_ok else "blocked",
                    detail=env["python_path"],
                    checked_at=ts,
                )
            )
        except Error as exc:
            checks.append(
                dict(
                    item="Workspace & Python",
                    status="blocked",
                    detail=exc.code,
                    checked_at=ts,
                )
            )
    else:
        if rid:
            try:
                st = resources.call(
                    db, rid, "storage_check", REMOTE_FS, root=env["workdir"]
                )
                checks.append(
                    dict(
                        item="Directory & Writable",
                        status="ready" if st.get("writable") else "blocked",
                        detail=env["workdir"],
                        checked_at=ts,
                    )
                )
            except Error as exc:
                checks.append(
                    dict(
                        item="Directory & Writable",
                        status="blocked",
                        detail=exc.code,
                        checked_at=ts,
                    )
                )
        else:
            p = Path(env["workdir"])
            ok = p.is_dir() and not p.is_symlink() and os.access(p, os.W_OK | os.X_OK)
            checks.append(
                dict(
                    item="Directory & Writable",
                    status="ready" if ok else "blocked",
                    detail=env["workdir"],
                    checked_at=ts,
                )
            )
    overall = "blocked" if any(c["status"] == "blocked" for c in checks) else "ready"
    with db.tx():
        return change(
            db,
            env,
            q,
            "readiness",
            env["state"],
            readiness=overall,
            checks=checks,
            checked_at=ts,
        )


def execution_record(db, pid, q):
    if pid:
        exact(db, pid)
    name = required(q, "name")
    for key, kind in (
        ("task_id", "task"),
        ("session_id", "session"),
        ("experiment_id", "experiment"),
    ):
        if q.get(key):
            check(pid, "PROJECT_REQUIRED")
            if kind == "experiment" and db.rows(
                "SELECT e.id FROM experiment e JOIN task t ON t.id=e.task_id WHERE e.id=? AND t.project_id=?",
                q[key],
                pid,
            ):
                continue
            get(db, kind, q[key], pid)
    if q.get("resource_id"):
        resources.active(db, q["resource_id"], False)
    exec_kind = q.get("exec_kind") or "Compute"
    check(exec_kind in ("Agent", "Compute", "Infrastructure"), "INVALID_EXECUTION")
    state = q.get("state") or "Running"
    check(
        state
        in (
            "Queued",
            "Starting",
            "Running",
            "Paused",
            "Succeeded",
            "Failed",
            "Canceled",
            "Unknown",
        )
    )
    return save(
        db,
        "execution",
        pid,
        name,
        state,
        dict(
            exec_kind=exec_kind,
            task_id=q.get("task_id") or None,
            experiment_id=q.get("experiment_id") or None,
            session_id=q.get("session_id") or None,
            resource_id=q.get("resource_id") or None,
            executor=clean(q.get("executor") or "external", 128),
            source="manual",
            observation="declared",
            external_id=clean(q.get("external_id") or "", 128) or None,
            log_path=clean(q.get("log_path") or "", 512) or None,
            started_at=now(),
        ),
    )


def bind_execution(db, pid, q):
    exact(db, pid)
    row = db.one(
        "SELECT * FROM record WHERE id=? AND kind='execution'", required(q, "id")
    )
    ex = unpack(row)
    check(not ex["project_id"], "ALREADY_BOUND")
    for key, kind in (
        ("task_id", "task"),
        ("experiment_id", "experiment"),
        ("session_id", "session"),
    ):
        if ex.get(key):
            get(db, kind, ex[key], pid)
    if q.get("task_id"):
        get(db, "task", q["task_id"], pid)
    old = ex["revision"]
    check(old == q.get("base"), "REVISION_CONFLICT", current=old)
    ex_copy = dict(ex, project_id=pid, task_id=q.get("task_id") or ex.get("task_id"))
    return save(
        db,
        "execution",
        pid,
        ex["name"],
        ex["state"],
        {
            k: v
            for k, v in ex_copy.items()
            if k
            not in (
                "id",
                "kind",
                "project_id",
                "name",
                "state",
                "revision",
                "created_at",
                "updated_at",
            )
        },
        ex,
        old,
        "bind",
    )


def cancel_execution(db, q):
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    oid = required(q, "id")
    runs = db.rows("SELECT * FROM run WHERE id=?", oid)
    if runs:
        r = runs[0]
        check(r["kind"] == "managed", "MANUAL_RUN")
        att = db.rows(
            "SELECT * FROM attempt WHERE run_id=? AND finished_at IS NULL", oid
        )
        if att:
            return controller.cancel(db, att[0]["item_id"], True)
        return execution.refresh(db, oid, "cancel")
    check(False, "UNCONTROLLABLE_EXECUTION")


def execution_logs(db, q):
    oid = required(q, "id")
    tail = min(200, max(1, int(q.get("tail", 100))))
    runs = db.rows("SELECT * FROM run WHERE id=?", oid)
    if runs and runs[0]["kind"] == "managed":
        return execution.logs(db, oid, tail)
    rows = db.rows("SELECT * FROM record WHERE id=? AND kind='execution'", oid)
    if rows:
        ex = unpack(rows[0])
        lp = ex.get("log_path")
        if lp:
            p = Path(lp).expanduser()
            if p.is_file() and not p.is_symlink():
                with p.open("rb") as f:
                    f.seek(max(0, p.stat().st_size - 32768))
                    raw = f.read(32768)
                lines = raw.decode(errors="replace").splitlines()[-tail:]
                return dict(
                    lines=lines, truncated=p.stat().st_size > 32768, source="local_file"
                )
    return dict(lines=[], truncated=False, source="unavailable")


def experiment(db, pid, q):
    exact(db, pid)
    if q.get("action") == "archive":
        exp = get(db, "experiment", required(q, "id"), pid)
        return change(db, exp, q, "archive", "Archived")
    name = required(q, "name")
    for key, kind in (
        ("task_id", "task"),
        ("hypothesis_ref", "knowledge"),
        ("baseline_id", "experiment"),
    ):
        if q.get(key):
            get(db, kind, q[key], pid)
    return save(
        db,
        "experiment",
        pid,
        name,
        "Active",
        dict(
            task_id=q.get("task_id") or None,
            hypothesis_ref=q.get("hypothesis_ref") or None,
            baseline_id=q.get("baseline_id") or None,
            tags=clean(q.get("tags", ""), 256),
            config_summary=clean(q.get("config", ""), 4096),
        ),
    )


def register_run(db, pid, q):
    exact(db, pid)
    if q.get("environment_id"):
        check(
            get(db, "environment", q["environment_id"], pid)["state"] == "Active",
            "ENVIRONMENT_UNAVAILABLE",
        )
    eid = q.get("experiment_id") or None
    if eid:
        if not db.rows(
            "SELECT e.id FROM experiment e JOIN task t ON t.id=e.task_id WHERE e.id=? AND t.project_id=?",
            eid,
            pid,
        ):
            get(db, "experiment", eid, pid)
    tid = q.get("task_id") or None
    if tid:
        get(db, "task", tid, pid)
    return save(
        db,
        "execution",
        pid,
        required(q, "name"),
        q.get("state") or "Running",
        dict(
            exec_kind="Compute",
            experiment_id=eid,
            task_id=tid,
            environment_id=q.get("environment_id") or None,
            executor=clean(q.get("executor") or "external", 128),
            source="manual",
            observation="declared",
            progress=q.get("progress") or None,
            log_path=clean(q.get("log_path") or "", 512) or None,
            started_at=now(),
        ),
    )


def _insert_metric(db, pid, rid, name, step, val, unit, split, source, ts):
    check(SAFE_KEY.fullmatch(name), "INVALID_METRIC")
    s, v = float(step), float(val)
    check(math.isfinite(s) and math.isfinite(v), "INVALID_METRIC")
    db.conn.execute(
        "INSERT INTO metric VALUES(?,?,?,?,?,?,?,?,?)",
        (pid, rid, name, s, v, unit or None, split or None, source, ts),
    )


def ingest_metrics(db, pid, q):
    exact(db, pid)
    rid = required(q, "run_id")
    if not db.rows(
        "SELECT r.id FROM run r JOIN task t ON t.id=r.task_id WHERE r.id=? AND t.project_id=?",
        rid,
        pid,
    ):
        check(get(db, "execution", rid, pid)["exec_kind"] == "Compute", "INVALID_RUN")
    ts = now()
    count = 0
    if q.get("path"):
        p = Path(clean(q["path"], 1024)).expanduser()
        check(
            p.is_file() and not p.is_symlink() and p.stat().st_size <= 2097152,
            "INVALID_FILE",
        )
        lines = p.read_text(errors="replace").splitlines()[-2000:]
        for line in lines:
            if not line.strip():
                continue
            obj = json.loads(line)
            check(isinstance(obj, dict) and "step" in obj, "INVALID_METRIC")
            step = obj["step"]
            unit = clean(str(obj.get("unit", "")), 32)
            split = clean(str(obj.get("split", "")), 32)
            for k, val in obj.items():
                if k in ("step", "unit", "split", "time", "ts", "epoch"):
                    continue
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    _insert_metric(db, pid, rid, k, step, val, unit, split, "jsonl", ts)
                    count += 1
    else:
        _insert_metric(
            db,
            pid,
            rid,
            required(q, "name"),
            q["step"],
            q["value"],
            clean(q.get("unit", ""), 32),
            clean(q.get("split", ""), 32),
            "manual",
            ts,
        )
        count = 1
    db.event("run", rid, "metrics_ingested", project_id=pid, count=count)
    return dict(run_id=rid, count=count, observed_at=ts)


def compare_metrics(db, pid):
    rows = db.rows(
        """SELECT run_id,name,step,value,unit,split,source,observed_at FROM
        (SELECT * FROM metric WHERE project_id=? ORDER BY rowid DESC LIMIT 2001)
        ORDER BY name,step""",
        pid,
    )
    return dict(points=rows[:2000], truncated=len(rows) > 2000)


def run_metrics(db, pid, q):
    exact(db, pid)
    rid = required(q, "run_id")
    if not db.rows(
        "SELECT r.id FROM run r JOIN task t ON t.id=r.task_id WHERE r.id=? AND t.project_id=?",
        rid,
        pid,
    ):
        check(get(db, "execution", rid, pid)["exec_kind"] == "Compute", "INVALID_RUN")
    rows = db.rows(
        "SELECT name,step,value,unit,split,source,observed_at FROM metric WHERE project_id=? AND run_id=? ORDER BY name,step LIMIT 2000",
        pid,
        rid,
    )
    return dict(run_id=rid, points=rows)


def _authorized_root(db, pid, q):
    if q.get("environment_id"):
        env = get(db, "environment", q["environment_id"], pid)
        check(env["state"] == "Active", "ENVIRONMENT_UNAVAILABLE")
        return env.get("resource_id"), env["workdir"]
    if q.get("storage_id"):
        st = get(db, "storage", q["storage_id"], None)
        check(st["state"] != "Unregistered", "STORAGE_UNAVAILABLE")
        return st.get("resource_id"), st["path"]
    proj = get(db, "project", pid, pid)
    check(proj["state"] != "Unregistered" and proj.get("root"), "ROOT_NOT_CONFIGURED")
    return proj.get("resource_id"), proj["root"]


def browse_files(db, pid, q):
    exact(db, pid)
    rid, root_str = _authorized_root(db, pid, q)
    rel = clean(q.get("rel", ""), 512).strip()
    op = "preview" if q["op"] == "preview_file" else "browse"
    if rid:
        return resources.call(db, rid, op, REMOTE_FS, root=root_str, rel=rel)
    root = Path(root_str).resolve()
    check(root == Path(root_str), "PATH_ESCAPE")
    target = (root / rel).resolve() if rel else root
    check(target == root or root in target.parents, "PATH_ESCAPE")
    if op == "browse":
        check(target.is_dir(), "INVALID_DIRECTORY")
        all_items = sorted(
            target.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())
        )
        entries = [
            dict(
                name=p.name,
                kind="symlink" if p.is_symlink() else "dir" if p.is_dir() else "file",
                size=0 if p.is_symlink() else p.stat().st_size,
            )
            for p in all_items[:200]
        ]
        return dict(
            root=str(root),
            path=str(target),
            entries=entries,
            truncated=len(all_items) > 200,
        )
    check(target.is_file() and not target.is_symlink(), "INVALID_FILE")
    size = target.stat().st_size
    if size > 65536:
        return dict(path=str(target), size=size, truncated=True, content=None)
    return dict(
        path=str(target),
        size=size,
        truncated=False,
        content=target.read_bytes().decode("utf-8", errors="replace"),
    )


def git_diff(db, pid, q):
    exact(db, pid)
    rid, root_str = _authorized_root(db, pid, q)
    if rid:
        return dict(
            git=False,
            status="Remote git diff requires workspace snapshot",
            root=root_str,
        )
    root = Path(root_str).resolve()
    check(root == Path(root_str), "PATH_ESCAPE")
    if not (root / ".git").exists():
        return dict(git=False, status="Git not initialized", root=str(root))
    out = {}
    for key, argv in [
        ("status", ["git", "status", "--short"]),
        ("log", ["git", "log", "-n", "10", "--oneline"]),
        ("diff", ["git", "diff", "--no-ext-diff", "--no-textconv"]),
    ]:
        p = subprocess.run(
            [
                "git",
                "-c",
                "core.fsmonitor=false",
                "-c",
                "core.hooksPath=/dev/null",
                *argv[1:],
            ],
            cwd=root,
            capture_output=True,
            timeout=6,
        )
        raw = p.stdout[:65536]
        out[key] = raw.decode(errors="replace")
        if key == "diff":
            out["truncated"] = len(p.stdout) > 65536
    return dict(git=True, root=str(root), **out)


def terminal_target(db, pid, q):
    env_id = q.get("environment_id")
    rid = q.get("resource_id")
    workdir = None
    if env_id:
        env = get(db, "environment", env_id, pid)
        check(env["state"] == "Active", "ENVIRONMENT_UNAVAILABLE")
        rid = env.get("resource_id")
        workdir = env["workdir"]
    elif pid and not rid:
        proj = get(db, "project", pid, pid)
        rid = proj.get("resource_id")
        check(proj["state"] != "Unregistered", "PROJECT_UNAVAILABLE")
        workdir = proj.get("root") or str(Path.home())
    if not rid:
        wd = workdir or str(Path.home())
        p = Path(wd).expanduser()
        check(p.is_dir() and not p.is_symlink(), "INVALID_DIRECTORY")
        shell_bin = os.environ.get("SHELL") or "/bin/sh"
        return dict(
            mode="local",
            label=f"{get(db, 'project', pid, pid)['name'] if pid else 'Global'} · local · {p.name or '/'}",
            cwd=str(p.resolve()),
            argv=[shell_bin, "-i"],
        )
    r, ep = resources.active(db, rid)
    resources.call(db, rid, "identity")
    base_cmd = [x for x in transport.base() if x != "-T"]
    key = ep.get("credential_ref")
    identity = ["-oIdentitiesOnly=yes", "-i", key] if key else []
    wd = workdir or "~"
    remote_cmd = (
        f"cd -- {shlex.quote(wd)} && exec ${{SHELL:-/bin/sh}} -il"
        if workdir
        else "exec ${SHELL:-/bin/sh} -il"
    )
    argv = [*base_cmd, "-tt", *identity, *transport.destination(ep), remote_cmd]
    pname = get(db, "project", pid, pid)["name"] if pid else "Global"
    return dict(
        mode="remote",
        resource_id=r["id"],
        label=f"{pname} · {r['alias']} · {wd}",
        cwd=str(Path.home()),
        argv=argv,
    )
