"""Foreground scheduling. The OS lock fences controllers, not remote jobs."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import fcntl
import json
import time
from datetime import datetime, UTC

from yulong import execution, recovery
from yulong.core import Error, check, now, uid
from yulong.db import DB
from . import queue, plans


@contextmanager
def claim(db, fid):
    db.get("flow", fid)
    with (db.root / (fid + ".controller")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Error("CONTROLLER_BUSY") from None
        with db.tx():
            prior = db.rows("SELECT * FROM controller WHERE flow_id=?", fid)
            fields = dict(owner=uid(), heartbeat=now(), state="busy")
            if prior:
                row = prior[0]
                cid = row["id"]
                db.conn.execute(
                    "UPDATE controller SET state='busy',heartbeat=?,owner=?,generation=generation+1 WHERE id=?",
                    (fields["heartbeat"], fields["owner"], cid),
                )
            else:
                cid = db.add("controller", flow_id=fid, generation=1, **fields)["id"]
        try:
            yield
        finally:
            with db.tx():
                db.conn.execute(
                    "UPDATE controller SET state='idle',heartbeat=? WHERE id=?",
                    (now(), cid),
                )


def guard(db, attempt_id, eid, rid, key):
    """Final local fence inside execution.start's Run insertion transaction."""
    r = db.get("resource", rid)
    check(r["lifecycle"] == "registered", "RESOURCE_INACTIVE")
    check(r["connectivity"] != "identity_mismatch", "HOST_IDENTITY_MISMATCH")
    if not attempt_id:
        check(
            not key.startswith("wf-")
            and not db.rows("SELECT 1 FROM attempt WHERE request_id=?", key),
            "REQUEST_CONFLICT",
        )
        pool = queue.budget(db, rid)
        check(pool["used"] + 1 <= pool["capacity"], "RESOURCE_CAPACITY")
        return
    a = db.get("attempt", attempt_id)
    i = db.get("item", a["item_id"])
    f = db.get("flow", i["flow_id"])
    n = db.get("node", i["node_id"])
    held = db.one(
        "SELECT * FROM reservation WHERE attempt_id=? AND released_at IS NULL",
        attempt_id,
    )
    check(f["state"] == "active" and f["approved_at"], "PAUSED")
    check(
        not a["finished_at"]
        and a["request_id"] == key
        and n["experiment_id"] == eid
        and held["resource_id"] == rid,
        "PLAN_STALE",
    )
    pool = queue.budget(db, rid)
    check(pool["used"] <= pool["capacity"], "RESOURCE_CAPACITY")
    document = json.loads(f["plan"])
    exp = db.get("experiment", eid)
    from yulong.workspace.bindings import digest

    check(
        exp["spec_digest"]
        == digest(json.loads(exp["spec"]))
        == document["assignments"][n["key"]]["spec_digest"],
        "PLAN_STALE",
    )
    if a["migration_id"]:
        migration = db.get("migration", a["migration_id"])
        target = json.loads(migration["details"])
        latest = db.one(
            "SELECT id FROM snapshot WHERE binding_id=? ORDER BY rowid DESC LIMIT 1",
            target["workspace"],
        )
        check(
            i["migration_id"] == migration["id"]
            and target["capacity"] == pool["capacity"]
            and target["target_snapshot"] == latest["id"]
            and target["target_identity"] == r["identity_evidence"],
            "PLAN_STALE",
        )
    else:
        assigned = json.loads(f["plan"])["assignments"][n["key"]]
        check(
            assigned["identity"] == r["identity_evidence"]
            and assigned["capacity"] == pool["capacity"],
            "PLAN_STALE",
        )


def settle(db, att, error=None):
    """A missing Run is only safe to release when pre-launch failure is known."""
    with db.tx():
        a = db.get("attempt", att["id"])
        if a["finished_at"]:
            return
        item = db.get("item", a["item_id"])
        rows = db.rows("SELECT * FROM run WHERE request_id=?", a["request_id"])
        if not rows:
            if not error:
                return
            state = "cancelled" if error == "CANCELLED" else "blocked"
            obs, seen, rid = "pending", None, None
        else:
            r = rows[0]
            rid = r["id"]
            state = r["execution_state"]
            obs, seen = r["observation"], r["last_observed_at"]
            error = r["error_code"]
            if state not in execution.TERMINAL:
                state = "uncertain" if obs == "unknown" else "running"
            if state == "succeeded":
                exp = db.get("experiment", r["experiment_id"])
                spec = json.loads(exp["spec"])
                if not spec.get("progress") or r["step"] != exp["target_steps"]:
                    if db.rows(
                        "SELECT 1 FROM checkpoint WHERE run_id=? AND step=?",
                        rid,
                        r["step"],
                    ):
                        state, error = "needs_recovery", "SEGMENT_COMPLETE"
                    else:
                        state, error = "blocked", "NODE_COMPLETION_UNMET"
                elif a["migration_id"]:
                    mid = db.get("migration", a["migration_id"])
                    if (
                        db.get("checkpoint", mid["checkpoint_id"])["resume_validation"]
                        != "verified"
                    ):
                        state, error = "blocked", "RECOVERY_UNVERIFIED"
        ended = state not in queue.LIVE
        if ended:
            res = db.one("SELECT id FROM reservation WHERE attempt_id=?", a["id"])
            db.change("reservation", res["id"], released_at=now())
        if ended or (a["state"], a["run_id"], a["error_code"]) != (state, rid, error):
            db.change(
                "attempt",
                a["id"],
                state=state,
                run_id=rid,
                error_code=error,
                finished_at=now() if ended else None,
            )
        if (item["state"], item["observation"], item["blocker"]) != (state, obs, error):
            db.change(
                "item",
                item["id"],
                state=state,
                observation=obs,
                observed_at=seen,
                blocker=error,
                evidence=rid,
                updated_at=now(),
            )
        else:
            if obs == "unknown":
                db.conn.execute(
                    "UPDATE item SET updated_at=? WHERE id=?", (now(), item["id"])
                )
            db.conn.execute(
                "UPDATE item SET observed_at=? WHERE id=?", (seen, item["id"])
            )


def dispatch(db, a):
    i = db.get("item", a["item_id"])
    n = db.get("node", i["node_id"])
    if a["migration_id"]:
        return recovery.resume(db, a["migration_id"], True, attempt_id=a["id"])
    return execution.start(
        db,
        n["experiment_id"],
        n["binding_id"],
        a["request_id"],
        snapshot_id=n["snapshot_id"],
        attempt_id=a["id"],
    )


def advance(root, a, launch, force=False):
    db = DB(root)
    with closing(db.conn):
        runs = db.rows("SELECT * FROM run WHERE request_id=?", a["request_id"])
        error = None
        try:
            if runs:
                r = runs[0]
                if not force and r["observation"] == "unknown":
                    last = db.get("item", a["item_id"])["updated_at"]
                    if (
                        datetime.now(UTC) - datetime.fromisoformat(last)
                    ).total_seconds() < 60:
                        return
                execution.refresh(db, r["id"])
            elif launch:
                i = db.get("item", a["item_id"])
                if db.get("flow", i["flow_id"])["state"] != "active":
                    return
                dispatch(db, a)
        except Error as e:
            error = e.code
        settle(db, a, error)


def tick(db, fid, workers=2, reconcile=False):
    plans.bounded(workers, 1, 8)
    with claim(db, fid), ThreadPoolExecutor(max_workers=workers) as pool:
        f = db.get("flow", fid)
        check(f["approved_at"] and f["started_at"], "APPROVAL_REQUIRED")
        prior = db.rows(
            """SELECT a.* FROM attempt a JOIN item i ON i.id=a.item_id
            WHERE i.flow_id=? AND a.finished_at IS NULL ORDER BY a.rowid""",
            fid,
        )

        def process(batch, launch):
            futures = [
                pool.submit(advance, db.root, a, launch, reconcile) for a in batch
            ]
            for job in futures:
                job.result()

        process(prior, False)
        with db.tx():
            queue.sync(db, fid)
        if not reconcile and db.get("flow", fid)["state"] == "active":
            unsent = db.rows(
                """SELECT a.* FROM attempt a JOIN item i ON i.id=a.item_id
              LEFT JOIN run r ON r.request_id=a.request_id WHERE i.flow_id=? AND a.finished_at IS NULL
              AND r.id IS NULL ORDER BY a.rowid LIMIT ?""",
                fid,
                workers,
            )
            new = queue.admit(db, fid, workers - len(unsent))
            process(unsent + new, True)
            with db.tx():
                queue.sync(db, fid)
        return queue.snapshot(db, fid)


def run(db, fid, interval, workers):
    check(1 <= interval <= 300, "INVALID_INTERVAL")
    while True:
        v = tick(db, fid, workers)
        if v["state"] != "active":
            return v
        time.sleep(interval)


def cancel(db, iid, approve):
    check(approve, "APPROVAL_REQUIRED")
    fid = db.get("item", iid)["flow_id"]
    with claim(db, fid):
        with db.tx():
            n = db.get("item", iid)
            check(
                n["state"] in (*queue.QUEUED, *queue.LIVE, "blocked", "needs_recovery"),
                "INVALID_STATE",
            )
            authorize = queue.authorize(db, n, "cancel")
            attempts = db.rows(
                "SELECT * FROM attempt WHERE item_id=? AND finished_at IS NULL", iid
            )
            if not attempts:
                db.change(
                    "item",
                    iid,
                    state="cancelled",
                    blocker="CANCELLED",
                    evidence=authorize["id"],
                    updated_at=now(),
                )
            else:
                a = attempts[0]
                rows = db.rows("SELECT id FROM run WHERE request_id=?", a["request_id"])
        if attempts:
            if rows:
                try:
                    execution.refresh(db, rows[0]["id"], "cancel")
                finally:
                    settle(db, a)
            else:
                settle(db, a, "CANCELLED")
        with db.tx():
            queue.sync(db, fid)
        return db.get("item", iid)
