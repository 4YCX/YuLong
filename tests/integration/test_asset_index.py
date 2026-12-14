import pytest
from yulong.core import Error
from yulong.product import command
from test_workspace_v2 import repository


def test_locations_and_revoke(lab, tmp_path):
    pid = lab.get("project", "demo")["id"]
    folder = tmp_path / "workspace"
    repository(folder)
    st = command(lab, "storage", path=str(folder), name="Documents")

    def do(op, **kw):
        return command(lab, op, project_id=pid, **kw)

    q = dict(storage_id=st["id"], rel="train.py", asset_type="Code")
    old = do("index_asset", **q, ref="HEAD")
    assert len(old["locations"][0]["ref"]) == 40
    new = do("index_asset", **q, id=old["id"], base=1)
    assert len(new["locations"]) == 2
    (folder / "train.py").write_text("different")
    assert "print" in do("preview_asset", id=old["id"])["content"]
    with pytest.raises(Error, match="CONTENT_MISMATCH"):
        do("preview_asset", id=old["id"], index=1)
    changed = do("verify_asset", id=old["id"], base=2)
    assert changed["locations"][1]["state"] == "Changed"
    (folder / "link").symlink_to(tmp_path)
    for rel in ("../escape", "link/yulong.sqlite3", "/tmp"):
        with pytest.raises(Error):
            do("index_asset", storage_id=st["id"], rel=rel)
    command(lab, "unregister_storage", id=st["id"], base=1, confirm=True)
    with pytest.raises(Error, match="STORAGE_UNAVAILABLE"):
        do("preview_asset", id=old["id"])
    assert do("verify_asset", id=old["id"], base=3)["state"] == "Unknown"


def test_remote_index_and_wrong_project(lab, tmp_path):
    pid = lab.get("project", "demo")["id"]
    rid = lab.get("resource", "a")["id"]
    st = command(
        lab,
        "storage",
        storage_kind="remote",
        resource_id=rid,
        path=str(tmp_path),
        name="Host",
    )
    (tmp_path / "report.md").write_text("result")
    a = command(
        lab, "index_asset", project_id=pid, storage_id=st["id"], rel="report.md"
    )
    assert (
        a["sha256"]
        and command(lab, "view", project_id=pid)["assets"][0]["state"] == "Available"
    )
    other = command(lab, "project", name="Different")["id"]
    run = command(lab, "register_run", project_id=pid, name="Independent")
    with pytest.raises(Error):
        command(
            lab,
            "ingest_metrics",
            project_id=other,
            run_id=run["id"],
            name="x",
            step=1,
            value=1,
        )
    with pytest.raises(Error):
        command(
            lab,
            "verify_asset",
            project_id=other,
            id=a["id"],
            location_id=a["locations"][0]["id"],
        )


def test_refuse_unknown_tunnel_owner(lab, monkeypatch):
    from yulong.product.infra import _stop_owned
    import os
    import signal

    monkeypatch.setattr(
        signal, "pidfd_send_signal", lambda *args: pytest.fail("unexpected signal")
    )
    with pytest.raises(Error, match="OWNERSHIP_UNKNOWN"):
        _stop_owned({"pid": os.getpid(), "owner": "reused"})
