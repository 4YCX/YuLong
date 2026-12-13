import time
import sys
import pytest
from test_workspace_v2 import repository
from yulong import experiments, execution
from yulong.workspace import bindings
from yulong.core import Error, now


def setup_run(db, path, script):
    repository(path, script)
    b = bindings.bind(db, "demo", "a", str(path))
    s = bindings.snapshot(db, b["id"], sys.executable)
    with db.tx():
        t = db.add(
            "task",
            project_id=b["project_id"],
            title="test",
            status="running",
            created_at=now(),
        )
    spec = dict(
        schema_version=1,
        name="demo",
        snapshot=s["id"],
        argv=["python", "train.py"],
        target_steps=5,
    )
    return t, b, spec


def wait(db, rid):
    for _ in range(40):
        r = execution.refresh(db, rid)
        if r["execution_state"] in execution.TERMINAL:
            return r
        time.sleep(0.1)
    pytest.fail("runner timed out")


def test_intent(lab, tmp_path, monkeypatch):
    t, b, spec = setup_run(
        lab, tmp_path / "src", "import time; print('live'); time.sleep(.7)"
    )
    exp = experiments.add(lab, t["id"], spec)
    assert experiments.add(lab, t["id"], spec) == exp
    real = execution.remote

    def drop_ack(*args, **kw):
        real(*args, **kw)
        raise Error("SSH_TIMEOUT")

    with monkeypatch.context() as m:
        m.setattr(execution, "remote", drop_ack)
        with pytest.raises(Error, match="RUN_STATE_UNKNOWN"):
            execution.start(lab, exp["id"], b["id"], "once")
    r = execution.start(lab, exp["id"], b["id"], "once")
    assert wait(lab, r["id"])["exit_code"] == 0
    assert len(lab.rows("select * from run")) == 1
    assert len(list((tmp_path / "src" / ".yulong" / "runs").iterdir())) == 1


def test_cancel(lab, tmp_path):
    t, b, spec = setup_run(lab, tmp_path / "src", "import time; time.sleep(20)")
    exp = experiments.add(lab, t["id"], spec)
    r = execution.start(lab, exp["id"], b["id"])
    execution.refresh(lab, r["id"], "cancel")
    assert wait(lab, r["id"])["execution_state"] == "cancelled"


def test_failure(lab, tmp_path):
    t, b, spec = setup_run(lab, tmp_path / "src", "raise SystemExit(19)")
    for bad in [
        ["bash", "-c"],
        ["python", "../train.py"],
        ["python", "train.py", "--password"],
    ]:
        with pytest.raises(Error):
            experiments.add(lab, t["id"], dict(spec, argv=bad))
    r = execution.start(lab, experiments.add(lab, t["id"], spec)["id"], b["id"])
    result = wait(lab, r["id"])
    assert result["exit_code"] == 19 and result["status"] == "failed"
