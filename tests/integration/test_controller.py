import json
from threading import Barrier
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from test_workspace_v2 import repository
from test_execution import wait
from yulong import execution, experiments
from yulong.db import DB
from yulong.core import Error, now
from yulong.orchestration import controller as c, queue as q, plans
from yulong.workspace import bindings

PROGRAM = """import os,pathlib,time,json
d=pathlib.Path(os.environ['YULONG_RUN_DIR'])
time.sleep(.4)
(d/'progress.jsonl').write_text(json.dumps({'step':4}))
"""


def flow(db, path, project="demo", script=PROGRAM):
    pid = db.project(project)["id"]
    repository(path, script)
    b = bindings.bind(db, pid, "a", str(path))
    s = bindings.snapshot(db, b["id"], sys.executable)
    with db.tx():
        task = db.add(
            "task", project_id=pid, title="test", status="pending", created_at=now()
        )["id"]
    e = experiments.add(
        db,
        task,
        dict(
            name="trial",
            snapshot=s["id"],
            schema_version=1,
            argv=["python", "train.py"],
            target_steps=4,
            progress="jsonl",
        ),
    )
    nodes = [
        dict(
            kind=plans.JOB,
            key="a",
            task_id=task,
            experiment_id=e["id"],
            binding_id=b["id"],
            snapshot_id=s["id"],
            completion=dict(type="experiment_target"),
        ),
        dict(
            kind=plans.GATE,
            key="b",
            task_id=task,
            completion=dict(type="manual_approval"),
        ),
    ]
    rev = plans.save(
        db,
        pid,
        dict(
            name="test",
            schema_version=1,
            max_parallel=1,
            nodes=nodes,
            edges=[["a", "b"]],
        ),
    )
    f = plans.plan(db, rev["id"])
    with pytest.raises(Error, match="APPROVAL_REQUIRED"):
        c.tick(db, f["id"])
    plans.approve(db, f["id"], f["digest"])
    q.transition(db, f["id"], "start")
    return f["id"]


def finish(db, fid):
    for _ in range(20):
        v = c.tick(db, fid, reconcile=True)
        if not v["busy"]:
            return v["nodes"]
        time.sleep(0.1)
    pytest.fail("still active")


def test_competing_and_crash(lab, tmp_path, monkeypatch):
    fid = flow(lab, tmp_path / "src")
    other = flow(lab, tmp_path / "src2", "other")

    def compete(id):
        d = DB(tmp_path)
        try:
            return len(q.admit(d, id, 1))
        finally:
            d.conn.close()

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(compete, [fid, other])
    assert first + second == 1
    if second:
        fid, other = other, fid
    assert q.snapshot(lab, other)["nodes"][0]["blocker"] == "RESOURCE_CAPACITY"
    assert not c.tick(lab, fid, reconcile=True)["nodes"][0]["run_id"]
    real = c.settle

    def crash(db, att, error=None):
        if db.rows("SELECT * FROM run"):
            raise SystemExit(73)
        real(db, att, error)

    with monkeypatch.context() as m:
        m.setattr(c, "settle", crash)
        with pytest.raises(SystemExit):
            c.tick(lab, fid)
    assert not lab.one("SELECT run_id FROM attempt")["run_id"]
    with c.claim(lab, fid), pytest.raises(Error, match="CONTROLLER_BUSY"):
        c.tick(lab, fid)
    assert finish(lab, fid)[0]["state"] == "succeeded"
    assert len(lab.rows("SELECT * FROM run")) == 1
    assert q.snapshot(lab, other)["nodes"][0]["state"] == "ready"


def test_ack_unknown_pause(lab, tmp_path, monkeypatch):
    fid = flow(lab, tmp_path / "src")
    before = execution.remote

    def drop(*a, **kw):
        before(*a, **kw)
        raise Error("SSH_TIMEOUT")

    with monkeypatch.context() as m:
        m.setattr(execution, "remote", drop)
        a, b = c.tick(lab, fid)["nodes"]
        assert a["state"] == "uncertain" and b["state"] == "waiting_dependency"
        assert q.budget(lab, a["resource_id"])["reserved"] == 1
        with pytest.raises(Error):
            q.decide(lab, b["id"], "gate", True, "too early")
        with pytest.raises(Error):
            q.decide(lab, a["id"], "node-retry", True)
    q.transition(lab, fid, "pause")
    assert finish(lab, fid)[1]["state"] == "ready"
    q.transition(lab, fid, "continue")
    with pytest.raises(Error):
        q.decide(lab, b["id"], "gate", False)
    q.decide(lab, b["id"], "gate", True, "reviewed")
    assert q.snapshot(lab, fid)["state"] == "succeeded"
    assert lab.get("task", a["task_id"])["status"] == "pending"


def test_real_failure_retry(lab, tmp_path):
    fid = flow(lab, tmp_path / "src", script="raise SystemExit(19)")
    c.tick(lab, fid)
    a, b = finish(lab, fid)
    assert (
        a["state"] == "failed"
        and a["exit_code"] == 19
        and b["blocker"] == "DEPENDENCY_UNMET"
    )
    q.decide(lab, a["id"], "node-retry", True)
    c.tick(lab, fid)
    assert finish(lab, fid)[0]["attempt_no"] == 2
    assert len(lab.rows("SELECT * FROM run")) == 2


def test_declared_and_direct(lab, tmp_path):
    fid = flow(lab, tmp_path / "src")
    n = q.items(lab, fid)[0]
    with lab.tx():
        r = lab.add(
            "run",
            resource_id=n["resource_id"],
            task_id=n["task_id"],
            status="running",
            declared_slots=1,
        )
    assert c.tick(lab, fid)["nodes"][0]["blocker"] == "RESOURCE_CAPACITY"
    with pytest.raises(Error, match="MANUAL_RUN"):
        execution.refresh(lab, r["id"], "cancel")
    with lab.tx():
        lab.change("run", r["id"], status="succeeded")
    execution.start(lab, n["experiment_id"], n["binding_id"])
    assert q.snapshot(lab, fid)["nodes"][0]["state"] == "waiting_capacity"
    c.cancel(lab, n["id"], True)
    assert not lab.rows("SELECT * FROM attempt")


def test_target_drift_rejected(lab, tmp_path):
    fid = flow(lab, tmp_path / "src")
    (tmp_path / "src" / "train.py").write_text("print(2)")
    n = c.tick(lab, fid)["nodes"][0]
    assert n["state"] == "blocked" and n["blocker"] == "CODE_NOT_REPRODUCIBLE"
    assert not lab.rows("SELECT * FROM run")
    assert q.budget(lab, n["resource_id"])["used"] == 0


def test_reconcile_after_lost_terminal(lab, tmp_path, monkeypatch):
    fid = flow(lab, tmp_path / "src")
    n = c.tick(lab, fid)["nodes"][0]
    run = lab.get("run", n["run_id"])
    original = execution.record

    def fail(db, row, data):
        if data.get("phase") in execution.TERMINAL:
            raise SystemExit(73)
        return original(db, row, data)

    with monkeypatch.context() as patch:
        patch.setattr(execution, "record", fail)
        with pytest.raises(SystemExit):
            finish(lab, fid)
    assert q.budget(lab, n["resource_id"])["reserved"] == 1
    assert finish(lab, fid)[0]["state"] == "succeeded"
    assert (
        original(lab, run, dict(phase="running", step=2))["execution_state"]
        == "succeeded"
    )
    assert q.budget(lab, n["resource_id"])["reserved"] == 0
    assert len(lab.rows("SELECT id FROM attempt")) == 1


def test_stale_capacity_and_identity(lab, tmp_path):
    fid = flow(lab, tmp_path / "src")
    q.capacity(lab, "a", 2)
    assert c.tick(lab, fid)["nodes"][0]["blocker"] == "PLAN_STALE"
    assert not lab.rows("SELECT id FROM run")
    with lab.tx():
        lab.change(
            "resource", lab.get("resource", "a")["id"], connectivity="identity_mismatch"
        )
    with pytest.raises(Error, match="HOST_IDENTITY_MISMATCH"):
        plans.preview(lab, lab.get("flow", fid)["revision_id"])


def test_no_progress_not_a_success(lab, tmp_path):
    fid = flow(lab, tmp_path / "src", script="print('finished')")
    c.tick(lab, fid)
    a, b = finish(lab, fid)
    assert a["step"] is None and a["state"] == "failed" and a["exit_code"] == 0
    assert b["state"] == "waiting_dependency"


def test_direct_cli_capacity_and_idempotency(lab, tmp_path):
    fid = flow(lab, tmp_path / "src")
    n = q.items(lab, fid)[0]
    first = execution.start(lab, n["experiment_id"], n["binding_id"], "direct-1")
    assert q.budget(lab, n["resource_id"])["used"] == 1
    with pytest.raises(Error, match="RESOURCE_CAPACITY"):
        execution.start(lab, n["experiment_id"], n["binding_id"], "direct-2")
    assert (
        execution.start(lab, n["experiment_id"], n["binding_id"], "direct-1")["id"]
        == first["id"]
    )
    assert q.snapshot(lab, fid)["nodes"][0]["state"] == "waiting_capacity"
    assert wait(lab, first["id"])["execution_state"] == "succeeded"
    q.capacity(lab, n["resource_id"], 2)
    r1 = execution.start(lab, n["experiment_id"], n["binding_id"], "direct-3")
    r2 = execution.start(lab, n["experiment_id"], n["binding_id"], "direct-4")
    with pytest.raises(Error, match="RESOURCE_CAPACITY"):
        q.capacity(lab, n["resource_id"], 1)
    for rid in (r1["id"], r2["id"]):
        assert wait(lab, rid)["execution_state"] == "succeeded"
    q.capacity(lab, n["resource_id"], 1)
    assert c.tick(lab, fid, reconcile=True)["nodes"][0]["state"] == "ready"
    assert not lab.rows("SELECT id FROM attempt")
    assert c.tick(lab, fid)["busy"] == 1
    assert finish(lab, fid)[0]["state"] == "succeeded"


def test_frozen_revision_and_identity_fence(lab, tmp_path):
    fid = flow(lab, tmp_path / "src")
    f1 = lab.get("flow", fid)
    rev1 = lab.get("revision", f1["revision_id"])
    spec = json.loads(rev1["spec"])
    rev2 = plans.save(lab, "demo", dict(spec, max_parallel=2))
    f2 = plans.plan(lab, rev2["id"])
    with pytest.raises(Error, match="PLAN_STALE"):
        plans.approve(lab, f2["id"], f1["digest"])
    assert lab.get("flow", fid)["state"] == "active"
    with lab.tx():
        lab.change(
            "resource",
            q.items(lab, fid)[0]["resource_id"],
            connectivity="identity_mismatch",
        )
    att = q.admit(lab, fid, 1)[0]
    with pytest.raises(Error, match="HOST_IDENTITY_MISMATCH"):
        c.guard(
            lab,
            att["id"],
            q.items(lab, fid)[0]["experiment_id"],
            q.items(lab, fid)[0]["resource_id"],
            att["request_id"],
        )
    assert not lab.rows("SELECT id FROM run")


def test_direct_race_and_reservation(lab, tmp_path, monkeypatch):
    """Two connections both finish preflight before competing for the last slot."""
    fid = flow(lab, tmp_path / "src")
    n = q.items(lab, fid)[0]
    barrier = Barrier(2, timeout=10)
    real = bindings.validate

    def sync(*args):
        result = real(*args)
        barrier.wait()
        return result

    def start(key):
        db = DB(tmp_path)
        try:
            return execution.start(db, n["experiment_id"], n["binding_id"], key)["id"]
        except Error as e:
            return e.code
        finally:
            db.conn.close()

    with monkeypatch.context() as patch, ThreadPoolExecutor(2) as pool:
        patch.setattr(bindings, "validate", sync)
        results = list(pool.map(start, ["direct-a", "direct-b"]))
    runs = lab.rows("SELECT id FROM run")
    used = q.budget(lab, n["resource_id"])["used"]
    assert q.snapshot(lab, fid)["nodes"][0]["state"] == "waiting_capacity"
    for r in runs:
        assert wait(lab, r["id"])["execution_state"] == "succeeded"
    assert (len(runs), used, results.count("RESOURCE_CAPACITY")) == (1, 1, 1)
    assert q.admit(lab, fid, 1)
    assert start("direct-c") == "RESOURCE_CAPACITY"
    assert len(lab.rows("SELECT id FROM run")) == 1
    assert q.budget(lab, n["resource_id"])["reserved"] == 1
    c.tick(lab, fid)
    assert finish(lab, fid)[0]["state"] == "succeeded"
