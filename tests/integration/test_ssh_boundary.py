import subprocess
import importlib.util
from pathlib import Path
import pytest
from yulong import transport
from yulong.core import Error, uid


def test_no_authorization_overwrite(tmp_path, monkeypatch):
    path = Path(__file__).parents[1] / "e2e" / "peer.py"
    spec = importlib.util.spec_from_file_location("peer", path)
    peer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(peer)
    monkeypatch.setenv("HOME", str(tmp_path))
    session = uid()
    directory = tmp_path / ".local" / "share" / "yulong-test" / session
    directory.mkdir(parents=True)
    (directory / "marker").write_text("a" + session)
    keys = tmp_path / ".ssh" / "authorized_keys"
    keys.parent.mkdir(mode=0o700)
    keys.write_text("existing\n")
    for _ in range(2):
        cmd = transport.command(
            dict(op="auth", action="grant", session=session, side="a"), peer.AUTH
        )
        p = subprocess.run(["sh", "-c", cmd], capture_output=True)
        assert p.returncode == 42 and b"EXISTING_AUTHORIZATION" in p.stderr
        assert keys.read_text() == "existing\n"
    assert not (directory / "receiver.py").exists()


def test_ssh_timeout():
    with pytest.raises(Error, match="SSH_TIMEOUT"):
        transport.run(["sleep", "2"], timeout=0.02)
