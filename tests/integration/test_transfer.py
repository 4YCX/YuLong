import pytest
from yulong import artifacts
from yulong.core import Error
from yulong.transfers import engine


@pytest.fixture
def data(lab, tmp_path):
    src = tmp_path / "source"
    src.write_bytes(b"data" * 4096)
    a = artifacts.register(lab, "demo", "a", str(src), full=True)
    return lab, a["id"], src, tmp_path / "target"


def transfer(data):
    db, aid, src, dst = data
    return engine.plan(db, aid, "a", "b", str(dst), "relay")["id"]


def test_relay(data):
    db, aid, src, dst = data
    tid = transfer(data)
    with pytest.raises(Error, match="TARGET_BUSY"):
        transfer(data)
    t = engine.run(db, tid, "start")
    assert t["status"] == "completed" and dst.read_bytes() == src.read_bytes()
    assert len(artifacts.show(db, aid)["locations"]) == 2
    assert engine.run(db, transfer(data), "start")["mode"] == "reuse"
    assert not db.rows("PRAGMA foreign_key_check")
    with pytest.raises(Error, match="RESUME_UNSUPPORTED"):
        engine.run(db, tid, "resume")


def test_conflict(data):
    db, aid, src, dst = data
    tid = transfer(data)
    dst.write_bytes(b"other")
    with pytest.raises(Error, match="TARGET_CONFLICT"):
        engine.run(db, tid, "start")
    assert dst.read_bytes() == b"other"
    dst.unlink()
    src.write_bytes(b"changed")
    with pytest.raises(Error, match="SOURCE_CHANGED"):
        engine.run(db, tid, "retry")
    assert not dst.exists()


def test_crash(data, monkeypatch):
    db, aid, src, dst = data
    tid = transfer(data)
    with monkeypatch.context() as patch:

        def crash(*args):
            raise SystemExit

        patch.setattr(engine, "commit", crash)
        with pytest.raises(SystemExit):
            engine.run(db, tid, "start")
    assert dst.exists() and db.get("transfer", tid)["status"] == "verifying"
    from yulong.db import DB

    db = DB(db.root)
    assert engine.run(db, tid, "reconcile")["status"] == "completed"
    assert engine.run(db, tid, "reconcile")["status"] == "completed"
    assert len(artifacts.show(db, aid)["locations"]) == 2


def test_copy_corruption(data, monkeypatch):
    db, aid, src, dst = data
    tid = transfer(data)
    real = engine.copy

    def corrupt(*args):
        real(*args)
        next(dst.parent.glob("*.partial")).write_bytes(b"bad")

    with monkeypatch.context() as patch:
        patch.setattr(engine, "copy", corrupt)
        with pytest.raises(Error, match="CHECKSUM_MISMATCH"):
            engine.run(db, tid, "start")
    assert not dst.exists()
    assert engine.run(db, tid, "retry")["status"] == "completed"


def test_space_and_policy(data, monkeypatch):
    db, aid, src, dst = data
    monkeypatch.setattr(
        engine, "probe", lambda *args: {"ok": False, "reason": "AUTH_REQUIRED"}
    )
    with pytest.raises(Error, match="NO_DIRECT_ROUTE"):
        engine.plan(db, aid, "a", "b", str(dst))
    monkeypatch.setattr(engine, "target", lambda *args: {"target": None, "free": 1})
    with pytest.raises(Error, match="INSUFFICIENT_SPACE"):
        transfer(data)


def test_late_conflict(data, monkeypatch):
    db, aid, src, dst = data
    tid = transfer(data)
    publish = engine.target

    def race(db, t, op="target", **params):
        if op == "publish":
            dst.write_bytes(b"concurrent writer")
        return publish(db, t, op, **params)

    monkeypatch.setattr(engine, "target", race)
    with pytest.raises(Error, match="TARGET_CONFLICT"):
        engine.run(db, tid, "start")
    assert dst.read_bytes() == b"concurrent writer"
    assert db.get("transfer", tid)["status"] != "completed"


def test_metadata_only(data):
    db, aid, src, dst = data
    a = artifacts.register(
        db, "demo", "a", str(src), metadata_only=True, new_version=True
    )
    with pytest.raises(Error, match="SOURCE_UNVERIFIED"):
        engine.plan(db, a["id"], "a", "b", str(dst), "relay")


def test_cancel(data):
    db, aid, src, dst = data
    tid = transfer(data)
    assert engine.run(db, tid, "cancel")["status"] == "cancelled"
    with pytest.raises(Error, match="TRANSFER_CANCELLED"):
        engine.run(db, tid, "start")
    assert not dst.exists()
