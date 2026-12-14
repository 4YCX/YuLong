"""Private document store. IDs are never looked up by title."""

import hashlib
import json
import re
from yulong.core import now, uid, label, check, dump

SECRET = re.compile(
    r"(?i)(?:\b(?:password|passwd|secret|token|api[_-]?key|authorization|密码|口令)\s*['\"]?\s*[:=：]\s*['\"]?\S+|bearer\s+\S+|-----BEGIN [\w ]*PRIVATE KEY|(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{12,}|://[^/\s]+@)"
)
PRIVATE = re.compile(
    r"(?i)(?:\b(?:\d{1,3}\.){3}\d{1,3}\b|(?:^|[\s\"'=:])/(?:home|root|mnt|tmp|data|srv|opt)/\S*|[A-Z]:\\\S+|[\w.-]+@[\w.-]+)"
)


def digest(v):
    return hashlib.sha256(
        json.dumps(v, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()


def clean(v, limit=65536):
    check(
        isinstance(v, str) and len(v.encode()) <= limit and "\0" not in v,
        "INVALID_TEXT",
    )
    check(not SECRET.search(v), "SENSITIVE_INPUT")
    return v


def required(q, k):
    return label(clean(q.get(k, ""), 2048).strip())


def exact(db, pid):
    return db.one("SELECT * FROM project WHERE id=?", pid)


def unpack(r):
    return {
        **json.loads(r["details"]),
        **{k: v for k, v in r.items() if k != "details"},
    }


def get(db, kind, oid, pid):
    rows = db.rows(
        "SELECT * FROM record WHERE id=? AND kind=? AND project_id IS ?", oid, kind, pid
    )
    if rows:
        return unpack(rows[0])
    if kind == "project":
        check(oid == pid, "WRONG_PROJECT")
        return dict(
            **exact(db, pid), project_id=pid, kind=kind, state="Active", revision=0
        )
    if kind == "task":
        t = db.one("SELECT * FROM task WHERE id=? AND project_id=?", oid, pid)
        return dict(
            **t,
            name=t["title"],
            kind=kind,
            state=t["status"],
            revision=0,
            source="legacy",
        )
    check(False, "NOT_FOUND")


def save(
    db, kind, pid, name, state, details, old=None, base=None, reason="create", oid=None
):
    check(db.conn.in_transaction)
    ts = now()
    oid = old["id"] if old else oid or uid()
    if old:
        check(old["revision"] == base, "REVISION_CONFLICT", current=old["revision"])
    n = old["revision"] + 1 if old else 1
    values = (
        kind,
        pid,
        label(name),
        state,
        n,
        dump(details),
        old["created_at"] if old and old["created_at"] else ts,
        ts,
        oid,
    )
    if n == 1:
        db.conn.execute(
            "INSERT INTO record(kind,project_id,name,state,revision,details,created_at,updated_at,id) VALUES(?,?,?,?,?,?,?,?,?)",
            values,
        )
    else:
        db.conn.execute(
            "UPDATE record SET kind=?,project_id=?,name=?,state=?,revision=?,details=?,created_at=?,updated_at=? WHERE id=?",
            values,
        )
    row = get(db, kind, oid, pid)
    db.conn.execute(
        "INSERT INTO record_revision VALUES(?,?,?,?,?,?,?,?)",
        (
            oid,
            n,
            n - 1 or None,
            dump(row),
            digest(row),
            details.get("author", "user"),
            reason,
            ts,
        ),
    )
    db.event(kind, oid, reason, revision=n, project_id=pid)
    if pid:
        db.conn.execute("UPDATE project SET updated_at=? WHERE id=?", (ts, pid))
    return row


def change(db, r, q, reason, state=None, **extra):
    details = (
        json.loads(db.one("SELECT details FROM record WHERE id=?", r["id"])["details"])
        if r["revision"]
        else {}
    )
    return save(
        db,
        r["kind"],
        r["project_id"],
        extra.pop("name", r["name"]),
        state or r["state"],
        {**details, **extra},
        r,
        q.get("base"),
        reason,
    )


def remind(db, pid, oid, issue):
    t = now()
    eid = db.one("SELECT id FROM event ORDER BY rowid DESC LIMIT 1")["id"]
    rows = db.rows(
        "SELECT id FROM reminder WHERE entity_id=? AND project_id IS ? AND issue=?",
        oid,
        pid,
        issue,
    )
    if rows:
        key = rows[0]["id"]
        db.conn.execute(
            "UPDATE reminder SET seen=0,state=CASE WHEN state='Snoozed' AND until>? THEN state ELSE 'Open' END,resolution=NULL,updated_at=? WHERE id=?",
            (t, t, key),
        )
    else:
        key = uid()
        db.conn.execute(
            "INSERT INTO reminder VALUES(?,?,?,?,'Open',0,NULL,NULL,?)",
            (key, pid, oid, issue, t),
        )
    db.conn.execute("INSERT INTO reminder_event VALUES(?,?)", (key, eid))


def resolve(db, oid, issue, reason):
    db.conn.execute(
        "UPDATE reminder SET state='Resolved',resolution=?,updated_at=? WHERE entity_id=? AND issue=?",
        (reason, now(), oid, issue),
    )


def reference(db, pid, oid):
    for sql in (
        "SELECT kind,name,revision FROM record WHERE id=? AND project_id=?",
        "SELECT 'task' kind,title name,1 revision FROM task WHERE id=? AND project_id=?",
        "SELECT 'asset' kind,name,1 revision FROM artifact WHERE id=? AND project_id=?",
        "SELECT 'run' kind,t.title name,1 revision FROM run r JOIN task t ON t.id=r.task_id WHERE r.id=? AND t.project_id=?",
        "SELECT 'experiment' kind,e.name,e.revision FROM experiment e JOIN task t ON t.id=e.task_id WHERE e.id=? AND t.project_id=?",
    ):
        if rows := db.rows(sql, oid, pid):
            return dict(id=oid, **rows[0])
    check(False, "INVALID_REFERENCE")


def refs(db, pid, values):
    check(isinstance(values, list) and len(values) <= 50)
    return [reference(db, pid, oid) for oid in dict.fromkeys(values)]
