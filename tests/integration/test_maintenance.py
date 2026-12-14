import json
import sqlite3
import pytest
from yulong.core import Error
from yulong.product import command, execute_request
from yulong.db import DB


def test_private_backup_and_recovery(tmp_path):
    source = tmp_path / "source"
    db = DB(source)
    p = command(db, "project", name="Research")
    command(
        db,
        "note",
        project_id=p["id"],
        category="Decision",
        name="Review",
        body="private research",
    )
    health = command(db, "diagnostics")
    assert health["integrity"] == "ok" and health["schema"] == 4
    assert "private research" not in json.dumps(health) and str(
        source
    ) not in json.dumps(health)
    with pytest.raises(Error, match="APPROVAL_REQUIRED"):
        command(db, "backup")
    q = dict(op="backup", request_id="snapshot", confirm=True)
    saved = execute_request(db, q)
    assert saved == execute_request(db, q)
    path = source / saved["file"]
    assert path.stat().st_mode & 0o777 == 0o600
    target = tmp_path / "restored"
    target.mkdir(mode=0o700)
    with (
        sqlite3.connect(path) as src,
        sqlite3.connect(target / "yulong.sqlite3") as dst,
    ):
        src.backup(dst)
    restored = command(DB(target), "view")
    assert (
        restored["projects"][0]["id"] == p["id"]
        and restored["knowledge"][0]["body"] == "private research"
    )


def test_review_filters_and_attention_scope(tmp_path):
    db = DB(tmp_path)
    pid = command(db, "project", name="Scope")["id"]
    other = command(db, "project", name="Other")["id"]

    def do(op, **kw):
        return command(db, op, project_id=pid, **kw)

    t = do("task", name="Record")
    with pytest.raises(Error):
        command(db, "execution", project_id=other, name="Attempt", task_id=t["id"])
    with pytest.raises(Error):
        command(db, "execution", name="Attempt", task_id=t["id"])
    for i in range(4):
        do(
            "note",
            name=f"Result {i}",
            body="结论 and Evidence",
            category="Finding",
            source="review",
        )
    db.conn.close()
    db = DB(tmp_path)
    query = dict(
        query="evidence",
        state="Candidate",
        source="review",
        category="Finding",
        limit=2,
    )
    first = do("search", **query)
    assert len(first) == 2 and do("search", offset=2, **query) != first
    assert not command(db, "search", project_id=other, **query)
    with pytest.raises(Error, match="INVALID_PAGE"):
        do("search", limit=101)
    oid = do("view")["attention"][0]["id"]
    assert command(db, "view")["attention"][0]["id"] == oid
    with pytest.raises(Error):
        do("attention", id=oid, action="Resolved")
    assert do("view")["attention"][0]["id"] == oid
    for action in ("Read", "Snoozed", "Open", "Dismissed"):
        do("attention", id=oid, action=action)
        state = next(r for r in do("view")["notifications"] if r["id"] == oid)
        assert state["seen"] and state["state"] == (
            "Open" if action == "Read" else action
        )
    assert oid not in [x["id"] for x in do("view")["attention"]]
    for n in first:
        do(
            "review",
            id=n["id"],
            action="Confirm",
            base=1,
            confirm=True,
            reason="Checked",
        )
    do(
        "review",
        id=first[1]["id"],
        action="Supersede",
        successor=first[0]["id"],
        base=2,
        confirm=True,
        reason="New evidence",
    )
    assert do("compile", refs=[first[1]["id"]])["package"]["excluded"] == [
        [first[1]["id"], "Superseded"]
    ]
