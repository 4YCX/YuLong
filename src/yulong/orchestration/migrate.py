"""Attach Phase 02 recovery to a node without changing its original assignment."""

from yulong import recovery
from yulong.core import check, now
from yulong.workspace.bindings import digest
from . import queue, controller


def segment(db, iid):
    i = db.get("item", iid)
    check(i["state"] == "needs_recovery", "NODE_COMPLETION_UNMET")
    n = db.get("node", i["node_id"])
    ck = db.one(
        """SELECT c.* FROM checkpoint c JOIN attempt a ON a.run_id=c.run_id
               WHERE a.item_id=? AND a.state='needs_recovery' ORDER BY a.number DESC LIMIT 1""",
        iid,
    )
    check(ck["experiment_id"] == n["experiment_id"], "EXPERIMENT_MISMATCH")
    return i, n, ck


def propose(db, iid, target, mode="direct", config=None):
    i, n, ck = segment(db, iid)
    with controller.claim(db, i["flow_id"]):
        segment(db, iid)
        p = recovery.plan(db, n["experiment_id"], ck["id"], target, mode, config)
        with db.tx():
            db.change(
                "item",
                iid,
                migration_id=p["id"],
                blocker=p["last_error"] or "COPY_APPROVAL_REQUIRED",
                updated_at=now(),
            )
            db.event("item", iid, "migration_plan", migration_id=p["id"])
        check(
            p["status"] == "checked",
            "MIGRATION_BLOCKED",
            reason=p["last_error"],
            plan_id=p["id"],
        )
        return p


def validated(db, iid, pid, sha):
    i, n, ck = segment(db, iid)
    check(i["migration_id"] == pid, "PLAN_STALE")
    p = recovery.show(db, pid)
    d = p["details"]
    check(
        p["checkpoint_id"] == ck["id"]
        and p["experiment_id"] == n["experiment_id"]
        and d["source_run"] == ck["run_id"]
        and d.get("workflow_item") == iid
        and d.get("target_snapshot") == p["snapshot_id"]
        and p["plan_digest"] == digest(d) == sha,
        "PLAN_STALE",
    )
    snap = db.one(
        "SELECT id FROM snapshot WHERE binding_id=? ORDER BY rowid DESC LIMIT 1",
        d["workspace"],
    )
    check(snap["id"] == p["snapshot_id"], "PLAN_STALE")
    resource = db.get("resource", d["resource_id"])
    check(resource["connectivity"] != "identity_mismatch", "HOST_IDENTITY_MISMATCH")
    check(
        resource["lifecycle"] == "registered"
        and resource["identity_evidence"] == d["target_identity"]
        and resource["max_managed_slots"] == d["capacity"],
        "PLAN_STALE",
    )
    return p


def decide(db, iid, pid, sha, action, approve):
    check(approve or action == "sync-copy", "APPROVAL_REQUIRED")
    fid = db.get("item", iid)["flow_id"]
    with controller.claim(db, fid):
        with db.tx():
            p = validated(db, iid, pid, sha)
            v = queue.snapshot(db, fid)
            n = next(row for row in v["nodes"] if row["id"] == iid)
            if action == "resume-run":
                check(v["state"] == "active", "PAUSED")
                check(v["busy"] < v["plan"]["spec"]["max_parallel"], "MAX_PARALLEL")
                check(p["status"] == "ready" and p["approved_at"], "MIGRATION_BLOCKED")
                check(
                    not db.rows("SELECT id FROM attempt WHERE migration_id=?", pid),
                    "REPLAN_REQUIRED",
                )
                check(
                    db.rows(
                        "SELECT id FROM approval WHERE item_id=? AND action='copy' AND digest=?",
                        iid,
                        sha,
                    ),
                    "APPROVAL_REQUIRED",
                )
                queue.authorize(db, n, action, pid, sha)
                return queue.reserve(db, n, p["details"]["resource_id"], pid)
            if action == "copy":
                queue.authorize(db, n, action, pid, sha)
            else:
                check(p["approved_at"], "APPROVAL_REQUIRED")
        try:
            return recovery.apply(
                db,
                pid,
                approve=action == "copy",
                reconcile=action == "sync-copy",
                workflow_item=iid,
            )
        finally:
            with db.tx():
                current = db.get("migration", pid)
                reason = (
                    "RESUME_APPROVAL_REQUIRED"
                    if current["status"] == "ready"
                    else current["last_error"] or "COPY_PENDING"
                )
                if db.get("item", iid)["blocker"] != reason:
                    db.change("item", iid, blocker=reason, updated_at=now())
