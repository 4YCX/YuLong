import json
import pytest
from yulong.core import Error
from yulong.orchestration import plans, queue, controller, migrate
from yulong.reporting import projection as view
from yulong import recovery
from test_migration import source
from test_controller import flow, finish


def test_local_projection(lab, tmp_path, monkeypatch):
    fid = flow(lab, tmp_path / "first")
    oid = flow(lab, tmp_path / "other", "other")
    controller.tick(lab, fid)
    finish(lab, fid)
    monkeypatch.setenv("YULONG_ALLOWED_RESOURCES", "none")
    before = lab.conn.total_changes
    data = view.read(lab, view.project, "demo")
    assert len(data["resources"]) == 1
    assert data["runs"][0]["target_steps"] == 4
    assert data["flow"]["nodes"][1]["state"] == "ready"
    assert data["flow"]["completed"] == 1
    with pytest.raises(Error, match="CROSS_PROJECT_REFERENCE"):
        view.read(lab, view.project, "demo", oid)
    events = view.read(lab, view.activity, "demo", 2)["events"]
    assert len(events) == 2
    more = view.read(lab, view.activity, "demo", 500, events[-1]["seq"])["events"]
    assert more and more[0]["seq"] < events[-1]["seq"] and oid not in json.dumps(more)
    brief = view.read(lab, view.handoff, fid)
    assert not any(
        secret in json.dumps(brief) for secret in ("argv", str(tmp_path), "train.py")
    )
    assert brief["nodes"][1]["parents"] == [brief["nodes"][0]["id"]]
    assert lab.conn.total_changes == before


def test_workflow_migration_approval(lab, tmp_path):
    eid, _, target = source(lab, tmp_path)
    e = lab.get("experiment", eid)
    s = lab.get("snapshot", e["snapshot_id"])
    job = dict(
        key="job",
        kind=plans.JOB,
        task_id=e["task_id"],
        experiment_id=eid,
        binding_id=s["binding_id"],
        snapshot_id=s["id"],
        completion=dict(type="experiment_target"),
    )
    rev = plans.save(
        lab,
        "demo",
        dict(schema_version=1, name="trial", max_parallel=1, nodes=[job], edges=[]),
    )
    f = plans.plan(lab, rev["id"])
    fid = f["id"]
    plans.approve(lab, fid, f["digest"])
    queue.transition(lab, fid, "start")
    controller.tick(lab, fid)
    n = finish(lab, fid)[0]
    assert n["state"] == "needs_recovery"
    iid = n["id"]
    prior = migrate.propose(lab, iid, target, "relay")
    queue.capacity(lab, "b", 2)
    with pytest.raises(Error, match="PLAN_STALE"):
        migrate.decide(lab, iid, prior["id"], prior["plan_digest"], "copy", True)
    p = migrate.propose(lab, iid, target, "relay")
    assert prior["plan_digest"] != p["plan_digest"]
    with pytest.raises(Error, match="WORKFLOW_APPROVAL_REQUIRED"):
        recovery.apply(lab, prior["id"], True)
    with pytest.raises(Error, match="PLAN_STALE"):
        migrate.decide(lab, iid, prior["id"], prior["plan_digest"], "copy", True)
    pid, sha = p["id"], p["plan_digest"]
    with pytest.raises(Error, match="PLAN_STALE"):
        migrate.decide(lab, iid, pid, "wrong", "copy", True)
    with pytest.raises(Error, match="WORKFLOW_APPROVAL_REQUIRED"):
        recovery.apply(lab, pid, True)
    with pytest.raises(Error, match="MIGRATION_BLOCKED"):
        migrate.decide(lab, iid, pid, sha, "resume-run", True)
    before = lab.rows("SELECT id FROM run ORDER BY rowid")
    assert len(before) == 2  # fixture run and workflow segment
    assert migrate.decide(lab, iid, pid, sha, "copy", True)["status"] == "ready"
    assert controller.tick(lab, fid)["nodes"][0]["state"] == "needs_recovery"
    assert lab.rows("SELECT id FROM run ORDER BY rowid") == before
    assert not lab.rows("SELECT id FROM run WHERE migration_id=?", pid)
    assert not lab.rows("SELECT id FROM attempt WHERE migration_id=?", pid)
    with pytest.raises(Error, match="WORKFLOW_APPROVAL_REQUIRED"):
        recovery.resume(lab, pid, True)
    with pytest.raises(Error, match="APPROVAL_REQUIRED"):
        migrate.decide(lab, iid, pid, sha, "resume-run", False)
    migrate.decide(lab, iid, pid, sha, "resume-run", True)
    assert controller.tick(lab, fid, reconcile=True)["busy"] == 1
    assert lab.rows("SELECT id FROM run ORDER BY rowid") == before
    controller.tick(lab, fid)
    assert finish(lab, fid)[0]["blocker"] == "RECOVERY_UNVERIFIED"
