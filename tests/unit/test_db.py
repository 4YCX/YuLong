import subprocess
import json
import sqlite3
import pytest
from yulong.db import DB


def test_restart(tmp_path):
    def cli(*args):
        return json.loads(
            subprocess.check_output(
                ["yulong", "--state-dir", tmp_path, *args, "--json"]
            )
        )

    assert cli("init")["schema"] == 1
    assert cli("doctor")["ssh"]
    obj = cli("project", "add", "--name", "demo")
    assert cli("project", "add", "--name", "demo") == obj
    assert cli("project", "list") == [obj]
    db = DB(tmp_path)
    assert len(db.rows("SELECT * FROM event")) == 1
    with pytest.raises(sqlite3.IntegrityError), db.tx():
        db.add("task", title="bad", project_id="unknown", status="pending")
    assert not db.rows("PRAGMA foreign_key_check")
    assert (tmp_path / "yulong.sqlite3").stat().st_mode & 0o777 == 0o600


def test_json_usage_errors():
    p = subprocess.run(["yulong", "project", "add", "--json"], capture_output=True)
    assert p.returncode == 2 and json.loads(p.stderr)["error"] == "INVALID_ARGUMENTS"


def test_newer_schema_stops(tmp_path):
    from yulong.core import Error

    db = DB(tmp_path)
    db.conn.execute("PRAGMA user_version=99")
    with pytest.raises(Error, match="SCHEMA_TOO_NEW"):
        DB(tmp_path)
    assert db.conn.execute("PRAGMA user_version").fetchone()[0] == 99
