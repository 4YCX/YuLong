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
