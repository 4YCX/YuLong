"""CLI adapters for explicit, scoped requests."""

from pathlib import Path
from yulong.reporting import projection
from . import plans, controller, queue, migrate


def configure(groups, commands):
    projection.configure(groups, commands)
    tick = commands(groups.add_parser("controller"), "tick run")
    for parser in tick.values():
        parser.add_argument("--execution", required=True)
        parser.add_argument("--workers", type=int, default=2)
    tick["run"].add_argument("--interval", type=float, default=3)
    c = commands(
        groups.add_parser("workflow"),
        "import show validate plan approve queue status start pause continue reconcile gate node-retry node-cancel migrate copy sync-copy resume-run handoff",
    )
    for name in (
        "queue",
        "status",
        "start",
        "pause",
        "continue",
        "reconcile",
        "gate",
        "node-retry",
        "node-cancel",
    ):
        c[name].add_argument("id")
        if name in ("gate", "node-retry", "node-cancel"):
            c[name].add_argument("--approve", action="store_true")
    c["handoff"].add_argument("id")
    c["migrate"].add_argument("id")
    c["migrate"].add_argument("--to-workspace", required=True)
    c["migrate"].add_argument("--mode", choices=["direct", "relay"], default="direct")
    c["migrate"].add_argument("--peer-config")
    for name in ("copy", "sync-copy", "resume-run"):
        c[name].add_argument("id")
        c[name].add_argument("--migration", required=True)
        c[name].add_argument("--digest", required=True)
        if name != "sync-copy":
            c[name].add_argument("--approve", action="store_true")
    c["gate"].add_argument("--evidence", required=True)
    c["import"].add_argument("--project", required=True)
    c["import"].add_argument("--spec", type=Path, required=True)
    for k in ("show", "validate", "plan", "approve"):
        c[k].add_argument("id")
    c["plan"].add_argument("--request-id")
    c["approve"].add_argument("--digest", required=True)


def execute(db, a):
    if a.group == "view" or a.action == "handoff":
        return projection.execute(db, a)
    if a.group == "controller":
        if a.action == "run":
            return controller.run(db, a.execution, a.interval, a.workers)
        return controller.tick(db, a.execution, a.workers)
    if a.action in ("start", "pause", "continue"):
        return queue.transition(db, a.id, a.action)
    if a.action == "reconcile":
        return controller.tick(db, a.id, reconcile=True)
    if a.action in ("status", "queue"):
        db.conn.execute("BEGIN")
        try:
            return queue.snapshot(db, a.id)
        finally:
            db.conn.rollback()
    if a.action == "node-cancel":
        return controller.cancel(db, a.id, a.approve)
    if a.action in ("gate", "node-retry"):
        return queue.decide(db, a.id, a.action, a.approve, getattr(a, "evidence", None))
    if a.action == "migrate":
        return migrate.propose(db, a.id, a.to_workspace, a.mode, a.peer_config)
    if a.action in ("copy", "sync-copy", "resume-run"):
        return migrate.decide(
            db, a.id, a.migration, a.digest, a.action, getattr(a, "approve", False)
        )
    if a.action == "import":
        return plans.save(db, a.project, plans.read_spec(a.spec))
    if a.action == "show":
        return plans.show(db, a.id)
    if a.action == "validate":
        return plans.preview(db, a.id)
    if a.action == "plan":
        return plans.plan(db, a.id, a.request_id)
    if a.action == "approve":
        return plans.approve(db, a.id, a.digest)
