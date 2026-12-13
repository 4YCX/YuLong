import json
import hashlib
import re
import sys
from pathlib import Path
from yulong import resources, transport
from yulong.core import check, now, dump, remote_path, Error, label

REMOTE = Path(__file__).with_name("remote.py").read_text()


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def bind(db, project, resource, path, purpose="code"):
    pid = db.get("project", project)["id"]
    rid = db.get("resource", resource)["id"] if resource else None
    with db.tx():
        old = db.rows(
            "SELECT * FROM binding WHERE project_id=? AND resource_id IS ? AND path=?",
            pid,
            rid,
            remote_path(path),
        )
        if old:
            return old[0]
        return db.add(
            "binding",
            project_id=pid,
            resource_id=rid,
            path=path,
            purpose=label(purpose),
            status="declared",
            created_at=now(),
        )


def invoke(db, b, op, **kw):
    if b["resource_id"]:
        return resources.call(
            db, b["resource_id"], op, REMOTE, root=b["path"], timeout=50, **kw
        )
    code = (
        Path(transport.__file__).with_name("worker.py").read_text()
        + "\n"
        + REMOTE
        + "\nmain()"
    )
    return json.loads(
        transport.run(
            [sys.executable, "-I", "-c", code, dump(dict(op=op, root=b["path"], **kw))],
            50,
        )
    )


def observe(db, b, python=None, config=None, packages=()):
    check(
        len(packages) <= 32
        and all(re.fullmatch("[A-Za-z0-9_.-]{1,64}", p) for p in packages)
    )
    if python:
        remote_path(python)
    try:
        profile = invoke(
            db, b, "workspace", python=python, config=config, packages=packages
        )
    except Error as e:
        with db.tx():
            db.change(
                "binding",
                b["id"],
                status="offline" if e.code.startswith("SSH_") else "unknown",
                last_observed_at=now(),
            )
        raise
    with db.tx():
        db.change("binding", b["id"], status="observed", last_observed_at=now())
    return profile


def snapshot(db, bid, python, config=None, packages=()):
    b = db.get("binding", bid)
    profile = observe(db, b, python, config, packages)
    env = profile.pop("environment")
    good = bool(profile["git_commit"] and not profile["dirty"])
    with db.tx():
        e = db.add(
            "environment",
            python_path=python,
            manifest=dump(env),
            digest=digest(env),
            created_at=now(),
        )
        if good:
            db.change("binding", bid, status="validated")
        return db.add(
            "snapshot",
            binding_id=bid,
            environment_id=e["id"],
            git_commit=profile["git_commit"],
            dirty=profile["dirty"],
            reproducible=good,
            config_path=config,
            config_hash=profile.get("config_hash"),
            evidence=dump(
                dict(profile, source="bound_git" if good else "dirty_or_unversioned")
            ),
            created_at=now(),
        )


def validate(db, sid):
    s = db.get("snapshot", sid)
    check(s["reproducible"], "CODE_NOT_REPRODUCIBLE")
    b = db.get("binding", s["binding_id"])
    env = db.get("environment", s["environment_id"])
    packages = json.loads(env["manifest"])["packages"]
    p = observe(db, b, env["python_path"], s["config_path"], list(packages))
    check(
        p["git_commit"] == s["git_commit"]
        and not p["dirty"]
        and p.get("config_hash") == s["config_hash"],
        "CODE_NOT_REPRODUCIBLE",
    )
    check(
        digest(p["environment"]) == env["digest"] and all(packages.values()),
        "ENV_INCOMPATIBLE",
    )
    check(p["writable"], "TARGET_PERMISSION")
    with db.tx():
        b = db.change("binding", b["id"], status="validated")
    return b, s, env, p


def configure(groups, commands):
    c = commands(
        groups.add_parser("workspace"), "bind list inspect snapshot show checkout"
    )
    for k in ("bind", "list"):
        c[k].add_argument("--project", required=True)
    p = c["bind"]
    p.add_argument("--resource")
    p.add_argument("--path", required=True)
    p.add_argument("--purpose", default="code")
    for k in ("inspect", "snapshot", "show", "checkout"):
        c[k].add_argument("id")
    p = c["snapshot"]
    p.add_argument("--python", required=True)
    p.add_argument("--config")
    p.add_argument("--package", action="append", default=[])
    c["checkout"].add_argument("--source", required=True)
    c["checkout"].add_argument("--commit", required=True)


def execute(db, a):
    if a.action == "bind":
        return bind(db, a.project, a.resource, a.path, a.purpose)
    if a.action == "list":
        return db.rows(
            "SELECT * FROM binding WHERE project_id=?",
            db.get("project", a.project)["id"],
        )
    b = db.get("binding", a.id)
    if a.action == "inspect":
        return observe(db, b)
    if a.action == "snapshot":
        return snapshot(db, a.id, a.python, a.config, a.package)
    if a.action == "checkout":
        check(re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", a.commit))
        return invoke(db, b, "checkout", source=remote_path(a.source), commit=a.commit)
    return dict(
        **b,
        snapshots=db.rows(
            "SELECT s.*,e.manifest,e.python_path FROM snapshot s JOIN environment e ON s.environment_id=e.id WHERE binding_id=?",
            a.id,
        ),
    )
