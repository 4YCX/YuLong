from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import subprocess
import json
import pytest
from yulong.core import now, Error
from yulong.db import DB, v2, v3, SCHEMA
from yulong.orchestration import plans


def legacy(path):
    cn = sqlite3.connect(path / "yulong.sqlite3", isolation_level=None)
    cn.executescript(SCHEMA + "PRAGMA journal_mode=WAL;PRAGMA user_version=1;")
    v2.migrate(cn, None, False)
    cn.execute("INSERT INTO project VALUES('p','old','','t','t')")
    cn.execute("INSERT INTO event VALUES('e','t','project','p','created','info','{}')")
    return cn


def test_v3_rollback(tmp_path, monkeypatch):
    cn = legacy(tmp_path)
    with monkeypatch.context() as m:
        m.setattr(v3, "DDL", v3.DDL + ";bad sql;")
        with pytest.raises(sqlite3.OperationalError):
            DB(tmp_path)
    assert cn.execute("PRAGMA user_version").fetchone() == (2,)
    assert not cn.execute("SELECT * FROM sqlite_master WHERE name='node'").fetchall()

    def open_db(i):
        db = DB(tmp_path)
        assert db.get("project", "old")["id"] == "p"
        assert db.rows("SELECT id FROM event") == [{"id": "e"}]
        assert not db.rows("PRAGMA foreign_key_check")
        db.conn.close()

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(open_db, range(6)))
    backups = list(tmp_path.glob("before-v3-*.sqlite3"))
    assert len(backups) == 2
    for f in backups:
        old = sqlite3.connect(f)
        assert old.execute("PRAGMA user_version").fetchone() == (2,)
        assert old.execute("select id from event").fetchone() == ("e",)
        assert f.stat().st_mode & 0o777 == 0o600
    cn.close()


@pytest.fixture
def graph(tmp_path):
    db = DB(tmp_path)
    pid = db.project("demo")["id"]
    with db.tx():
        nodes = [
            dict(
                key=k,
                kind="manual_gate",
                task_id=db.add(
                    "task", project_id=pid, title=k, status="pending", created_at=now()
                )["id"],
                completion=dict(type="manual_approval"),
            )
            for k in "pabc"
        ]
    return db, dict(
        schema_version=1,
        name="test",
        max_parallel=2,
        nodes=nodes,
        edges=[["p", "a"], ["p", "b"], ["a", "c"], ["b", "c"]],
    )


def test_version_cli(graph):
    db, spec = graph

    def cli(*args):
        return json.loads(
            subprocess.check_output(
                ["yulong", "--state-dir", db.root, "workflow", *args, "--json"]
            )
        )

    path = Path(db.root) / "graph.json"
    path.write_text(json.dumps(spec))
    r = cli("import", "--project", "demo", "--spec", path)
    assert cli("validate", r["id"])["order"] == list("pabc")
    f = cli("plan", r["id"], "--request-id", "demo")
    assert cli("plan", r["id"], "--request-id", "demo") == f
    assert cli("approve", f["id"], "--digest", f["digest"])["state"] == "approved"
    rev = plans.save(db, "demo", dict(spec, max_parallel=1))
    other = plans.plan(db, rev["id"])
    assert rev["number"] == 2 and other["digest"] != f["digest"]
    with pytest.raises(Error, match="PLAN_STALE"):
        plans.approve(db, other["id"], f["digest"])
    with pytest.raises(sqlite3.IntegrityError), db.tx():
        db.change("flow", f["id"], digest="altered")
    assert len(cli("show", rev["workflow_id"])["revisions"]) == 2


@pytest.mark.parametrize(
    "edge,reason",
    [
        (["c", "p"], "WORKFLOW_CYCLE"),
        (["a", "a"], "WORKFLOW_CYCLE"),
        (["p", "a"], "DUPLICATE_EDGE"),
        (["d", "x"], "INVALID_EDGE"),
    ],
)
def test_invalid_edge(graph, edge, reason):
    db, s = graph
    with pytest.raises(Error, match=reason):
        plans.save(db, "demo", dict(s, edges=s["edges"] + [edge]))
    assert not db.rows("select * from workflow")


def test_bad_references(graph):
    db, s = graph
    db.project("other")
    with pytest.raises(Error, match="CROSS_PROJECT_REFERENCE"):
        plans.save(db, "other", s)
    with pytest.raises(Error, match="DUPLICATE_NODE"):
        plans.save(db, "demo", dict(s, nodes=s["nodes"] * 2))
    r = plans.save(db, "demo", dict(s, nodes=[], edges=[]))
    with pytest.raises(Error, match="EMPTY_WORKFLOW"):
        plans.plan(db, r["id"])
    for raw in ('{"name":1,"name":2}', "a" * 131073):
        f = db.root / "bad.json"
        f.write_text(raw)
        with pytest.raises(Error):
            plans.read_spec(f)


def test_unsupported_completion_contract(graph):
    db, s = graph
    for contract in ({"type": "segment_target"}, {"type": "unknown"}):
        bad = dict(s, nodes=[dict(s["nodes"][0], completion=contract), *s["nodes"][1:]])
        with pytest.raises(Error, match="INVALID_GATE"):
            plans.save(db, "demo", bad)
    tid = s["nodes"][0]["task_id"]
    job = dict(
        key="j",
        kind=plans.JOB,
        task_id=tid,
        experiment_id="missing",
        completion=dict(type="segment_target"),
    )
    with pytest.raises(Error, match="INVALID_NODE"):
        plans.save(db, "demo", dict(s, nodes=[job], edges=[]))
    assert not db.rows("SELECT * FROM workflow")
    assert not db.rows("SELECT * FROM flow")
