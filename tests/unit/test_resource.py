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
