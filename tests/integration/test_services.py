import json
import subprocess
import pytest
from yulong.core import Error
from yulong.db import DB
from yulong.product import command, execute_request


def test_handoff_preflight_and_delivery(tmp_path):
    db = DB(tmp_path)
    pid = command(db, "project", name="Methods")["id"]
    other = command(db, "project", name="Other")["id"]
    sid = command(db, "session", project_id=pid, name="Independent")["id"]
    note = command(
        db,
        "note",
        category="Finding",
        project_id=pid,
        name="Evidence",
        body="Repeat the comparison",
    )
    hidden = command(
        db,
        "note",
        category="Finding",
        project_id=pid,
        name="Private",
        body="/home/example/private",
    )
    args = dict(
        project_id=pid,
        name="Review",
        source_session_id=sid,
        objective="Review methods",
        refs=[note["id"], hidden["id"]],
    )
    preview = command(db, "preview_handoff", **args)
    assert preview["package"]["excluded"][0][0] == hidden["id"]
    assert not command(db, "view")["packages"]
    with pytest.raises(Error):
        command(db, "preview_handoff", **dict(args, project_id=other, refs=[]))
    service = command(db, "register_service", name="Manual", adapter_id="l0-external")
    with pytest.raises(Error, match="PLAN_STALE"):
        command(
            db,
            "deliver_handoff",
            confirm=True,
            digest=preview["digest"],
            target_service_id=service["id"],
            **args,
        )
    req = dict(
        op="deliver_handoff",
        request_id="once",
        confirm=True,
        digest=preview["digest"],
        **args,
    )
    result = execute_request(db, req)
    assert result == execute_request(db, req)
    assert result["package"]["state"] == "Prepared"
    assert result["session"]["id"] != sid
    ack = command(
        db,
        "confirm_delivery",
        project_id=pid,
        id=result["package"]["id"],
        base=1,
        confirm=True,
    )
    assert ack["state"] == "Delivered"
    view = json.loads(
        subprocess.check_output(
            ["yulong", "--state-dir", str(tmp_path), "desk", "--json"],
            input=json.dumps(dict(op="view", project_id=pid)).encode(),
        )
    )
    assert view["packages"][0]["package"] == preview["package"]
    assert len(view["sessions"]) == 2
    command(db, "unregister_service", id=service["id"], base=1, confirm=True)
    with pytest.raises(Error, match="SERVICE_UNAVAILABLE"):
        command(db, "preview_handoff", target_service_id=service["id"], **args)


def test_launch_requires_explicit_approval_and_stable_binary(tmp_path):
    db = DB(tmp_path)
    pid = command(db, "project", name="Launcher")["id"]
    path = tmp_path / "editor"
    signal = tmp_path / "opened"
    path.write_text(f'#!/bin/sh\ntouch "{signal}"\n')
    path.chmod(0o700)
    svc = command(
        db,
        "register_service",
        name="Editor",
        adapter_id="l0-external",
        executable_path=str(path),
    )
    assert not signal.exists()
    task = command(db, "task", project_id=pid, name="review")
    q = dict(
        project_id=pid,
        name="try",
        task_id=task["id"],
        service_id=svc["id"],
        launch=True,
    )
    with pytest.raises(Error, match="APPROVAL_REQUIRED"):
        command(db, "launch_session", **q)
    assert not signal.exists()
    launched = command(db, "launch_session", confirm=True, **q)
    assert launched["execution"]["state"] == "Opened"
    import time

    for _ in range(100):
        if signal.exists():
            break
        time.sleep(0.01)
    assert signal.exists()
    path.unlink()
    failed = command(db, "launch_session", confirm=True, **q)
    assert (
        failed["execution"]["state"] == "Failed"
        and failed["execution"]["task_id"] == task["id"]
    )
    assert command(db, "view")["tasks"][0]["id"] == task["id"]
