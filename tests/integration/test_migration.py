import sys
import pytest
from yulong import execution, experiments, recovery, resources
from yulong.artifacts import checkpoints
from yulong.workspace import bindings
from yulong.core import Error
from test_execution import setup_run, wait

SCRIPT = """import os,json,sys,hashlib,pathlib
d=pathlib.Path(os.environ["YULONG_RUN_DIR"])
if len(sys.argv)==1:
    data=b"test"
    (d/"state.bin").write_bytes(data)
    m=dict(roles=["model","optimizer"],path="state.bin",size=len(data),sha256=hashlib.sha256(data).hexdigest(),entry=True)
    (d/"manifest.json").write_text(json.dumps(dict(schema_version=1,sealed=True,run_id=os.environ["YULONG_RUN_ID"],experiment_id=os.environ["YULONG_EXPERIMENT_ID"],step=1,format="fixture",members=[m])))
    step=1
else:
    assert pathlib.Path(sys.argv[-1]).read_bytes()==b"test"
    step=2
(d/"progress.jsonl").write_text(json.dumps(dict(step=step)))
"""


def source(db, tmp_path):
    t, b, spec = setup_run(db, tmp_path / "a", SCRIPT)
    s = db.get("snapshot", spec["snapshot"])
    target = bindings.bind(db, "demo", "b", str(tmp_path / "b"))
    bindings.invoke(db, target, "checkout", source=b["path"], commit=s["git_commit"])
    bindings.snapshot(db, target["id"], sys.executable)
    spec.update(
        target_steps=2,
        segment_steps=1,
        progress="jsonl",
        checkpoint=dict(
            format="fixture",
            roles=["model", "optimizer"],
            resume_argv=["python", "train.py", "--resume", "{checkpoint_path}"],
        ),
    )
    e = experiments.add(db, t["id"], spec)
    r = execution.start(db, e["id"], b["id"])
    assert wait(db, r["id"])["status"] == "succeeded"
    cid = db.one("select id from checkpoint")["id"]
    assert checkpoints.show(db, cid)["single_copy_risk"]
    return e["id"], cid, target["id"]


def test_plan_crash(lab, tmp_path, monkeypatch):
    args = source(lab, tmp_path)
    p = recovery.plan(lab, *args, mode="relay")
    assert p["status"] == "checked" and not (tmp_path / "b" / ".yulong").exists()
    pid = p["id"]
    with pytest.raises(Error, match="APPROVAL_REQUIRED"):
        recovery.apply(lab, pid)
    with monkeypatch.context() as patch:
        real = recovery.move

        def crash(*a):
            real(*a)
            raise SystemExit

        patch.setattr(recovery, "move", crash)
        with pytest.raises(SystemExit):
            recovery.apply(lab, pid, True)
    recovery.apply(lab, pid, reconcile=True)
    assert recovery.apply(lab, pid, True)["status"] == "ready"
    assert len(lab.rows("select * from transfer")) == 1
    monkeypatch.setenv("YULONG_ALLOWED_RESOURCES", "b")
    with pytest.raises(Error, match="RESOURCE_DENIED"):
        resources.active(lab, "a")
    with pytest.raises(Error, match="APPROVAL_REQUIRED"):
        recovery.resume(lab, pid, False)
    run = recovery.resume(lab, pid, True)
    assert wait(lab, run["id"])["step"] == 2
    assert recovery.resume(lab, pid, True)["id"] == run["id"]
    assert len(lab.rows("select * from run")) == 2


def test_unavailable_input(lab, tmp_path):
    args = source(lab, tmp_path)
    resources.mark(lab, "a", "released")
    p = recovery.plan(lab, *args, mode="relay")
    assert p["status"] == "blocked" and p["last_error"] == "INPUT_UNAVAILABLE"
    with pytest.raises(Error, match="MIGRATION_BLOCKED"):
        recovery.apply(lab, p["id"], True)


def test_target_drift(lab, tmp_path):
    args = source(lab, tmp_path)
    p = recovery.plan(lab, *args, mode="relay")
    (tmp_path / "b" / "train.py").write_text("pass")
    with pytest.raises(Error, match="MIGRATION_BLOCKED"):
        recovery.apply(lab, p["id"], True)
    assert not lab.rows("select * from transfer")
