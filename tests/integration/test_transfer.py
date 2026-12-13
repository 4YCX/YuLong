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


def test_competing_planners(data, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from yulong.db import DB
    from threading import Barrier

    db, aid, src, dst = data
    barrier = Barrier(2)

    def planner(_):
        local = DB(db.root)
        barrier.wait(timeout=10)
        try:
            return engine.plan(local, aid, "a", "b", str(dst), "relay")["status"]
        except Error as e:
            return e.code
        finally:
            local.conn.close()

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(planner, range(2))) == ["TARGET_BUSY", "planned"]
    assert len(db.rows("SELECT * FROM transfer")) == 1


def test_both_exit_codes_required(data, monkeypatch):
    from yulong import transport

    db, aid, src, dst = data
    tid = transfer(data)
    real = transport.argv

    def argv(ep, q, extra):
        if q["op"] == "send":
            return ["sh", "-c", 'cat -- "$1"; exit 17', "worker", str(src)]
        return real(ep, q, extra)

    monkeypatch.setattr(transport, "argv", argv)
    with pytest.raises(Error, match="RELAY_COPY_FAILED") as error:
        engine.run(db, tid, "start")
    assert (
        error.value.info["source_exit"] == 17 and error.value.info["target_exit"] == 0
    )
    assert not dst.exists()


def test_busy_and_unowned_partial(data, monkeypatch):
    import fcntl
    import os

    db, aid, src, dst = data
    tid = transfer(data)
    real = engine.copy

    def interrupt(*args):
        real(*args)
        raise KeyboardInterrupt

    monkeypatch.setattr(engine, "copy", interrupt)
    with pytest.raises(Error, match="TRANSFER_INTERRUPTED"):
        engine.run(db, tid, "start")
    part = next(dst.parent.glob("*.partial"))
    with part.open("rb") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        with pytest.raises(Error, match="REMOTE_BUSY"):
            engine.run(db, tid, "retry")
    os.setxattr(part, "user.yulong.attempt", b"foreign")
    with pytest.raises(Error, match="PARTIAL_UNOWNED"):
        engine.run(db, tid, "retry")
    assert part.exists() and not dst.exists()


def test_offline_unknown_then_verified(data):
    from yulong import resources

    db, aid, src, dst = data
    tid = transfer(data)
    other = src.parent / "unique"
    other.write_bytes(b"unreplicated")
    single = artifacts.register(db, "demo", "a", str(other), full=True)
    engine.run(db, tid, "start")
    resources.mark(db, "a", "released")
    assert artifacts.show(db, single["id"])["recoverability"] == "unknown"
    assert artifacts.show(db, aid)["recoverability"] == "verified"
    with pytest.raises(Error, match="RESOURCE_INACTIVE"):
        resources.inspect_resource(db, "a")
    assert src.exists()
