import pytest
from yulong import resources, transport
from yulong.db import DB


@pytest.fixture
def lab(tmp_path, monkeypatch):
    # Real remote worker and shell quoting, bypass only the network.
    monkeypatch.delenv("YULONG_SSH_CONFIG", raising=False)
    monkeypatch.setattr(
        transport,
        "argv",
        lambda ep, q, extra="": ["sh", "-c", transport.command(q, extra)],
    )
    db = DB(tmp_path)
    db.project("demo")
    for i, h in enumerate("ab"):
        resources.register(db, h, host="example.invalid", user="demo", port=2222 + i)
        resources.inspect_resource(db, h)
    return db
