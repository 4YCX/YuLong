"""S4 AI service registry, explicit capability matrix, permission preview and handoff delivery."""

from pathlib import Path
import shutil
import subprocess
import os
import re
from yulong.core import check, now, dump, uid
from .store import digest
from . import memory
from .store import change, clean, exact, get, required, save

CAPABILITIES = (
    "launch",
    "sendPrompt",
    "stream",
    "resume",
    "readHistory",
    "cancel",
    "toolApproval",
    "usage",
    "remote",
)

ADAPTERS = {
    "l0-external": dict(
        provider="External / Manual",
        level="L0",
        binary=None,
        notes="Generic external launcher or manual handoff package workflow.",
    ),
    "codex-cli": dict(
        provider="OpenAI Codex CLI",
        level="L0",
        binary="codex",
        notes="Local CLI probe only; capabilities remain explicit per-environment.",
    ),
    "kimi-cli": dict(
        provider="Kimi Code CLI",
        level="L0",
        binary="kimi",
        notes="Local CLI probe only; capabilities remain explicit per-environment.",
    ),
    "antigravity-app": dict(
        provider="Antigravity",
        level="L0",
        binary="antigravity",
        notes="External desktop app / CLI reference; never reads internal chat history.",
    ),
}


def _probe_binary(exe):
    ts = now()
    if not exe:
        return dict(found=False, path=None, version=None, checked_at=ts, exit_code=None)
    missing = dict(found=False, path=None, version=None, checked_at=ts, exit_code=None)
    resolved = shutil.which(exe)
    if not resolved or not os.path.isabs(resolved):
        return missing
    try:
        p = Path(resolved).resolve(strict=True)
        identity = p.stat()
        if (
            not p.is_file()
            or identity.st_mode & 0o022
            or identity.st_uid not in (0, os.getuid())
        ):
            return missing
    except (RuntimeError, OSError):
        return missing
    return dict(
        found=True,
        path=str(p),
        version=None,
        checked_at=ts,
        exit_code=None,
        identity=[
            identity.st_dev,
            identity.st_ino,
            identity.st_size,
            identity.st_mtime_ns,
            identity.st_mode,
        ],
    )


def _capabilities(adapter_id, probe):
    ts = probe["checked_at"]
    launch_ok = bool(probe["found"])
    matrix = {}
    for cap in CAPABILITIES:
        if cap == "launch":
            matrix[cap] = dict(
                state="supported" if launch_ok else "unsupported",
                source="local_probe" if probe["path"] else "config",
                checked_at=ts,
                reason="Executable verified locally"
                if launch_ok
                else "Executable not found or not configured",
            )
        else:
            matrix[cap] = dict(
                state="unsupported" if adapter_id == "l0-external" else "unknown",
                source="adapter_contract",
                checked_at=ts,
                reason="L0 external mode: manual handoff/open external only",
            )
    return matrix


def available_adapters():
    rows = []
    for aid, meta in ADAPTERS.items():
        probe = _probe_binary(meta["binary"])
        rows.append(
            dict(
                id=aid,
                kind="adapter",
                name=aid,
                provider=meta["provider"],
                level=meta["level"],
                detected=probe["found"],
                executable_path=probe["path"],
                version=probe["version"],
                notes=meta["notes"],
                state="Available" if probe["found"] else "Manual",
                updated_at=probe["checked_at"],
            )
        )
    return rows


def register_service(db, q):
    adapter_id = required(q, "adapter_id")
    check(adapter_id in ADAPTERS, "UNKNOWN_ADAPTER")
    name = required(q, "name")
    provider = clean(q.get("provider") or ADAPTERS[adapter_id]["provider"], 128).strip()
    exe = (
        clean(
            q.get("executable_path") or (ADAPTERS[adapter_id]["binary"] or ""), 512
        ).strip()
        or None
    )
    cred_ref = clean(q.get("credential_ref") or "", 256).strip() or None
    check(
        not cred_ref or re.fullmatch(r"[A-Z_][A-Z0-9_]{0,63}", cred_ref),
        "INVALID_CREDENTIAL_REF",
    )
    check(
        not exe or "/" not in exe or Path(exe).is_absolute(), "ABSOLUTE_PATH_REQUIRED"
    )
    probe = _probe_binary(exe)
    caps = _capabilities(adapter_id, probe)
    health = (
        "Ready"
        if probe["found"]
        else ("Manual" if adapter_id == "l0-external" and not exe else "Setup needed")
    )
    auth_state = q.get("auth_state") or "Unknown"
    check(
        auth_state in ("Unknown", "UserManaged", "Missing", "Authenticated"),
        "INVALID_AUTH_STATE",
    )
    return save(
        db,
        "service",
        None,
        name,
        "Active",
        dict(
            adapter_id=adapter_id,
            provider=provider,
            level=ADAPTERS[adapter_id]["level"],
            executable_path=probe["path"] or exe,
            version=probe["version"],
            credential_ref=cred_ref,
            auth_state=auth_state,
            auth_source="user",
            health=health,
            capabilities=caps,
            usage=dict(state="unknown", note=None, source=None, updated_at=None),
            diagnostics=dict(last_probe=probe),
        ),
    )


def probe_service(db, q):
    svc = get(db, "service", required(q, "id"), None)
    exe = svc.get("executable_path") or ADAPTERS.get(svc["adapter_id"], {}).get(
        "binary"
    )
    probe = _probe_binary(exe)
    caps = _capabilities(svc["adapter_id"], probe)
    health = (
        "Ready"
        if probe["found"]
        else (
            "Manual"
            if svc["adapter_id"] == "l0-external" and not exe
            else "Setup needed"
        )
    )
    return change(
        db,
        svc,
        q,
        "probe",
        svc["state"],
        executable_path=probe["path"] or exe,
        version=probe["version"],
        health=health,
        capabilities=caps,
        diagnostics=dict(last_probe=probe),
    )


def record_usage(db, q):
    svc = get(db, "service", required(q, "id"), None)
    note = clean(q.get("note", ""), 512).strip()
    check(note, "INVALID_INPUT")
    return change(
        db,
        svc,
        q,
        "usage",
        svc["state"],
        usage=dict(state="manual", note=note, source="manual", updated_at=now()),
    )


def unregister_service(db, q):
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    svc = get(db, "service", required(q, "id"), None)
    return change(db, svc, q, "unregister", "Archived", health="Archived")


def bind_ai(db, pid, q):
    exact(db, pid)
    sid = required(q, "service_id")
    svc = get(db, "service", sid, None)
    check(svc["state"] == "Active", "SERVICE_UNAVAILABLE")
    env_id = q.get("environment_id") or None
    if env_id:
        env = get(db, "environment", env_id, pid)
        check(env["state"] == "Active", "ENVIRONMENT_UNAVAILABLE")
    mode = q.get("mode") or "External"
    check(mode in ("Manual", "External"), "INVALID_MODE")
    return save(
        db,
        "ai_binding",
        pid,
        clean(q.get("name") or svc["name"], 128),
        "Active",
        dict(
            service_id=sid,
            service_name=svc["name"],
            adapter_id=svc["adapter_id"],
            environment_id=env_id,
            mode=mode,
            capabilities=svc["capabilities"],
        ),
    )


def _target(db, pid, sid, env_id):
    svc = get(db, "service", sid, None) if sid else {}
    env = get(db, "environment", env_id, pid) if env_id else {}
    check(not svc or svc["state"] == "Active", "SERVICE_UNAVAILABLE")
    check(not env or env["state"] == "Active", "ENVIRONMENT_UNAVAILABLE")
    return svc, env


def preview_handoff(db, pid, q):
    exact(db, pid)
    pkg = memory.compile_context(db, pid, q)["package"]
    source = q.get("source_session_id") or None
    src = get(db, "session", source, pid) if source else {}
    svc, env = _target(
        db, pid, q.get("target_service_id"), q.get("target_environment_id")
    )
    mode = q.get("delivery_mode") or "manual"
    check(mode in ("manual", "launch"), "INVALID_MODE")
    launch = svc.get("capabilities", {}).get("launch", {}).get("state", "unsupported")
    if mode == "launch":
        check(not env.get("resource_id"), "REMOTE_UNSUPPORTED")
        check(env.get("readiness") != "blocked", "ENVIRONMENT_UNAVAILABLE")
        check(launch == "supported", "CAPABILITY_UNSUPPORTED")
    pkg.update(
        source_session_id=source,
        target_service_id=svc.get("id"),
        target_environment_id=env.get("id"),
        delivery_mode=mode,
        revisions={
            k: v.get("revision")
            for k, v in (("source", src), ("service", svc), ("environment", env))
        },
    )
    if pkg["task_id"]:
        pkg["revisions"]["task"] = get(db, "task", pkg["task_id"], pid)["revision"]
    size = len(dump(pkg).encode())
    check(size <= 65536, "PACKAGE_TOO_LARGE")
    permission = dict(
        target_service=svc.get("name", "Manual"),
        target_environment=env.get("workdir", "Local home"),
        executable=svc.get("executable_path") if mode == "launch" else None,
        launch_capability=launch,
        scope="Selected references only. Manual delivery. No credentials or prompt sent.",
    )
    return dict(
        package=pkg,
        bytes=size,
        method="UTF-8",
        digest=digest(
            dict(package=pkg, permission=permission, title=required(q, "name"))
        ),
        permission=permission,
    )


def deliver_handoff(db, pid, q):
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    preview = preview_handoff(db, pid, q)
    check(preview["digest"] == q.get("digest"), "PLAN_STALE")
    pkg = preview["package"]
    oid = uid()
    result = launch_session(
        db,
        pid,
        dict(
            name=q["name"],
            task_id=pkg["task_id"],
            service_id=pkg["target_service_id"],
            environment_id=pkg["target_environment_id"],
            confirm=True,
            launch=pkg["delivery_mode"] == "launch",
        ),
        oid,
    )
    result["package"] = save(
        db,
        "package",
        pid,
        q["name"],
        "Prepared",
        dict(**preview, session_id=result["session"]["id"]),
        oid=oid,
    )
    return result


def confirm_delivery(db, pid, q):
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    pkg = get(db, "package", required(q, "id"), pid)
    check(pkg["state"] == "Prepared", "ALREADY_DELIVERED")
    return change(
        db,
        pkg,
        q,
        "manual_confirmation",
        "Delivered",
        confirmed_at=now(),
        confirmed_by="user",
    )


def launch_session(db, pid, q, handoff=None):
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    sid = q.get("service_id") or None
    eid = q.get("environment_id") or None
    tid = q.get("task_id") or None
    if tid:
        get(db, "task", tid, pid)
    svc, env = _target(db, pid, sid, eid)
    launch = q.get("launch") is True
    if launch:
        check(not env.get("resource_id"), "REMOTE_UNSUPPORTED")
        check(env.get("readiness") != "blocked", "ENVIRONMENT_UNAVAILABLE")
        check(
            svc and svc["capabilities"]["launch"]["state"] == "supported",
            "CAPABILITY_UNSUPPORTED",
        )
    link = dict(task_id=tid, service_id=sid, environment_id=eid)
    sess = save(
        db,
        "session",
        pid,
        required(q, "name"),
        "External" if svc else "Manual",
        dict(
            **link,
            handoff_ref=handoff,
            native_id=clean(q.get("native_id") or "", 128) or None,
            notes=clean(q.get("notes", ""), 2048),
            source="external_launch" if launch else "manual",
        ),
    )
    result = dict(session=sess)
    if launch:
        details = dict(
            **link,
            exec_kind="Agent",
            session_id=sess["id"],
            executor=svc["name"],
            source="external_launch",
            observation="unknown",
            started_at=now(),
        )
        path = svc["executable_path"]
        probe = _probe_binary(path)
        wd = Path(env.get("workdir") or Path.home())
        if not probe["found"] or probe["identity"] != svc["diagnostics"][
            "last_probe"
        ].get("identity"):
            result["error"] = "EXECUTABLE_CHANGED"
        elif not wd.is_dir() or wd.resolve() != wd:
            result["error"] = "WORKDIR_UNAVAILABLE"
        else:
            try:
                proc = subprocess.Popen(
                    [path],
                    cwd=wd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                    env={
                        k: v
                        for k, v in os.environ.items()
                        if k
                        in (
                            "HOME",
                            "USER",
                            "LANG",
                            "DISPLAY",
                            "WAYLAND_DISPLAY",
                            "XDG_RUNTIME_DIR",
                            "DBUS_SESSION_BUS_ADDRESS",
                            "PATH",
                            "XAUTHORITY",
                        )
                    },
                )
                details["external_id"] = str(proc.pid)
            except OSError:
                result["error"] = "LAUNCH_FAILED"
        if "error" in result:
            details.update(error_code=result["error"], observation="local")
        result["execution"] = save(
            db,
            "execution",
            pid,
            sess["name"],
            "Failed" if "error" in result else "Opened",
            details,
        )
    return result
