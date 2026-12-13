import sys
import sqlite3
import subprocess
import pytest
from yulong.db import DB, SCHEMA, v2
from yulong.core import Error
from yulong.workspace import bindings as w


def test_legacy_backup_rollback(tmp_path, monkeypatch):
    conn = sqlite3.connect(tmp_path / "yulong.sqlite3")
    conn.executescript(
        SCHEMA
        + """
    PRAGMA user_version=1;
    PRAGMA journal_mode=WAL;
    INSERT INTO project VALUES('p','legacy','','time','time');
    INSERT INTO task(id,project_id,title,status) VALUES('t','p','test','pending');
    INSERT INTO resource(id,alias,lifecycle,connectivity) VALUES('a','a','registered','offline');
    INSERT INTO run(id,task_id,resource_id,status) VALUES('r','t','a','running');
    INSERT INTO event VALUES('e','time','run','r','created','info','{}');
    """
    )
    with monkeypatch.context() as patch:
        patch.setattr(v2, "DDL", v2.DDL + ";invalid statement;")
        with pytest.raises(sqlite3.OperationalError):
            DB(tmp_path)
    assert conn.execute("PRAGMA user_version").fetchone() == (1,)
    assert not conn.execute(
        "SELECT * FROM sqlite_master WHERE name='binding'"
    ).fetchall()
    db = DB(tmp_path)
    assert DB(tmp_path).get("run", "r")["kind"] == "manual"
    assert db.rows("select id from event") == [{"id": "e"}]
    assert not db.rows("PRAGMA foreign_key_check")
    assert db.conn.execute("PRAGMA user_version").fetchone()[0] == 3
    backups = list(tmp_path.glob("before-v2-*.sqlite3"))
    assert len(backups) == 2
    for path in backups:
        old = sqlite3.connect(path)
        assert old.execute("select task_id from run").fetchone() == ("t",)
        assert old.execute("pragma user_version").fetchone()[0] == 1
        assert path.stat().st_mode & 0o777 == 0o600


def repository(path, script="print('ok')"):
    path.mkdir()
    (path / "config.json").write_text("{}")
    (path / "train.py").write_text(script)

    def git(*args):
        subprocess.run(["git", "-C", path, *args], check=True, capture_output=True)

    git("init", "-q")
    git("add", "config.json", "train.py")
    git(
        "-c",
        "user.name=Demo",
        "-c",
        "user.email=demo@localhost",
        "commit",
        "-qm",
        "demo",
    )


def test_binding_and_checkout(lab, tmp_path):
    src = tmp_path / "source"
    repository(src)
    b = w.bind(lab, "demo", None, str(src))
    assert b == w.bind(lab, "demo", None, str(src))
    s = w.snapshot(lab, b["id"], sys.executable, "config.json")
    assert s["reproducible"]
    dst = w.bind(lab, "demo", "b", str(tmp_path / "target"))
    w.invoke(lab, dst, "checkout", source=str(src), commit=s["git_commit"])
    with pytest.raises(Error, match="WORKSPACE_CONFLICT"):
        w.invoke(lab, dst, "checkout", source=str(src), commit=s["git_commit"])
    d = w.snapshot(lab, dst["id"], sys.executable, "config.json", ["missing-dep-xyz"])
    assert d["config_hash"] == s["config_hash"]
    with pytest.raises(Error, match="ENV_INCOMPATIBLE"):
        w.validate(lab, d["id"])
    (src / "extra").touch()
    with pytest.raises(Error, match="CODE_NOT_REPRODUCIBLE"):
        w.validate(lab, s["id"])
    assert not w.snapshot(lab, b["id"], sys.executable)["reproducible"]
    with pytest.raises(sqlite3.IntegrityError), lab.tx():
        lab.change("snapshot", s["id"], dirty=1)
