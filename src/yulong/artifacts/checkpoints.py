"""Sealed checkpoint sets. The controller never deserializes training data."""

import json
import re
from pathlib import PurePosixPath
from yulong import artifacts, execution
from yulong.core import check, dump, Error, now
from yulong.experiments import identifier
from yulong.workspace.bindings import digest


def directory(r):
    return PurePosixPath(r["cwd"]) / ".yulong" / "runs" / r["id"]


def parse(data, r, contract, step):
    check(
        isinstance(data, dict)
        and data.get("schema_version") == 1
        and data.get("sealed") is True,
        "CHECKPOINT_INCOMPLETE",
    )
    check(
        data.get("run_id") == r["id"]
        and data.get("experiment_id") == r["experiment_id"]
        and data.get("format") == contract["format"]
        and type(data.get("step")) is int
        and data["step"] == step,
        "CHECKPOINT_CONTRACT_MISMATCH",
    )
    members = data.get("members")
    check(isinstance(members, list) and 0 < len(members) <= 32, "CHECKPOINT_INCOMPLETE")
    roles = set()
    paths = set()
    main = 0
    for m in members:
        check(
            isinstance(m, dict) and isinstance(m.get("path"), str), "INVALID_MANIFEST"
        )
        name = identifier(m["path"])
        check(
            name not in paths
            and name
            not in (
                "state.json",
                "manifest.json",
                "log",
                "cancel",
                "progress.jsonl",
                "result.json",
            ),
            "INVALID_MANIFEST",
        )
        paths.add(name)
        check(
            type(m.get("size")) is int
            and m["size"] > 0
            and isinstance(m.get("sha256"), str)
            and re.fullmatch("[0-9a-f]{64}", m["sha256"]),
            "INVALID_MANIFEST",
        )
        check(
            isinstance(m.get("roles"), list)
            and m["roles"]
            and all(isinstance(k, str) for k in m["roles"]),
            "INVALID_MANIFEST",
        )
        for k in m["roles"]:
            check(identifier(k) not in roles, "DUPLICATE_ROLE")
            roles.add(k)
        main += m.get("entry") is True
    check(main == 1 and set(contract["roles"]) == roles, "CHECKPOINT_INCOMPLETE")
    return members


def seal(db, r, step):
    spec = json.loads(db.get("experiment", r["experiment_id"])["spec"])
    check(spec.get("checkpoint"), "CHECKPOINT_CONTRACT_MISMATCH")
    data = execution.remote(db, r, "manifest")
    members = parse(data, r, spec["checkpoint"], step)
    pid = db.get("task", r["task_id"])["project_id"]
    signature = digest(data)
    items = []
    for m in members:
        path = str(directory(r) / m["path"])
        stat = artifacts.observe(db, r["resource_id"], path, True)
        check(
            stat["size"] == m["size"] and stat["sha256"] == m["sha256"],
            "CHECKSUM_MISMATCH",
        )
        items.append((path, m, stat))
    check(
        digest(execution.remote(db, r, "manifest")) == signature, "CHECKPOINT_CHANGED"
    )
    with db.tx():
        old = db.rows(
            "SELECT * FROM checkpoint WHERE run_id=? AND step=?", r["id"], step
        )
        if old:
            check(old[0]["digest"] == signature, "CHECKPOINT_CHANGED")
            return old[0]
        cs = db.add(
            "checkpoint",
            experiment_id=r["experiment_id"],
            run_id=r["id"],
            step=step,
            format=data["format"],
            digest=signature,
            sealed_at=now(),
            byte_integrity="verified",
        )
        for path, m, stat in items:
            existing = db.rows(
                "SELECT a.* FROM artifact a JOIN location l ON a.id=l.artifact_id WHERE a.project_id=? AND l.resource_id=? AND l.remote_path=? AND a.sha256=?",
                pid,
                r["resource_id"],
                path,
                m["sha256"],
            )
            if existing:
                a = existing[0]
                check(a["run_id"] == r["id"], "RUN_MISMATCH")
            else:
                a = db.add(
                    "artifact",
                    project_id=pid,
                    run_id=r["id"],
                    kind="checkpoint",
                    name=m["path"],
                    size_bytes=m["size"],
                    sha256=m["sha256"],
                    created_at=now(),
                    content_metadata=dump({"roles": m["roles"]}),
                    provenance=dump({"manifest": signature, "run_id": r["id"]}),
                )
            artifacts.place(db, a["id"], r["resource_id"], path, stat)
            db.add(
                "member",
                checkpoint_id=cs["id"],
                artifact_id=a["id"],
                roles=dump(m["roles"]),
                entry=int(m.get("entry") is True),
            )
        return cs


def members(db, cid):
    return db.rows("SELECT * FROM member WHERE checkpoint_id=?", cid)


def show(db, cid):
    c = db.get("checkpoint", cid)
    copies = []
    for m in members(db, cid):
        a = artifacts.show(db, m["artifact_id"])
        copies.append(
            dict(**m, locations=a["locations"], recoverability=a["recoverability"])
        )
    available = all(x["recoverability"] == "verified" for x in copies)
    return dict(
        c,
        byte_integrity="verified"
        if available
        else "unavailable"
        if any(x["recoverability"] == "lost" for x in copies)
        else "unknown",
        members=copies,
        single_copy_risk=any(
            len(
                {
                    loc["resource_id"]
                    for loc in m["locations"]
                    if loc["status"] == "available"
                    and loc["verification_level"] == "hash"
                }
            )
            <= 1
            for m in copies
        ),
    )


def verify(db, cid, rid):
    rid = db.get("resource", rid)["id"]
    c = db.get("checkpoint", cid)
    for m in members(db, cid):
        rows = db.rows(
            "SELECT * FROM location WHERE artifact_id=? AND resource_id=? ORDER BY last_checked_at DESC",
            m["artifact_id"],
            rid,
        )
        check(rows, "CHECKPOINT_INCOMPLETE")
        reason = "CHECKPOINT_INCOMPLETE"
        for loc in rows:
            try:
                artifacts.verify(db, loc)
            except Error as e:
                reason = e.code
            else:
                break
        else:
            raise Error(reason)
    with db.tx():
        db.event("checkpoint", c["id"], "verified_on_resource", resource_id=rid)
    return show(db, cid)


def configure(groups, commands):
    c = commands(groups.add_parser("checkpoint"), "register verify show")
    c["register"].add_argument("--run", required=True)
    c["register"].add_argument("--manifest")
    for name in ("show", "verify"):
        c[name].add_argument("id")
    c["verify"].add_argument("--resource", required=True)


def execute(db, a):
    if a.action == "show":
        return show(db, a.id)
    if a.action == "verify":
        return verify(db, a.id, a.resource)
    r = execution.managed(db, a.run)
    check(r["execution_state"] == "succeeded", "CHECKPOINT_INCOMPLETE")
    check(
        not a.manifest or str(directory(r) / "manifest.json") == a.manifest,
        "INVALID_PATH",
    )
    return seal(db, r, r["step"])
