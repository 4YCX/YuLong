"""Manual task and run history with explicit managed-run commands."""

from yulong.core import check, label, now, remote_path
from yulong import execution

TASK = ("pending", "running", "blocked", "completed", "failed", "cancelled")
RUN = ("planned", "running", "succeeded", "failed", "interrupted", "unknown")


def configure(groups, commands):
    task = commands(groups.add_parser("task"), "add update list")
    task["add"].add_argument("--title", required=True)
    task["add"].add_argument("--objective", default="")
    for name in ("add", "list"):
        task[name].add_argument("--project", required=True)
    task["update"].add_argument("id")
    task["update"].add_argument("--status", choices=TASK, required=True)
    run = commands(
        groups.add_parser("run"), "add update list start show refresh logs cancel"
    )
    execution.configure(run)
    for name in ("add", "list"):
        run[name].add_argument("--task", required=True)
    for key in ("resource", "agent", "summary", "cwd", "resumed-from"):
        run["add"].add_argument("--" + key, required=key == "resource")
    run["add"].add_argument("--slots", type=int, choices=range(65), default=0)
    run["add"].add_argument("--status", choices=RUN, default="running")
    run["update"].add_argument("id")
    run["update"].add_argument("--status", choices=RUN)
    run["update"].add_argument("--progress", type=float)
    run["update"].add_argument("--evidence")


def execute(db, a):
    if a.group == "run" and a.action not in ("add", "update", "list"):
        return execution.execute(db, a)
    with db.tx():
        if a.group == "task":
            if a.action == "update":
                return db.change(
                    "task",
                    db.get("task", a.id)["id"],
                    status=a.status,
                    updated_at=now(),
                )
            pid = db.get("project", a.project)["id"]
            if a.action == "list":
                return db.rows("SELECT * FROM task WHERE project_id=?", pid)
            return db.add(
                "task",
                project_id=pid,
                title=label(a.title),
                objective=label(a.objective) if a.objective else "",
                status="pending",
                created_at=now(),
                updated_at=now(),
            )
        if a.action == "update":
            run = db.get("run", a.id)
            check(run["kind"] == "manual", "MANAGED_RUN")
            fields = {}
            if a.status:
                check(not run["ended_at"] or a.status == run["status"], "RUN_CLOSED")
                fields["status"] = a.status
                if a.status == "running" and not run["started_at"]:
                    fields["started_at"] = now()
                if a.status in RUN[2:5] and not run["ended_at"]:
                    fields["ended_at"] = now()
            if a.progress is not None:
                check(0 <= a.progress <= 100, "INVALID_PROGRESS")
                fields["progress"] = a.progress
            if a.evidence:
                fields["evidence_ref"] = label(a.evidence)
            check(fields)
            return db.change("run", a.id, **fields)
        task = db.get("task", a.task)
        if a.action == "list":
            return db.rows("SELECT * FROM run WHERE task_id=?", a.task)
        resource = db.get("resource", a.resource)
        if a.resumed_from:
            check(
                db.get("run", a.resumed_from)["task_id"] == task["id"], "TASK_MISMATCH"
            )
        return db.add(
            "run",
            task_id=a.task,
            resource_id=resource["id"],
            declared_slots=a.slots,
            agent_label=label(a.agent) if a.agent else None,
            status=a.status,
            command_summary=label(a.summary) if a.summary else None,
            cwd=remote_path(a.cwd) if a.cwd else None,
            started_at=now() if a.status != "planned" else None,
            ended_at=now() if a.status in RUN[2:5] else None,
            resumed_from_run_id=a.resumed_from,
        )
