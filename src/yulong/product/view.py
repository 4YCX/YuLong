from datetime import datetime
import json
from yulong.core import now, check
from .store import unpack, get


def view(db, q):
    d = dict(
        version=1,
        as_of=now(),
        time=datetime.now().strftime("%H:%M:%S"),
        observation="local",
        partial=[],
        projects=[],
        tasks=[],
        sessions=[],
        knowledge=[],
        assets=[],
        events=[],
        executions=[],
        attention=[],
        services=[],
        environments=[],
        experiments=[],
        resources=[],
    )
    limit = int(q.get("limit", 100))
    offset = int(q.get("offset", 0))
    check(1 <= limit <= 100 and offset >= 0, "INVALID_PAGE")
    pid = q.get("project_id")
    for k in [
        "project",
        "task",
        "knowledge",
        "session",
        "service",
        "environment",
        "experiment",
        "execution",
        "asset",
        "storage",
        "package",
        "permission",
        "plan",
    ]:
        key = k + "s" if k not in ("knowledge", "storage") else k
        source = "record"
        cond = "kind=?"
        args = [k]
        order = "updated_at DESC,rowid DESC"
        if k in ("project", "task"):
            source = k
            cond = "1"
            args = []
        if pid and k not in ("project", "service", "storage", "permission"):
            cond += " AND project_id=?"
            args.append(pid)
        rows = db.rows(
            f"SELECT * FROM {source} WHERE {cond} ORDER BY {order} LIMIT ? OFFSET ?",
            *args,
            limit + 1,
            offset,
        )
        if len(rows) > limit:
            d["partial"].append(key)
        result = []
        for row in rows[:limit]:
            if k in ("task", "project"):
                r = get(db, k, row["id"], row.get("project_id") or row["id"])
                if k == "project":
                    r["updated_at"] = row["updated_at"]
            else:
                r = unpack(row)
            result.append(r)
        d[key] = result
    d["projects"].sort(key=lambda x: not x.get("pinned"))
    d["notifications"] = db.rows(
        "SELECT a.*,a.issue name,'attention' kind,(SELECT count(*) FROM reminder_event e WHERE a.id=e.reminder_id) occurrences FROM reminder a ORDER BY updated_at DESC LIMIT 100"
    )
    for a in d["notifications"]:
        if a["state"] == "Snoozed" and a["until"] <= now():
            a["state"] = "Open"
        if a["state"] == "Open":
            d["attention"].append(a)
    d["events"] = db.rows(
        """SELECT e.rowid cursor,e.id,e.timestamp updated_at,'event' kind,e.entity_type||' · '||e.event_type name,e.severity state,e.entity_id,coalesce(r.project_id,t.project_id,p.id,json_extract(e.sanitized_details,'$.project_id')) project_id
 FROM event e LEFT JOIN record r ON r.id=e.entity_id LEFT JOIN task t ON t.id=e.entity_id LEFT JOIN project p ON p.id=e.entity_id WHERE e.rowid>? ORDER BY e.rowid DESC LIMIT ?""",
        int(q.get("after", 0)),
        limit,
    )
    d["drafts"] = db.rows("SELECT * FROM draft ORDER BY updated_at DESC LIMIT 100")
    for draft in d["drafts"]:
        draft["data"] = json.loads(draft.pop("body"))
    for p in d["projects"]:
        p["active_tasks"] = db.one(
            "SELECT COUNT(*) n FROM task t LEFT JOIN record r ON r.id=t.id WHERE t.project_id=? AND coalesce(r.state,t.status) NOT IN ('Done','Canceled','completed','cancelled')",
            p["id"],
        )["n"]
    if pid:
        for k in ("events", "drafts", "notifications", "attention", "projects"):
            d[k] = [r for r in d[k] if r.get("project_id") == pid]
    return d
