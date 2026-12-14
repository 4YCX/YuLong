"""Versioned, headless Desktop API. One JSON request on stdin."""

import json
from yulong.core import Error, check, dump, now, uid
from yulong.reporting.projection import read
from .store import required, clean, digest, get, exact
from . import projects, memory, view


def query(db, q):
    op = q["op"]
    if op == "view":
        return view.view(db, q)
    pid = q["project_id"]
    exact(db, pid)
    if op == "search":
        return memory.search(db, pid, q)
    if op == "compile":
        return memory.compile_context(db, pid, q)
    if op == "history":
        r = get(db, q["kind"], q["id"], pid)
        return [
            dict(
                **{k: v for k, v in row.items() if k != "snapshot"},
                snapshot=json.loads(row["snapshot"]),
            )
            for row in db.rows(
                "SELECT * FROM record_revision WHERE record_id=? ORDER BY number DESC LIMIT 50",
                r["id"],
            )
        ]
    check(False, "UNKNOWN_QUERY")


def mutate(db, q):
    op = q["op"]
    pid = q.get("project_id")
    if pid or op not in ("project", "attention"):
        exact(db, pid)
    if op == "note":
        return memory.note(db, pid, q)
    if op == "review":
        return memory.review(db, pid, q)
    return projects.edit(db, op, pid, q)


def execute_request(db, q):
    try:
        check(isinstance(q, dict))
        op = required(q, "op")
        clean(dump(q), 262144)
        if op in ("view", "search", "compile", "history"):
            return read(db, query, q)
        key = required(q, "request_id")
        sha = digest(q)
        with db.tx():
            old = db.rows("SELECT * FROM receipt WHERE request_id=?", key)
            if old:
                check(sha == old[0]["digest"], "REQUEST_CONFLICT")
                return json.loads(old[0]["result"])
            r = mutate(db, q)
            db.conn.execute(
                "INSERT INTO receipt VALUES(?,?,?,?)", (key, sha, dump(r), now())
            )
            return r
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
        raise Error("INVALID_INPUT") from exc


def command(db, op, **kw):
    return execute_request(db, dict(op=op, request_id=uid(), **kw))
