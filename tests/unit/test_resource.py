import pytest
from yulong import resources, transport
from yulong.db import DB
from yulong.core import Error


def test_resource(tmp_path, monkeypatch):
    db = DB(tmp_path)
    args = dict(host="example.invalid", user="demo", port=2222)
    r = resources.register(db, "example", **args)
    assert resources.register(db, "example", **args) == r
    with pytest.raises(Error, match="ENDPOINT_CONFLICT"):
        resources.register(db, "example", host="other", user="demo")
    with pytest.raises(Error, match="INVALID_ENDPOINT"):
        resources.register(db, "other", host="bad;exit", user="me")
    with pytest.raises(Error, match="INVALID_ENDPOINT"):
        resources.register(db, "other", host="server", user="me", port=65536)

    def fail(*args):
        raise Error("HOST_IDENTITY_MISMATCH")

    monkeypatch.setattr(transport, "request", fail)
    with pytest.raises(Error):
        resources.inspect_resource(db, "example")
    assert db.get("resource", "example")["connectivity"] == "identity_mismatch"
    with pytest.raises(Error, match="HOST_IDENTITY_MISMATCH"):
        resources.active(db, "example")
    resources.mark(db, "example", "released")
    with pytest.raises(Error, match="INACTIVE"):
        resources.active(db, "example")


@pytest.mark.parametrize(
    "msg,code",
    [
        (b"Host key verification failed", "HOST_KEY_UNKNOWN"),
        (b"Permission denied", "AUTH_REQUIRED"),
        (b"Could not resolve hostname", "DNS_FAILED"),
        (b"REMOTE HOST IDENTIFICATION HAS CHANGED", "HOST_IDENTITY_MISMATCH"),
        (b"Operation timed out", "SSH_TIMEOUT"),
        (b"Connection refused", "SSH_UNREACHABLE"),
    ],
)
def test_classify(msg, code):
    assert transport.classify(msg, 255) == code


def test_private_key_ref_only(tmp_path):
    key = tmp_path / "identity"
    key.write_text("dummy")
    db = DB(tmp_path)
    key.chmod(0o644)
    with pytest.raises(Error, match="UNSAFE_IDENTITY_FILE"):
        resources.register(
            db, "lab", host="example.invalid", user="me", identity_file=key
        )
    key.chmod(0o600)
    r = resources.register(
        db, "lab", host="example.invalid", user="me", identity_file=key
    )
    ep = resources.endpoint(db, r["id"])
    assert ep["credential_ref"] == str(key)
    args = transport.argv(ep, {"op": "profile"})
    assert args[args.index("-i") + 1] == str(key)
    assert "-oForwardAgent=no" in args and "-oStrictHostKeyChecking=yes" in args
    assert "dummy" not in str(db.rows("select * from event"))


def test_config_change_stops_before_connect(tmp_path, monkeypatch):
    cfg = tmp_path / "config"
    cfg.write_text("Host lab\n  HostName example.invalid\n  Port 2222\n  User demo\n")
    monkeypatch.setenv("YULONG_SSH_CONFIG", str(cfg))
    db = DB(tmp_path)
    resources.register(db, "lab", ssh_alias="lab")
    before = cfg.read_text()
    resources.register(db, "lab", ssh_alias="lab")
    assert cfg.read_text() == before
    cfg.write_text(before.replace("2222", "2223"))
    with pytest.raises(Error, match="HOST_IDENTITY_MISMATCH"):
        resources.inspect_resource(db, "lab")
    assert db.get("resource", "lab")["connectivity"] == "identity_mismatch"
