"""Approved, restartable migration of one immutable experiment."""

import json
from pathlib import PurePosixPath
from yulong.core import check, Error, dump, now, remote_path
from yulong.workspace import bindings
from yulong import artifacts, execution, resources
from yulong.artifacts import checkpoints
from yulong.transfers import engine

PREPARE = (
    bindings.REMOTE
    + """
def inputs(q):
    path=inside(root_of(q),".yulong/inputs")
    path.mkdir(parents=True,exist_ok=True,mode=0o700)
    require(path.is_dir() and path.resolve()==path,"UNSAFE_PATH")
    return {"ready":True}
OPS["prepare"]=inputs
"""
)


def show(db, pid):
    p = db.get("migration", pid)
    p["details"] = json.loads(p["details"])
    p["steps"] = db.rows(
        "SELECT * FROM stage WHERE migration_id=? ORDER BY ordinal", pid
    )
    return p


def compatible(db, e, sid):
    b, s, env, profile = bindings.validate(db, sid)
    source = db.get("snapshot", e["snapshot_id"])
    original = db.get("environment", source["environment_id"])
    check(
        s["git_commit"] == source["git_commit"]
        and s["config_hash"] == source["config_hash"]
        and s["config_path"] == source["config_path"],
        "CODE_NOT_REPRODUCIBLE",
    )
    check(env["digest"] == original["digest"], "ENV_INCOMPATIBLE")
    return b, profile


def plan(db, eid, cid, bid, mode="direct", config=None):
    e = db.get("experiment", eid)
    c = db.get("checkpoint", cid)
    r = execution.managed(db, c["run_id"])
    b = db.get("binding", bid)
    check(
        e["task_id"] == r["task_id"]
        and c["experiment_id"] == eid == r["experiment_id"],
        "EXPERIMENT_MISMATCH",
    )
    check(
        b["project_id"] == db.get("task", e["task_id"])["project_id"],
        "PROJECT_MISMATCH",
    )
    check(
        b["resource_id"] and b["resource_id"] != r["resource_id"], "WORKSPACE_CONFLICT"
    )
    check(
        r["execution_state"] == "succeeded" and c["step"] < e["target_steps"],
        "CHECKPOINT_INCOMPLETE",
    )
    target = db.one(
        "SELECT * FROM snapshot WHERE binding_id=? ORDER BY rowid DESC LIMIT 1", bid
    )
    resource = db.get("resource", b["resource_id"])
    inputs = json.loads(e["spec"]).get("required_inputs", [])
    parts = checkpoints.members(db, cid)
    aids = list(dict.fromkeys(inputs + [m["artifact_id"] for m in parts]))
    details = dict(
        mode=mode,
        peer_config=remote_path(config) if config else None,
        target_identity=resource["identity_evidence"],
        workspace=bid,
        resource_id=b["resource_id"],
        source_run=r["id"],
        spec_digest=e["spec_digest"],
        checkpoint_digest=c["digest"],
        total_bytes=0,
        risks=[],
        files=[],
    )
    owned = db.rows(
        "SELECT a.item_id FROM attempt a JOIN run r ON r.request_id=a.request_id WHERE r.id=?",
        r["id"],
    )
    if owned:
        details.update(
            workflow_item=owned[0]["item_id"],
            target_snapshot=target["id"],
            capacity=resource["max_managed_slots"],
        )
    reason = None
    try:
        contract = json.loads(e["spec"]).get("checkpoint", {})
        check(
            contract.get("resume_argv")
            and contract.get("format") == c["format"]
            and parts,
            "CHECKPOINT_CONTRACT_MISMATCH",
        )
        _, profile = compatible(db, e, target["id"])
        for aid in aids:
            a = db.get("artifact", aid)
            check(
                a["project_id"] == b["project_id"] and a["sha256"], "PROJECT_MISMATCH"
            )
            choices = db.rows(
                """SELECT l.* FROM location l JOIN resource r ON r.id=l.resource_id
                WHERE l.artifact_id=? AND r.lifecycle='registered' AND l.status='available' AND l.verification_level='hash'
                ORDER BY l.resource_id=? DESC,l.last_checked_at DESC""",
                aid,
                b["resource_id"],
            )
            if len({v["resource_id"] for v in choices}) <= 1:
                details["risks"].append(aid)
            chosen = None
            dest = str(PurePosixPath(b["path"]) / ".yulong" / "inputs" / aid)
            for loc in choices:
                try:
                    artifacts.verify(db, loc)
                    reuse = loc["resource_id"] == b["resource_id"]
                    if not reuse and mode == "direct":
                        route = engine.probe(
                            db, loc["resource_id"], b["resource_id"], config
                        )
                        check(route["ok"], "NO_DIRECT_ROUTE")
                    chosen = loc
                    break
                except Error as err:
                    if err.code in ("HOST_IDENTITY_MISMATCH", "NO_DIRECT_ROUTE"):
                        raise
            check(chosen, "INPUT_UNAVAILABLE")
            if reuse:
                dest = chosen["remote_path"]
            else:
                try:
                    existing = artifacts.observe(db, b["resource_id"], dest, True)
                except Error as err:
                    if err.code != "MISSING":
                        raise
                    existing = None
                if existing:
                    check(engine.agrees(a, existing), "TARGET_CONFLICT")
                if not existing:
                    details["total_bytes"] += a["size_bytes"]
            details["files"].append(
                dict(
                    kind="reuse" if reuse else "transfer",
                    artifact_id=aid,
                    source_id=chosen["id"],
                    target_path=dest,
                )
            )
        check(profile["free"] >= details["total_bytes"], "INSUFFICIENT_SPACE")
    except Error as ex:
        reason = ex.code
    with db.tx():
        p = db.add(
            "migration",
            experiment_id=eid,
            checkpoint_id=cid,
            snapshot_id=target["id"],
            details=dump(details),
            plan_digest=bindings.digest(details),
            status="blocked" if reason else "checked",
            last_error=reason,
            created_at=now(),
        )
        for i, step in enumerate(
            [dict(kind="prepare"), *details["files"], dict(kind="verify")]
        ):
            db.add(
                "stage",
                migration_id=p["id"],
                ordinal=i,
                status="pending",
                updated_at=now(),
                **step,
            )
    return show(db, p["id"])


def change(db, p, status, **fields):
    with db.tx():
        return db.change("migration", p["id"], status=status, **fields)


def stage(db, row, status, **kw):
    with db.tx():
        return db.change("stage", row["id"], status=status, updated_at=now(), **kw)


def validate(db, p):
    d = p["details"]
    check(bindings.digest(d) == p["plan_digest"], "PLAN_CHANGED")
    e = db.get("experiment", p["experiment_id"])
    if d.get("workflow_item"):
        current = db.get("item", d["workflow_item"])
        latest = db.one(
            "SELECT id FROM snapshot WHERE binding_id=? ORDER BY rowid DESC LIMIT 1",
            d["workspace"],
        )
        check(
            current["migration_id"] == p["id"]
            and latest["id"] == p["snapshot_id"] == d["target_snapshot"]
            and db.get("resource", d["resource_id"])["max_managed_slots"]
            == d["capacity"]
            and e["spec_digest"]
            == bindings.digest(json.loads(e["spec"]))
            == d["spec_digest"],
            "PLAN_STALE",
        )
    b, profile = compatible(db, e, p["snapshot_id"])
    check(
        db.get("resource", b["resource_id"])["identity_evidence"]
        == d["target_identity"],
        "HOST_IDENTITY_MISMATCH",
    )
    return b


def move(db, p, s, b, reconcile):
    a = db.get("artifact", s["artifact_id"])
    loc = db.get("location", s["source_id"])
    if s["kind"] == "reuse":
        return artifacts.verify(db, loc)
    found = db.rows("SELECT * FROM transfer WHERE stage_id=?", s["id"])
    if not found:
        if reconcile:
            return None
        d = p["details"]
        t = engine.plan(
            db,
            a["id"],
            loc["resource_id"],
            b["resource_id"],
            s["target_path"],
            d["mode"],
            config=d["peer_config"],
            source_path=loc["remote_path"],
            stage_id=s["id"],
        )
    else:
        t = found[0]
    stage(db, s, "running", transfer_id=t["id"])
    if t["status"] not in ("planned", "completed"):
        t = engine.run(db, t["id"], "reconcile")
    if t["status"] != "completed":
        if reconcile:
            return None
        if t["status"] == "planned":
            action = "start"
        elif t["mode"] == "direct" and t["observed_bytes"]:
            action = "resume"
        else:
            action = "retry"
        t = engine.run(db, t["id"], action)
    return artifacts.verify(db, db.get("location", t["target_location_id"]))


def ready(db, p):
    b = validate(db, p)
    for step in p["steps"]:
        if step["artifact_id"]:
            check(step["status"] == "done" and step["output_id"], "MIGRATION_BLOCKED")
            loc = db.get("location", step["output_id"])
            check(
                loc["resource_id"] == b["resource_id"]
                and loc["artifact_id"] == step["artifact_id"]
                and loc["remote_path"] == step["target_path"],
                "PLAN_CHANGED",
            )
            artifacts.verify(db, loc)
    return b


def apply(db, pid, approve=False, reconcile=False, cancel=False, *, workflow_item=None):
    p = show(db, pid)
    owner = p["details"].get("workflow_item")
    check(owner == workflow_item, "WORKFLOW_APPROVAL_REQUIRED")
    if owner:
        check(db.get("item", owner)["migration_id"] == pid, "PLAN_STALE")
    with engine.lock(db, p["id"]):
        p = show(db, pid)
        if cancel:
            check(p["status"] != "ready", "PLAN_COMPLETED")
            return change(db, p, "cancelled")
        check(p["status"] != "cancelled", "PLAN_CANCELLED")
        if p["status"] == "ready":
            ready(db, p)
            return p
        check(
            p["approved_at"] or p["status"] == "checked",
            "MIGRATION_BLOCKED",
            reason=p["last_error"],
        )
        check(approve or (reconcile and p["approved_at"]), "APPROVAL_REQUIRED")
        if not p["approved_at"]:
            change(db, p, "approved", approved_at=now())
        change(db, p, "executing", last_error=None)
        current = None
        try:
            b = validate(db, p)
            for s in p["steps"]:
                if s["status"] == "done":
                    continue
                current = s
                if reconcile and s["status"] == "pending":
                    break
                stage(db, s, "running", attempts=s["attempts"] + int(not reconcile))
                out = None
                if s["kind"] == "prepare":
                    if reconcile:
                        break
                    resources.call(
                        db, b["resource_id"], "prepare", PREPARE, root=b["path"]
                    )
                elif s["kind"] == "verify":
                    ready(db, show(db, pid))
                else:
                    item = move(db, p, s, b, reconcile)
                    if not item:
                        break
                    out = item["id"]
                stage(
                    db,
                    s,
                    "done",
                    output_id=out,
                    evidence=dump({"checked_at": now(), "location": out}),
                )
                current = None
            else:
                change(db, p, "ready", last_error=None)
            return show(db, pid)
        except Error as ex:
            if current:
                stage(db, current, "blocked", evidence=dump({"error": ex.code}))
            change(db, p, "blocked", last_error=ex.code)
            raise Error("MIGRATION_BLOCKED", reason=ex.code, plan_id=pid) from None


def resume(db, pid, approve, *, attempt_id=None):
    check(approve, "APPROVAL_REQUIRED")
    p = show(db, pid)
    check(p["status"] == "ready", "MIGRATION_BLOCKED")
    owner = p["details"].get("workflow_item")
    if owner:
        check(attempt_id, "WORKFLOW_APPROVAL_REQUIRED")
        a = db.get("attempt", attempt_id)
        check(
            a["item_id"] == owner
            and db.get("item", owner)["migration_id"] == pid
            and a["migration_id"] == pid
            and not a["finished_at"],
            "PLAN_STALE",
        )
        latest = db.one(
            "SELECT id FROM snapshot WHERE binding_id=? ORDER BY rowid DESC LIMIT 1",
            p["details"]["workspace"],
        )
        check(latest["id"] == p["snapshot_id"], "PLAN_STALE")
    previous = db.rows("SELECT id FROM run WHERE migration_id=?", pid)
    if previous:
        return execution.refresh(db, previous[0]["id"])
    b = ready(db, p)
    member = db.one(
        "SELECT artifact_id FROM member WHERE checkpoint_id=? AND entry=1",
        p["checkpoint_id"],
    )
    entry = next(s for s in p["steps"] if s["artifact_id"] == member["artifact_id"])
    recovery = dict(
        id=pid,
        parent=p["details"]["source_run"],
        snapshot_id=p["snapshot_id"],
        path=entry["target_path"],
    )
    return execution.start(
        db,
        p["experiment_id"],
        b["id"],
        "migration-" + pid,
        recovery,
        attempt_id=attempt_id,
    )


def configure(groups, commands):
    c = commands(
        groups.add_parser("migration"), "plan show execute reconcile cancel resume-run"
    )
    for name, p in c.items():
        if name != "plan":
            p.add_argument("id")
        if name in ("execute", "resume-run"):
            p.add_argument("--approve", action="store_true")
    p = c["plan"]
    for k in ("experiment", "checkpoint", "to-workspace"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--mode", choices=("direct", "relay"), default="direct")
    p.add_argument("--peer-config")


def execute(db, a):
    if a.action == "plan":
        p = plan(db, a.experiment, a.checkpoint, a.to_workspace, a.mode, a.peer_config)
        check(
            p["status"] == "checked",
            "MIGRATION_BLOCKED",
            reason=p["last_error"],
            plan_id=p["id"],
        )
        return p
    if a.action == "show":
        return show(db, a.id)
    if a.action == "resume-run":
        return resume(db, a.id, a.approve)
    return apply(
        db,
        a.id,
        getattr(a, "approve", False),
        a.action == "reconcile",
        a.action == "cancel",
    )
