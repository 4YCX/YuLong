"""Cross-entity integrity, transport and shareable evidence."""

import json
import sys
import pytest
from test_execution import setup_run, wait
from test_migration import SCRIPT
from yulong import execution, experiments, reporting, transport, recovery
from yulong.core import Error
from yulong.workspace import bindings


def test_invalid_timeout(monkeypatch):
    for val in ("x", "-1", "601"):
        monkeypatch.setenv("YULONG_CONNECT_TIMEOUT", val)
        with pytest.raises(Error, match="INVALID_TIMEOUT"):
            transport.base()


def test_checkout_unavailable(lab, tmp_path):
    target = bindings.bind(lab, "demo", None, str(tmp_path / "target"))
    with pytest.raises(Error, match="CODE_UNAVAILABLE"):
        bindings.invoke(
            lab, target, "checkout", source=str(tmp_path / "absent"), commit="a" * 40
        )
    assert not (tmp_path / "target").exists()


def test_bad_state_proof(lab, tmp_path):
    program = (
        SCRIPT
        + """
final={"model":"a"*64,"optimizer":"b"*64}
result=dict(final_step=step,final=final,start_step=1,first_step=2,loaded=dict(final,optimizer="c"*64))
(d/"result.json").write_text(json.dumps(result))
"""
    )
    task, b, spec = setup_run(lab, tmp_path / "a", program)
    snapshot = lab.get("snapshot", spec["snapshot"])
    target = bindings.bind(lab, "demo", "b", str(tmp_path / "b"))
    bindings.invoke(
        lab, target, "checkout", source=b["path"], commit=snapshot["git_commit"]
    )
    bindings.snapshot(lab, target["id"], sys.executable)
    contract = dict(
        format="fixture",
        roles=["model", "optimizer"],
        resume_argv=["python", "train.py", "{checkpoint_path}"],
        validation="state-hashes-v1",
    )
    spec.update(target_steps=2, segment_steps=1, checkpoint=contract, progress="jsonl")
    e = experiments.add(lab, task["id"], spec)
    src = execution.start(lab, e["id"], b["id"])
    assert wait(lab, src["id"])["status"] == "succeeded"
    cid = lab.one("SELECT id FROM checkpoint")["id"]
    plan = recovery.plan(lab, e["id"], cid, target["id"], mode="relay")
    recovery.apply(lab, plan["id"], approve=True)
    resumed = recovery.resume(lab, plan["id"], True)
    run = wait(lab, resumed["id"])
    assert run["exit_code"] == 0 and run["execution_state"] == "failed"
    assert run["error_code"] == "CHECKPOINT_CONTRACT_MISMATCH"
    with lab.tx():
        lab.change(
            "task",
            task["id"],
            title="internal.example.invalid",
            objective="private /path",
        )
    hand = reporting.handoff(reporting.summary(lab, "demo"), task["id"])
    assert hand["checkpoints"][0]["byte_integrity"] == "verified"
    assert hand["checkpoints"][0]["resume_validation"] == "failed"
    assert (
        run["error_code"] in hand["blockers"]
        and hand["next_action"] == "inspect_blockers"
    )
    assert {src["id"], run["id"]} == {r["evidence_ref"] for r in hand["runs"]}
    assert all(
        x not in json.dumps(hand)
        for x in ("example.invalid", "/path", "argv", str(tmp_path), "runner")
    )


def test_cross_project_binding(lab, tmp_path):
    t, b, spec = setup_run(lab, tmp_path / "source", "print('hello')")
    other = lab.project("other")
    with lab.tx():
        lab.change("task", t["id"], project_id=other["id"])
    with pytest.raises(Error, match="PROJECT_MISMATCH"):
        experiments.add(lab, t["id"], spec)


def test_contract_without_proof(lab, tmp_path):
    t, b, spec = setup_run(lab, tmp_path / "source", SCRIPT)
    spec.update(
        target_steps=2,
        segment_steps=1,
        progress="jsonl",
        checkpoint=dict(
            format="fixture", roles=["model", "optimizer"], validation="state-hashes-v1"
        ),
    )
    e = experiments.add(lab, t["id"], spec)
    r = execution.start(lab, e["id"], b["id"])
    assert wait(lab, r["id"])["error_code"] == "CHECKPOINT_CONTRACT_MISMATCH"
    assert not lab.rows("SELECT id FROM checkpoint")
