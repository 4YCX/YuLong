import json
from pathlib import Path, PurePosixPath
from yulong.core import Error, now, check, label, remote_path, dump
from yulong.resources import call

REMOTE = Path(__file__).with_name("remote.py").read_text()


def observe(db, rid, path, full):
    return call(
        db, rid, "observe", REMOTE, timeout=900, path=remote_path(path), full=full
    )


def place(db, aid, rid, path, m, status="available"):
    old = db.rows(
        "SELECT id FROM location WHERE artifact_id=? AND resource_id=? AND remote_path=?",
        aid,
        rid,
        path,
    )
    fields = dict(
        status=status,
        observed_size_bytes=m.get("size"),
        observed_sha256=m.get("sha256"),
        mtime_ns=m.get("mtime"),
        last_checked_at=now() if m else None,
        verification_level=("hash" if m.get("sha256") else "stat") if m else "unknown",
    )
    if old:
        return db.change("location", old[0]["id"], **fields)
    return db.add(
        "location", artifact_id=aid, resource_id=rid, remote_path=path, **fields
    )


def location(db, aid, rid, path=None):
    sql = "SELECT * FROM location WHERE artifact_id=? AND resource_id=?"
    if path:
        return db.one(sql + " AND remote_path=?", aid, rid, remote_path(path))
    return db.one(sql, aid, rid)


def verify(db, loc, full=True):
    aid, rid, path = (loc[k] for k in ("artifact_id", "resource_id", "remote_path"))
    try:
        m = observe(db, rid, path, full)
    except Error as e:
        status = {
            "MISSING": "missing",
            "UNSAFE_PATH": "corrupt",
            "SOURCE_CHANGED": "corrupt",
        }.get(
            e.code,
            "offline"
            if e.code.startswith(("SSH_", "DNS_", "AUTH_", "RESOURCE_", "HOST_"))
            else "unknown",
        )
        with db.tx():
            db.change(
                "location",
                loc["id"],
                status=status,
                last_checked_at=now(),
                verification_level="unknown",
            )
            db.event("location", loc["id"], "verify_failed", "error", code=e.code)
        raise
    with db.tx():
        a = db.get("artifact", aid)
        changed = (
            a["size_bytes"] not in (None, m["size"])
            or (a["sha256"] and m["sha256"] and a["sha256"] != m["sha256"])
            or (
                not (a["sha256"] and m["sha256"])
                and loc["mtime_ns"] not in (None, m["mtime"])
            )
        )
        if not changed and (a["size_bytes"] is None or not a["sha256"] and m["sha256"]):
            db.change("artifact", aid, size_bytes=m["size"], sha256=m["sha256"])
        updated = place(db, aid, rid, path, m, "corrupt" if changed else "available")
    check(not changed, "SOURCE_CHANGED", artifact_id=aid)
    return updated


def register(
    db,
    project,
    resource,
    path,
    kind="file",
    full=False,
    metadata_only=False,
    new_version=False,
    run=None,
    description="",
    metadata=None,
):
    pid = db.get("project", project)["id"]
    rid = db.get("resource", resource)["id"]
    remote_path(path)
    check(not (full and metadata_only))
    if run:
        r = db.get("run", run)
        check(
            r["resource_id"] == rid
            and db.get("task", r["task_id"])["project_id"] == pid,
            "RUN_MISMATCH",
        )

    def existing():
        return db.rows(
            "SELECT l.* FROM location l JOIN artifact a ON a.id=l.artifact_id WHERE a.project_id=? AND l.resource_id=? AND l.remote_path=? ORDER BY l.rowid DESC LIMIT 1",
            pid,
            rid,
            path,
        )

    rows = existing()
    if rows and not new_version:
        loc = rows[0]
        if not metadata_only:
            verify(
                db, loc, full or bool(db.get("artifact", loc["artifact_id"])["sha256"])
            )
        return show(db, loc["artifact_id"])
    m = {} if metadata_only else observe(db, rid, path, full)
    check(metadata is None or isinstance(metadata, dict))
    meta = dump({**(metadata or {}), "metadata_source": "user_declared"})
    check(len(meta) <= 8192, "METADATA_TOO_LARGE")
    with db.tx():
        duplicate = existing()
        if duplicate and not new_version:
            return show(db, duplicate[0]["artifact_id"])
        if duplicate and new_version and m:
            previous = duplicate[0]
            old = db.get("artifact", previous["artifact_id"])
            if (
                old["size_bytes"] not in (None, m["size"])
                or (old["sha256"] and m["sha256"] and old["sha256"] != m["sha256"])
                or (not m["sha256"] and previous["mtime_ns"] not in (None, m["mtime"]))
            ):
                place(db, old["id"], rid, path, m, "corrupt")
        a = db.add(
            "artifact",
            project_id=pid,
            run_id=run,
            kind=label(kind),
            name=PurePosixPath(path).name,
            description=description,
            size_bytes=m.get("size"),
            sha256=m.get("sha256"),
            content_metadata=meta,
            provenance=dump({"run_id": run, "source_resource_id": rid}),
            created_at=now(),
        )
        place(db, a["id"], rid, path, m, "available" if m else "unknown")
    return show(db, a["id"])


def show(db, aid):
    a = db.get("artifact", aid)
    locs = db.rows("SELECT * FROM location WHERE artifact_id=?", aid)
    verified = any(
        loc["status"] == "available"
        and loc["verification_level"] == "hash"
        and loc["observed_sha256"] == a["sha256"]
        for loc in locs
    )
    lost = locs and all(loc["status"] in ("corrupt", "missing") for loc in locs)
    return dict(
        **a,
        locations=locs,
        recoverability="verified" if verified else "lost" if lost else "unknown",
    )


def configure(groups, commands):
    c = commands(groups.add_parser("artifact"), "register show verify list")
    p = c["register"]
    for arg in ("project", "resource", "path"):
        p.add_argument("--" + arg, required=True)
    for flag in ("hash", "metadata-only", "new-version"):
        p.add_argument("--" + flag, action="store_true")
    p.add_argument("--kind", default="file")
    p.add_argument("--run")
    p.add_argument("--description", default="")
    p.add_argument("--metadata", type=json.loads)
    c["show"].add_argument("id")
    c["verify"].add_argument("id")
    c["verify"].add_argument("--resource", required=True)
    c["verify"].add_argument("--path")
    c["list"].add_argument("--project", required=True)


def execute(db, a):
    if a.action == "register":
        return register(
            db,
            a.project,
            a.resource,
            a.path,
            a.kind,
            a.hash,
            a.metadata_only,
            a.new_version,
            a.run,
            a.description,
            a.metadata,
        )
    if a.action == "list":
        return db.rows(
            "SELECT * FROM artifact WHERE project_id=?",
            db.get("project", a.project)["id"],
        )
    if a.action == "verify":
        verify(db, location(db, a.id, db.get("resource", a.resource)["id"], a.path))
    return show(db, a.id)
