"""Local queue projections and transactional capacity admission."""

import json
from yulong.core import check, now, uid, label
from yulong.workspace.bindings import digest
from . import plans

LIVE = ("dispatching", "uncertain", "running")
QUEUED = (
    "pending",
    "ready",
    "waiting_dependency",
    "waiting_capacity",
    "waiting_approval",
    "waiting_assignment",
)


def budget(db, rid):
    r = db.get("resource", rid)
    held = db.one(
        "SELECT coalesce(sum(slots),0) n FROM reservation WHERE resource_id=? AND released_at IS NULL",
        rid,
    )["n"]
    direct = db.one(
        """SELECT count(*) n FROM run r WHERE r.resource_id=? AND kind='managed'
             AND execution_state IN ('starting','running') AND NOT EXISTS
             (SELECT 1 FROM attempt a WHERE a.request_id=r.request_id AND a.finished_at IS NULL)""",
        rid,
    )["n"]
    manual = db.one(
        """SELECT coalesce(sum(declared_slots),0) n FROM run WHERE resource_id=? AND kind='manual'
            AND status IN ('running','unknown')""",
        rid,
    )["n"]
    return dict(
        capacity=r["max_managed_slots"],
        reserved=held,
        direct=direct,
        manual=manual,
        used=held + direct + manual,
    )


def capacity(db, rid, slots):
    plans.bounded(slots, 1, 64)
    with db.tx():
        rid = db.get("resource", rid)["id"]
        check(budget(db, rid)["used"] <= slots, "RESOURCE_CAPACITY")
        db.change("resource", rid, max_managed_slots=slots)
        return budget(db, rid)


def items(db, fid):
    return db.rows(
        """SELECT i.*,n.key,n.task_id,n.kind,n.completion,n.experiment_id,n.resource_id,n.binding_id,n.snapshot_id,n.slots,n.priority,
      e.target_steps,a.id attempt_id,a.run_id,a.number attempt_no,a.request_id,r.step,r.exit_code,r.resource_id actual_resource_id
      FROM item i JOIN node n ON i.node_id=n.id LEFT JOIN experiment e ON e.id=n.experiment_id
      LEFT JOIN attempt a ON a.id=(SELECT id FROM attempt WHERE item_id=i.id ORDER BY number DESC LIMIT 1)
      LEFT JOIN run r ON r.id=a.run_id WHERE i.flow_id=? ORDER BY n.priority DESC,n.rowid""",
        fid,
    )


def snapshot(db, fid):
    f = db.get("flow", fid)
    doc = json.loads(f["plan"])
    rows = items(db, fid)
    by_key = {n["key"]: n for n in rows}
    busy = sum(n["state"] in LIVE for n in rows)
    for n in rows:
        n["parents"] = [a for a, b in doc["spec"]["edges"] if b == n["key"]]
        n["waiting_for"] = [
            k for k in n["parents"] if by_key[k]["state"] != "succeeded"
        ]
        if n["state"] not in QUEUED:
            continue
        if f["state"] not in ("active", "paused"):
            state, reason = (
                "waiting_approval",
                "APPROVAL_REQUIRED" if not f["approved_at"] else "START_REQUIRED",
            )
        elif n["waiting_for"]:
            state, reason = "waiting_dependency", "DEPENDENCY_UNMET"
        elif n["kind"] == plans.GATE:
            state, reason = "ready", "MANUAL_APPROVAL"
        elif f["state"] == "paused":
            state, reason = "waiting_approval", "PAUSED"
        elif busy >= doc["spec"]["max_parallel"]:
            state, reason = "waiting_capacity", "MAX_PARALLEL"
        else:
            pool = budget(db, n["resource_id"])
            if pool["used"] + n["slots"] > pool["capacity"]:
                state, reason = "waiting_capacity", "RESOURCE_CAPACITY"
            else:
                state, reason = "ready", None
        n.update(state=state, blocker=reason)
    return dict(
        **{k: v for k, v in f.items() if k != "plan"},
        plan=doc,
        nodes=rows,
        completed=sum(n["state"] == "succeeded" for n in rows),
        total=len(rows),
        busy=busy,
    )


def sync(db, fid):
    view = snapshot(db, fid)
    for n in view["nodes"]:
        if n["state"] in QUEUED:
            old = db.get("item", n["id"])
            if (n["state"], n["blocker"]) != (old["state"], old["blocker"]):
                db.change(
                    "item",
                    n["id"],
                    state=n["state"],
                    blocker=n["blocker"],
                    updated_at=now(),
                )
    if view["state"] in ("active", "paused") and view["completed"] == view["total"]:
        db.change("flow", fid, state="succeeded", finished_at=now())


def transition(db, fid, action):
    with db.tx():
        f = db.get("flow", fid)
        check(
            f["approved_at"] and digest(json.loads(f["plan"])) == f["digest"],
            "APPROVAL_REQUIRED",
        )
        old, new = {
            "start": ("approved", "active"),
            "pause": ("active", "paused"),
            "continue": ("paused", "active"),
        }[action]
        if new == f["state"]:
            return f
        check(old == f["state"], "INVALID_STATE")
        fields = {}
        if action == "start":
            check(
                digest(plans.preview(db, f["revision_id"])) == f["digest"], "PLAN_STALE"
            )
            fields["started_at"] = now()
        db.change("flow", fid, state=new, **fields)
        db.event("flow", fid, action)
        sync(db, fid)
        return db.get("flow", fid)


def authorize(db, n, action, evidence=None, sha=None):
    fid = n["flow_id"]
    return db.add(
        "approval",
        flow_id=fid,
        item_id=n["id"],
        action=action,
        digest=sha or db.get("flow", fid)["digest"],
        created_at=now(),
        source="user",
        evidence=evidence,
    )


def decide(db, iid, action, approve, evidence=None):
    check(approve, "APPROVAL_REQUIRED")
    with db.tx():
        item = db.get("item", iid)
        fid = item["flow_id"]
        view = snapshot(db, fid)
        check(view["state"] in ("active", "paused"), "INVALID_STATE")
        n = next(x for x in view["nodes"] if x["id"] == iid)
        if action == "gate":
            check(n["kind"] == plans.GATE and n["state"] == "ready", "DEPENDENCY_UNMET")
            label(evidence)
            proof = authorize(db, n, "manual_approval", evidence)
            db.change(
                "item",
                iid,
                state="succeeded",
                blocker=None,
                evidence=proof["id"],
                observation="declared",
                observed_at=now(),
                updated_at=now(),
            )
        else:
            check(n["state"] in ("failed", "blocked", "cancelled"), "ACTIVE_ATTEMPT")
            check(
                not db.rows(
                    "SELECT 1 FROM attempt WHERE item_id=? AND finished_at IS NULL", iid
                ),
                "ACTIVE_ATTEMPT",
            )
            authorize(db, n, "retry")
            state = "needs_recovery" if n["migration_id"] else "pending"
            db.change(
                "item",
                iid,
                state=state,
                blocker=None,
                observation="pending",
                updated_at=now(),
            )
        sync(db, fid)
        return db.get("item", iid)


def reserve(db, n, resource, migration=None):
    """Caller holds BEGIN IMMEDIATE. The attempt key and reservation commit together."""
    f = db.get("flow", n["flow_id"])
    check(f["state"] == "active" and f["approved_at"], "APPROVAL_REQUIRED")
    check(digest(json.loads(f["plan"])) == f["digest"], "PLAN_STALE")
    cap = budget(db, resource)
    check(cap["used"] + n["slots"] <= cap["capacity"], "RESOURCE_CAPACITY")
    check(
        not db.rows(
            """SELECT a.id FROM attempt a JOIN item i ON i.id=a.item_id JOIN node n ON i.node_id=n.id
                         WHERE n.experiment_id=? AND a.finished_at IS NULL""",
            n["experiment_id"],
        ),
        "ACTIVE_ATTEMPT",
    )
    num = (n["attempt_no"] or 0) + 1
    key = ("migration-" + migration) if migration else ("wf-" + uid())
    att = db.add(
        "attempt",
        item_id=n["id"],
        number=num,
        request_id=key,
        migration_id=migration,
        state="dispatching",
        created_at=now(),
    )
    db.add(
        "reservation",
        attempt_id=att["id"],
        resource_id=resource,
        slots=n["slots"],
        acquired_at=now(),
    )
    db.change(
        "item",
        n["id"],
        state="dispatching",
        blocker=None,
        observation="pending",
        updated_at=now(),
    )
    return att


def admit(db, fid, limit):
    out = []
    with db.tx():
        v = snapshot(db, fid)
        if v["state"] != "active":
            return out
        for n in v["nodes"]:
            if len(out) >= min(limit, v["plan"]["spec"]["max_parallel"] - v["busy"]):
                break
            if n["state"] != "ready" or n["kind"] == plans.GATE:
                continue
            pool = budget(db, n["resource_id"])
            if pool["used"] + n["slots"] > pool["capacity"]:
                continue
            try:
                out.append(reserve(db, n, n["resource_id"]))
            except plans.Error as ex:
                if ex.code != "ACTIVE_ATTEMPT":
                    raise
                db.change(
                    "item", n["id"], state="blocked", blocker=ex.code, updated_at=now()
                )
        sync(db, fid)
    return out
