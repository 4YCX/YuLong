from pathlib import Path
from datetime import datetime, UTC, timedelta
import re
from yulong.core import check, now, dump
from .store import save, get, change, required, remind, resolve, refs

TRANSITIONS = {
    "Draft": ["Todo", "Canceled"],
    "Todo": ["InProgress", "Blocked", "Canceled", "Review"],
    "InProgress": ["Blocked", "Review", "Canceled"],
    "Blocked": ["InProgress", "Todo", "Canceled"],
    "Review": ["InProgress", "Done", "Canceled"],
    "Canceled": ["Todo"],
    "Done": ["InProgress"],
}


def project(db, q, pid):
    name = required(q, "name")
    previous = get(db, "project", pid, pid) if pid else None
    fields = {
        k: q.get(k, "")
        for k in (
            "stage",
            "description",
            "objective",
            "acceptance",
            "tags",
            "next_step",
            "root",
            "type",
            "resource_id",
        )
    }
    fields["type"] = fields["type"] or "General"
    check(fields["type"] in ("General", "AI Research", "Software", "Custom"))
    path = fields["root"]
    if path:
        if fields["resource_id"]:
            from yulong.resources import active
            from yulong.core import remote_path

            fields["identity"] = active(db, fields["resource_id"])[0][
                "identity_evidence"
            ]
            remote_path(path)
        elif path.startswith("https://"):
            check(re.fullmatch(r"https://[\w.-]+/[\w./-]+", path), "INVALID_URL")
        else:
            root = Path(path).expanduser()
            check(
                root.is_absolute() and root.is_dir() and not root.is_symlink(),
                "INVALID_DIRECTORY",
            )
            fields["root"] = str(root.resolve())
        conflict = db.rows(
            "SELECT id FROM record WHERE kind='project' AND id IS NOT ? AND json_extract(details,'$.root')=? AND json_extract(details,'$.resource_id')=?",
            pid,
            fields["root"],
            fields["resource_id"],
        )
        check(not conflict or q.get("share") is True, "PATH_IN_USE")
        check(q.get("index_only") is True, "PREVIEW_REQUIRED")
    check(
        not db.rows("SELECT id FROM project WHERE name=? AND id IS NOT ?", name, pid),
        "PROJECT_EXISTS",
    )
    fields["pinned"] = bool(previous and previous.get("pinned"))
    if not previous:
        pid = db.add(
            "project",
            name=name,
            description=fields["description"],
            created_at=now(),
            updated_at=now(),
        )["id"]
    else:
        db.change(
            "project",
            pid,
            name=name,
            description=fields["description"],
            updated_at=now(),
        )
    return save(
        db,
        "project",
        pid,
        name,
        previous["state"] if previous else "Active",
        fields,
        previous,
        q.get("base"),
        "objective" if previous else "create",
        pid,
    )


def edit(db, op, pid, q):
    oid = q.get("id")
    if op == "project":
        return project(db, q, pid)
    if op in ("archive", "restore", "pin", "unregister"):
        p = get(db, "project", pid, pid)
        check(op == "pin" or q.get("confirm") is True, "APPROVAL_REQUIRED")
        state = {
            "archive": "Archived",
            "restore": "Active",
            "unregister": "Unregistered",
        }.get(op, p["state"])
        return change(
            db,
            p,
            q,
            op,
            state,
            pinned=not p.get("pinned") if op == "pin" else p.get("pinned", False),
        )
    if op == "task":
        name = required(q, "name")
        state = q.get("state", "Todo")
        check(
            state in ("Draft", "Todo")
            and q.get("mode", "Manual") in ("Manual", "External", "Agent")
        )
        task = db.add(
            "task",
            project_id=pid,
            title=name,
            objective=name,
            status="pending",
            created_at=now(),
            updated_at=now(),
        )
        return save(
            db,
            "task",
            pid,
            name,
            state,
            dict(
                acceptance=q.get("acceptance", ""),
                description=q.get("description", ""),
                owner=q.get("owner", ""),
                priority=q.get("priority", ""),
                mode=q.get("mode", "Manual"),
                context=refs(db, pid, q.get("refs", [])),
            ),
            oid=task["id"],
        )
    if op == "transition":
        r = get(db, "task", oid, pid)
        state = q.get("state")
        prev = {
            "pending": "Todo",
            "running": "InProgress",
            "completed": "Done",
            "cancelled": "Canceled",
            "failed": "Blocked",
            "blocked": "Blocked",
        }.get(r["state"], r["state"])
        manual = r.get("mode", "Manual") == "Manual" and not r.get("acceptance")
        check(
            state in TRANSITIONS[prev]
            or state == "Done"
            and manual
            and prev in ("Todo", "InProgress"),
            "INVALID_TRANSITION",
        )
        if state in ("Canceled", "Done"):
            check(q.get("confirm") is True, "APPROVAL_REQUIRED")
        if state == "Blocked" or prev == "Review":
            required(q, "reason")
        result = change(
            db,
            r,
            q,
            "transition",
            state,
            reason_text=q.get("reason", ""),
            result=q.get("result") or r.get("result", ""),
            evidence=refs(db, pid, q.get("refs", [])),
        )
        resolve(db, oid, "Task review", state)
        resolve(db, oid, "Task blocked", state)
        if state in ("Review", "Blocked"):
            remind(db, pid, oid, "Task review" if state == "Review" else "Task blocked")
        if state == "Done" and result.get("result"):
            from .memory import note

            note(
                db,
                pid,
                dict(
                    name=r["name"],
                    body=result["result"],
                    category="Finding",
                    source="Task review",
                    refs=[oid],
                ),
            )
        return result
    if op == "session":
        task = q.get("task_id") or None
        if task:
            get(db, "task", task, pid)
        env = q.get("environment_id") or None
        service = q.get("service_id") or None
        if env:
            check(
                get(db, "environment", env, pid)["state"] == "Active",
                "ENVIRONMENT_UNAVAILABLE",
            )
        if service:
            check(
                get(db, "service", service, None)["state"] == "Active",
                "SERVICE_UNAVAILABLE",
            )
        return save(
            db,
            "session",
            pid,
            required(q, "name"),
            "External" if service else "Manual",
            dict(
                task_id=task,
                service_id=service,
                environment_id=env,
                native_id=q.get("native_id") or None,
                source="manual",
                notes=q.get("notes", ""),
            ),
        )
    if op == "link":
        s = get(db, "session", oid, pid)
        task = get(db, "task", q["task_id"], pid)
        return change(db, s, q, "link", task_id=task["id"])
    if op == "attention":
        r = db.one("SELECT * FROM reminder WHERE id=? AND project_id IS ?", oid, pid)
        action = q["action"]
        check(action in ("Snoozed", "Dismissed", "Resolved", "Read", "Open"))
        check(
            action != "Resolved" or q.get("confirm") is True and q.get("reason"),
            "APPROVAL_REQUIRED",
        )
        until = (
            (datetime.now(UTC) + timedelta(minutes=30)).isoformat()
            if action == "Snoozed"
            else None
        )
        if action == "Read":
            db.conn.execute("UPDATE reminder SET seen=1 WHERE id=?", (oid,))
        else:
            db.conn.execute(
                "UPDATE reminder SET state=?,until=?,resolution=?,updated_at=? WHERE id=?",
                (action, until, q.get("reason"), now(), oid),
            )
        db.event("attention", oid, action, project_id=pid)
        return dict(id=oid, state=action if action != "Read" else r["state"])
    if op == "draft":
        k = required(q, "editor")
        target = oid or ""
        if target:
            get(db, "knowledge", target, pid)
        key = (pid, k, target)
        old = db.rows(
            "SELECT updated_at FROM draft WHERE project_id=? AND editor=? AND object_id=?",
            *key,
        )
        if old:
            check(q.get("previous") == old[0]["updated_at"], "DRAFT_CONFLICT")
        db.conn.execute(
            "INSERT OR REPLACE INTO draft VALUES(?,?,?,?,?,?)",
            (*key, q.get("base", 0), dump(q["data"]), now()),
        )
        return dict(id=target, state="Draft")
    check(False, "UNKNOWN_COMMAND")
