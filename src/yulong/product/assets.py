"""File indexes, immutable Git references and explicit transfer review."""

from pathlib import Path, PurePosixPath
import os
import stat
import hashlib
import subprocess
import re
from yulong.core import check, now, Error, remote_path
from yulong import artifacts, resources
from yulong.transfers import engine
from .infra import _authorized_root
from .store import required, save, change, get, digest, clean

TYPES = ("Code", "Datasets", "Checkpoints", "Reports", "Visualizations", "Other")


def relative(q):
    rel = required(q, "rel")
    p = PurePosixPath(rel)
    check(
        p.parts
        and not p.is_absolute()
        and ".." not in p.parts
        and str(p) == rel
        and ".git" not in p.parts,
        "PATH_ESCAPE",
    )
    return rel


def local_file(root, rel, preview=False):
    folder = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in Path(rel).parts[:-1]:
            child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
            os.close(folder)
            folder = child
        with os.fdopen(
            os.open(
                Path(rel).name,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                dir_fd=folder,
            ),
            "rb",
        ) as f:
            before = os.fstat(f.fileno())
            check(stat.S_ISREG(before.st_mode), "INVALID_FILE")
            if preview:
                check(before.st_size <= 65536, "PREVIEW_TOO_LARGE")
                data = f.read(65537)
                check(len(data) <= 65536 and b"\0" not in data, "BINARY_OR_TOO_LARGE")
                return data
            sha = hashlib.file_digest(f, "sha256").hexdigest()
            after = os.fstat(f.fileno())
            check(
                (before.st_size, before.st_mtime_ns)
                == (after.st_size, after.st_mtime_ns),
                "FILE_CHANGED",
            )
            return before.st_size, sha
    finally:
        os.close(folder)


def git(root, ref, rel, preview):
    check(
        re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_./-]{0,199}", ref) and ".." not in ref,
        "INVALID_REF",
    )
    check((root / ".git").exists(), "GIT_UNAVAILABLE")

    def run(*args):
        p = subprocess.run(
            ["git", "--no-replace-objects", "-c", "core.fsmonitor=false", *args],
            cwd=root,
            capture_output=True,
            timeout=20,
            env={
                "PATH": os.defpath,
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_NO_LAZY_FETCH": "1",
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_ALLOW_PROTOCOL": "",
            },
        )
        check(p.returncode == 0, "REF_UNAVAILABLE")
        return p.stdout

    commit = (
        run("rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
        .strip()
        .decode()
    )
    target = commit + ":" + rel
    check(run("cat-file", "-t", target) == b"blob\n", "INVALID_FILE")
    size = int(run("cat-file", "-s", target))
    check(size <= (65536 if preview else 16777216), "GIT_BLOB_TOO_LARGE")
    data = run("cat-file", "blob", target)
    if preview:
        check(b"\0" not in data, "BINARY_FILE")
        return data
    return size, hashlib.sha256(data).hexdigest(), commit


def sample(db, pid, q, preview=False):
    rid, root = _authorized_root(db, pid, q)
    check(not rid, "LOCAL_REQUIRED")
    rel = relative(q)
    root = Path(root)
    check(root.is_absolute() and root == root.resolve(), "PATH_ESCAPE")
    ref = clean(q.get("ref") or "", 200)
    if ref:
        result = git(root, ref, rel, preview)
        if preview:
            return result
        size, sha, ref = result
    else:
        result = local_file(root, rel, preview)
        if preview:
            return result
        size, sha = result
    return dict(
        environment_id=q.get("environment_id") or None,
        storage_id=q.get("storage_id") or None,
        rel=rel,
        ref=ref,
        source="Git" if ref else "Local",
        sha256=sha,
        size_bytes=size,
        state="Available",
        checked_at=now(),
    )


def index(db, pid, q):
    kind = q.get("asset_type") or "Other"
    check(kind in TYPES, "INVALID_TYPE")
    rid, root = _authorized_root(db, pid, q)
    if rid:
        check(not q.get("ref") and not q.get("id"), "REMOTE_REF_UNSUPPORTED")
        return artifacts.register(
            db,
            pid,
            rid,
            remote_path(root.rstrip("/") + "/" + relative(q)),
            kind,
            full=True,
        )
    old = get(db, "asset", q["id"], pid) if q.get("id") else None
    loc = sample(db, pid, q)
    with db.tx():
        if old:
            old = get(db, "asset", old["id"], pid)
            check(old["sha256"] == loc["sha256"], "CONTENT_MISMATCH")
            check(
                not any(
                    all(
                        x[k] == loc[k]
                        for k in ("environment_id", "storage_id", "rel", "ref")
                    )
                    for x in old["locations"]
                ),
                "DUPLICATE_LOCATION",
            )
            return change(
                db,
                old,
                q,
                "add_location",
                "Available",
                locations=[*old["locations"], loc],
            )
        return save(
            db,
            "asset",
            pid,
            Path(loc["rel"]).name,
            "Available",
            dict(
                asset_type=kind,
                sha256=loc["sha256"],
                size_bytes=loc["size_bytes"],
                locations=[loc],
            ),
        )


def verify(db, pid, q):
    oid = required(q, "id")
    if db.rows("SELECT id FROM artifact WHERE id=? AND project_id=?", oid, pid):
        return artifacts.verify(
            db,
            db.one(
                "SELECT * FROM location WHERE id=? AND artifact_id=?",
                q["location_id"],
                oid,
            ),
        )
    old = get(db, "asset", oid, pid)
    for loc in old["locations"]:
        try:
            fresh = sample(db, pid, loc)
            loc["state"] = (
                "Available" if old["sha256"] == fresh["sha256"] else "Changed"
            )
        except FileNotFoundError:
            loc["state"] = "Missing"
        except (Error, OSError, subprocess.TimeoutExpired):
            loc["state"] = "Unknown"
        loc["checked_at"] = now()
    states = {x["state"] for x in old["locations"]}
    state = (
        "Available"
        if "Available" in states
        else "Missing"
        if states == {"Missing"}
        else "Unknown"
    )
    with db.tx():
        return change(
            db,
            get(db, "asset", oid, pid),
            q,
            "verify",
            state,
            locations=old["locations"],
        )


def preview(db, pid, q):
    old = get(db, "asset", q["id"], pid)
    idx = int(q.get("index", 0))
    check(0 <= idx < len(old["locations"]), "INVALID_LOCATION")
    data = sample(db, pid, old["locations"][idx], True)
    check(hashlib.sha256(data).hexdigest() == old["sha256"], "CONTENT_MISMATCH")
    return dict(content=data.decode(errors="replace"), size=len(data))


def plan(db, pid, q):
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    row = db.one(
        "SELECT l.* FROM location l JOIN artifact a ON a.id=l.artifact_id WHERE l.id=? AND a.project_id=?",
        q["location_id"],
        pid,
    )
    env = get(db, "environment", q["target_environment_id"], pid)
    check(env["state"] == "Active" and env["resource_id"], "REMOTE_TARGET_REQUIRED")
    t = engine.plan(
        db,
        row["artifact_id"],
        row["resource_id"],
        env["resource_id"],
        env["workdir"].rstrip("/") + "/" + relative(q),
        "direct",
        config=q.get("config") or None,
        source_path=row["remote_path"],
    )
    return review(db, pid, t["id"])


def review(db, pid, tid):
    row = db.one(
        """SELECT x.*,l.resource_id src,l.remote_path,a.sha256 FROM transfer x JOIN artifact a ON a.id=x.artifact_id JOIN location l ON l.id=x.source_location_id WHERE x.id=? AND x.stage_id IS NULL AND a.project_id=?""",
        tid,
        pid,
    )
    check(row["mode"] in ("direct", "reuse"), "MANAGED_TRANSFER_ONLY")
    targets = db.rows(
        """SELECT id,revision,details FROM record WHERE project_id=? AND kind='environment' AND state='Active' AND json_extract(details,'$.resource_id')=?""",
        pid,
        row["target_resource_id"],
    )
    import json

    approved = [
        (t["id"], t["revision"])
        for t in targets
        if row["target_path"].startswith(
            json.loads(t["details"])["workdir"].rstrip("/") + "/"
        )
    ]
    check(approved, "ENVIRONMENT_UNAVAILABLE")
    source, dest = [
        resources.active(db, row[key])[0] for key in ("src", "target_resource_id")
    ]
    info = dict(
        id=tid,
        source=source["alias"],
        destination=dest["alias"],
        path=row["target_path"],
        size=row["bytes_total"],
        mode=row["mode"],
        state=row["status"],
        sha256=row["sha256"],
    )
    return dict(
        **info,
        digest=digest(
            [row, approved, source["identity_evidence"], dest["identity_evidence"]]
        ),
    )


def transfer(db, pid, q):
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    plan = review(db, pid, q["id"])
    check(plan["digest"] == q.get("digest"), "PLAN_STALE")
    action = required(q, "action")
    check(action in ("start", "resume", "retry", "reconcile"), "INVALID_ACTION")
    return engine.run(db, q["id"], action)
