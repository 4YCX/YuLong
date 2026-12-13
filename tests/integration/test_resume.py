import pytest
from yulong.transfers import engine
from yulong.core import Error
from yulong import artifacts
import os
from yulong import transport


def test_resume(lab, tmp_path, monkeypatch):
    src = tmp_path / "file"
    dst = tmp_path / "dest"
    src.write_bytes(os.urandom(512 * 1024))
    a = artifacts.register(lab, "demo", "a", str(src), full=True)

    def peer(db, rid, config, q):
        return ["sh", "-c", transport.command(q, engine.REMOTE)]

    monkeypatch.setattr(engine, "peer", peer)
    t = engine.plan(lab, a["id"], "a", "b", str(dst))
    tid = t["id"]
    with monkeypatch.context() as patch:
        patch.setattr(
            engine,
            "REMOTE",
            engine.REMOTE.replace(
                '            if q.get("limit"):',
                '            if sent==262144:break\n            if q.get("limit"):',
            ),
        )
        with pytest.raises(Error, match="DIRECT_COPY_FAILED"):
            engine.run(lab, tid, "start")
    part = next(tmp_path.glob("*.partial"))
    assert part.stat().st_size == 262144
    part.write_bytes(b"bad")
    with pytest.raises(Error, match="RESUME_PREFIX_MISMATCH"):
        engine.run(lab, tid, "resume")
    part.write_bytes(src.read_bytes()[:262144])
    result = engine.run(lab, tid, "resume")
    assert (
        result["bytes_sent_this_attempt"] == result["verified_prefix_bytes"] == 262144
    )
    assert dst.read_bytes() == src.read_bytes()
    assert result == engine.run(lab, tid, "resume")


def test_capability_refusal(lab, tmp_path, monkeypatch):
    src = tmp_path / "file"
    src.write_bytes(b"x")
    a = artifacts.register(lab, "demo", "a", str(src), full=True)
    t = engine.plan(lab, a["id"], "a", "b", str(tmp_path / "dest"), "relay")
    monkeypatch.setattr(
        engine,
        "REMOTE",
        engine.REMOTE.replace(
            "def capabilities(q):",
            "def capabilities(q):\n    raise RuntimeError('XATTR_UNAVAILABLE')",
        ),
    )
    with pytest.raises(Error, match="XATTR_UNAVAILABLE"):
        engine.run(lab, t["id"], "start")
    assert not (tmp_path / "dest").exists()
