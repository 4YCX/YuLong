import sqlite3
import pytest
from yulong.product import command, execute_request
from yulong.core import Error
from yulong.db import DB, SCHEMA, v2, v3, v4


@pytest.fixture
def project(tmp_path):
    db = DB(tmp_path)
    return db, command(db, "project", name="论文", objective="研究")["id"]


def test_upgrade_legacy(tmp_path, monkeypatch):
    path = tmp_path / "yulong.sqlite3"
    old = sqlite3.connect(path, isolation_level=None)
    old.executescript(SCHEMA + "PRAGMA journal_mode=WAL;PRAGMA user_version=1;")
    v2.migrate(old, None, False)
    v3.migrate(old, None, False)
    old.execute("INSERT INTO project VALUES('p','old','','before','before')")
    old.execute(
        "INSERT INTO task VALUES('t','p','experiment',NULL,'completed','x','y')"
    )
    old.execute("INSERT INTO event VALUES('e','t','task','t','review','info','{}')")

    def snapshot(c):
        return {
            name: [tuple(x) for x in c.execute("SELECT * FROM " + name)]
            for name in ("project", "task", "event")
        }

    before = snapshot(old)
    with monkeypatch.context() as m:
        m.setattr(v4, "DDL", v4.DDL + ";invalid ddl")
        with pytest.raises(sqlite3.OperationalError):
            DB(tmp_path)
    assert (
        old.execute("PRAGMA user_version").fetchone() == (3,)
        and snapshot(old) == before
    )
    db = DB(tmp_path)
    assert (
        snapshot(db.conn) == before
        and db.conn.execute("PRAGMA user_version").fetchone()[0] == 4
    )
    assert not db.rows("PRAGMA foreign_key_check")
    assert command(db, "view")["tasks"][0]["state"] == "completed"
    copies = list(tmp_path.glob("before-v4-*"))
    assert len(copies) == 2
    for path in copies:
        assert (
            snapshot(sqlite3.connect(path)) == before
            and path.stat().st_mode & 0o777 == 0o600
        )


def test_work_without_accounts(project):
    db, pid = project

    def do(op, **kw):
        return command(db, op, project_id=pid, **kw)

    session = do("session", name="standalone")
    assert not session["task_id"] and not session["native_id"]
    t = do("task", name="Write", acceptance="Reviewed")
    do("link", id=session["id"], task_id=t["id"], base=1)
    with pytest.raises(Error, match="INVALID_TRANSITION"):
        do("transition", id=t["id"], base=1, state="Done", confirm=True)
    do("transition", id=t["id"], base=1, state="Review", result="论文初稿")
    do("transition", id=t["id"], base=2, state="Done", confirm=True, reason="checked")
    assert do("view")["knowledge"][0]["state"] == "Candidate"
    assert db.get("task", t["id"])["status"] == "pending"
    assert do("archive", confirm=True, base=1)["state"] == "Archived"
    assert do("restore", confirm=True, base=2)["id"] == pid
    assert not db.rows("SELECT * FROM run")


def test_knowledge_review(project):
    db, pid = project

    def do(op, **kw):
        return command(db, op, project_id=pid, **kw)

    n = do(
        "note",
        name="决策",
        body="不同的实验结果",
        category="Finding",
        tags="research",
        source="manual",
    )
    oid = n["id"]
    assert do("search", query="实验", category="Finding", limit=1) == [n]
    assert do("compile", refs=[oid])["package"]["knowledge_refs"] == []
    review = do(
        "review", id=oid, base=1, action="Confirm", confirm=True, reason="checked"
    )
    assert review["state"] == "Confirmed" and not do("view")["attention"]
    assert do("compile", refs=[oid])["package"]["knowledge_refs"][0]["revision"] == 2
    args = dict(id=oid, base=2, name="revision", category="Finding", body="矛盾")
    assert do("note", **args)["state"] == "Candidate"
    with pytest.raises(Error, match="REVISION_CONFLICT"):
        do("note", **args)
    assert do("view")["attention"][0]["occurrences"] == 2
    assert (
        not do("search", query="实验")
        and len(do("search", query="实验", history=True)) == 2
    )
    assert len(do("history", kind="knowledge", id=oid)) == 3
    assert (
        do(
            "review",
            id=oid,
            base=3,
            action="Reject",
            reason="counterexample",
            confirm=True,
        )["state"]
        == "Draft"
    )
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute("DELETE FROM record_revision")
    with pytest.raises(Error):
        do("note", name="unsafe", category="Note", body="api_key: " + "t" * 20)


def test_drafts_isolation_requests(project):
    db, pid = project
    other = command(db, "project", name="other")["id"]
    req = dict(request_id="first", op="task", name="Research", project_id=pid)
    row = execute_request(db, req)
    assert execute_request(db, req) == row
    with pytest.raises(Error, match="REQUEST_CONFLICT"):
        execute_request(db, dict(req, name="changed"))
    with pytest.raises(Error):
        command(db, "compile", project_id=other, refs=[row["id"]])
    with pytest.raises(Error):
        command(db, "session", project_id=other, task_id=row["id"], name="no")
    command(db, "draft", project_id=pid, editor="note", data={"body": "only here"})
    with pytest.raises(Error, match="DRAFT_CONFLICT"):
        command(db, "draft", project_id=pid, editor="note", data={})
    assert not command(db, "view", project_id=other)["drafts"]
    assert not command(db, "search", project_id=other, query="Research")


def test_index_import(project, tmp_path):
    db, pid = project
    with pytest.raises(Error):
        command(db, "project", name="invalid", root="/missing", index_only=True)
    assert len(command(db, "view")["projects"]) == 1
    command(db, "project", name="root", root=str(tmp_path), index_only=True)
    with pytest.raises(Error, match="PATH_IN_USE"):
        command(db, "project", name="copy", root=str(tmp_path), index_only=True)
    command(db, "project", name="copy", root=str(tmp_path), index_only=True, share=True)
    assert len(command(db, "view")["projects"]) == 3
