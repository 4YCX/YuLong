"""Durable launch intents and observation. No network call inside a DB transaction."""

import json
import re
from pathlib import Path
from yulong import resources, artifacts
from yulong.core import now, uid, check, dump, Error, label
from yulong.workspace import bindings

REMOTE = bindings.REMOTE + "\n" + Path(__file__).with_name("remote.py").read_text()
SUPERVISOR = Path(__file__).with_name("supervisor.py").read_text()
TERMINAL = ("succeeded", "failed", "cancelled")


def managed(db, rid):
    r = db.get("run", rid)
    check(r["kind"] == "managed", "MANUAL_RUN")
    return r


def remote(db, r, action, **kw):
    return resources.call(
        db,
        r["resource_id"],
        "managed",
        REMOTE,
        root=r["cwd"],
        id=r["id"],
        nonce=r["runner"],
        action=action,
        **kw,
    )


def unknown(db, r, code):
    with db.tx():
        if db.get("run", r["id"])["execution_state"] not in TERMINAL:
            current = db.get("run", r["id"])
            if current["last_observed_at"] == r["last_observed_at"] and (
                current["observation"],
                current["error_code"],
            ) != ("unknown", code):
                db.change("run", r["id"], observation="unknown", error_code=code)


def start(
    db, eid, bid, request_id=None, recovery=None, *, snapshot_id=None, attempt_id=None
):
    exp = db.get("experiment", eid)
    spec = json.loads(exp["spec"])
    key = label(request_id) if request_id else uid()
    old = db.rows("SELECT * FROM run WHERE request_id=?", key)
    if old:
        check(
            old[0]["experiment_id"] == eid
            and db.get("snapshot", old[0]["snapshot_id"])["binding_id"] == bid
            and old[0]["migration_id"] == (recovery["id"] if recovery else None),
            "REQUEST_CONFLICT",
        )
        return refresh(db, old[0]["id"])
    sid = recovery["snapshot_id"] if recovery else (snapshot_id or exp["snapshot_id"])
    b, s, env, _ = bindings.validate(db, sid)
    check(b["id"] == bid and b["resource_id"], "WORKSPACE_CONFLICT")
    inputs = {}
    for aid in spec.get("required_inputs", []):
        loc = db.rows(
            "SELECT * FROM location WHERE resource_id=? AND artifact_id=? AND status='available' ORDER BY last_checked_at DESC",
            b["resource_id"],
            aid,
        )
        check(loc, "INPUT_UNAVAILABLE")
        inputs[aid] = artifacts.verify(db, loc[0])["remote_path"]
    argv = spec["argv"]
    if recovery:
        parent = managed(db, recovery["parent"])
        check(parent["experiment_id"] == eid, "EXPERIMENT_MISMATCH")
        argv = [
            recovery["path"] if arg == "{checkpoint_path}" else arg
            for arg in spec["checkpoint"]["resume_argv"]
        ]
    command = [env["python_path"], "-B", "-u", *argv[1:]]
    from yulong.orchestration.controller import guard

    with db.tx():
        guard(db, attempt_id, eid, b["resource_id"], key)
        existing = db.rows("SELECT id FROM run WHERE request_id=?", key)
        check(
            not existing,
            "RUN_ALREADY_STARTED",
            run_id=existing[0]["id"] if existing else None,
        )
        r = db.add(
            "run",
            task_id=exp["task_id"],
            resource_id=b["resource_id"],
            status="planned",
            execution_state="starting",
            kind="managed",
            experiment_id=eid,
            snapshot_id=sid,
            runner=uid(),
            request_id=key,
            cwd=b["path"],
            started_at=now(),
            observation="pending",
            resumed_from_run_id=recovery["parent"] if recovery else None,
            migration_id=recovery["id"] if recovery else None,
        )
    try:
        response = remote(
            db,
            r,
            "launch",
            supervisor=SUPERVISOR,
            argv=command,
            experiment=eid,
            inputs=inputs,
        )
    except Error as e:
        unknown(db, r, e.code)
        raise Error("RUN_STATE_UNKNOWN", run_id=r["id"], reason=e.code) from None
    return record(db, r, response)


def valid_hashes(value, roles):
    return (
        isinstance(value, dict)
        and set(value) == set(roles)
        and all(
            isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v)
            for v in value.values()
        )
    )


def record(db, r, data):
    check(isinstance(data, dict), "RUN_STATE_UNKNOWN")
    phase = data.get("phase")
    check(phase in (*TERMINAL, "starting", "running"), "RUN_STATE_UNKNOWN")
    spec = json.loads(db.get("experiment", r["experiment_id"])["spec"])
    step = data.get("step") if spec.get("progress") else None
    check(
        step is None or type(step) is int and 0 <= step <= spec["target_steps"],
        "INVALID_PROGRESS",
    )
    rc = data.get("exit")
    error = None
    if phase in TERMINAL:
        check(type(rc) is int, "RUN_STATE_UNKNOWN")
    if phase == "succeeded":
        expected = (
            spec["target_steps"]
            if r["migration_id"]
            else spec.get("segment_steps", spec["target_steps"])
        )
        if (
            rc != 0
            or (spec.get("progress") and step != expected)
            or (
                spec.get("checkpoint")
                and not r["migration_id"]
                and not data.get("manifest")
            )
        ):
            phase, error = "failed", "OUTPUT_INCOMPLETE"
    if phase == "failed" and not error:
        error = "PROCESS_FAILED"
    if (
        phase == "succeeded"
        and not r["migration_id"]
        and spec.get("checkpoint", {}).get("validation") == "state-hashes-v1"
    ):
        proof = data.get("result")
        if not (
            isinstance(proof, dict)
            and proof.get("final_step") == step
            and valid_hashes(proof.get("final"), spec["checkpoint"]["roles"])
        ):
            phase, error = "failed", "CHECKPOINT_CONTRACT_MISMATCH"
    if phase == "succeeded" and spec.get("checkpoint") and not r["migration_id"]:
        from yulong.artifacts import checkpoints

        try:
            checkpoints.seal(db, r, step)
        except Error as e:
            if e.code.startswith(("SSH_", "HOST_", "AUTH_", "DNS_")):
                raise
            phase, error = "failed", e.code
    validation = None
    if (
        r["migration_id"]
        and phase in TERMINAL
        and spec["checkpoint"].get("validation") == "state-hashes-v1"
    ):
        plan = db.get("migration", r["migration_id"])
        checkpoint = db.get("checkpoint", plan["checkpoint_id"])
        source = json.loads(db.get("run", checkpoint["run_id"])["metrics"])
        proof = data.get("result", {})
        valid = (
            phase == "succeeded"
            and isinstance(proof, dict)
            and isinstance(source, dict)
            and proof.get("start_step") == checkpoint["step"]
            and proof.get("first_step") == checkpoint["step"] + 1
            and proof.get("final_step") == spec["target_steps"]
            and valid_hashes(proof.get("loaded"), spec["checkpoint"]["roles"])
            and valid_hashes(proof.get("final"), spec["checkpoint"]["roles"])
            and proof["loaded"] == source.get("final")
        )
        validation = "verified" if valid else "failed"
        if not valid and phase == "succeeded":
            phase, error = "failed", "CHECKPOINT_CONTRACT_MISMATCH"
    fields = dict(
        execution_state=phase,
        observation="observed",
        exit_code=rc,
        step=step,
        progress=(100 * step / spec["target_steps"]) if step is not None else None,
        status={"starting": "planned", "cancelled": "interrupted"}.get(phase, phase),
        metrics=dump(data.get("result", {})),
        error_code=error,
        evidence_ref=dump(
            {
                k: data.get(k)
                for k in (
                    "pid",
                    "birth",
                    "child",
                    "child_birth",
                    "process_started_at",
                    "updated_at",
                )
            }
        ),
    )
    if phase in TERMINAL:
        fields["ended_at"] = data["updated_at"]
    with db.tx():
        current = db.get("run", r["id"])
        if current["execution_state"] in TERMINAL:
            return current
        if phase not in TERMINAL:
            if current["last_observed_at"] != r["last_observed_at"]:
                return current
            if current["execution_state"] == "running" and phase == "starting":
                return current
            if current["step"] is not None and (step is None or step < current["step"]):
                return current
        elif (
            current["step"] is not None and step is not None and step < current["step"]
        ):
            fields.update(
                execution_state="failed",
                status="failed",
                error_code="INVALID_PROGRESS",
                step=current["step"],
                progress=current["progress"],
            )
            if validation:
                validation = "failed"
        if all(current[k] == v for k, v in fields.items()):
            db.conn.execute(
                "UPDATE run SET last_observed_at=? WHERE id=?", (now(), r["id"])
            )
            return db.get("run", r["id"])
        if validation:
            db.change("checkpoint", checkpoint["id"], resume_validation=validation)
        return db.change("run", r["id"], last_observed_at=now(), **fields)


def refresh(db, rid, action="refresh"):
    r = managed(db, rid)
    if r["execution_state"] in TERMINAL:
        return r
    try:
        return record(db, r, remote(db, r, action))
    except Error as e:
        unknown(db, r, e.code)
        raise Error("RUN_STATE_UNKNOWN", reason=e.code, run_id=rid) from None


def configure(c):
    p = c["start"]
    p.add_argument("--experiment", required=True)
    p.add_argument("--workspace", required=True)
    p.add_argument("--request-id")
    for name in ("refresh", "show", "logs", "cancel"):
        c[name].add_argument("id")
    c["logs"].add_argument("--tail", type=int, default=50)


def execute(db, a):
    if a.action == "start":
        return start(db, a.experiment, a.workspace, a.request_id)
    if a.action == "show":
        return db.get("run", a.id)
    if a.action == "logs":
        check(1 <= a.tail <= 200)
        result = remote(db, managed(db, a.id), "logs", tail=a.tail)
        return {
            "truncated": result.get("truncated", False),
            "lines": [
                re.sub(r"[^\x20-\x7e\u4e00-\u9fff]", "?", line)
                if not re.search(
                    "password|token|credential|secret|bearer|gh[pousr]_", line, re.I
                )
                else "[redacted]"
                for line in result["lines"]
            ],
        }
    return refresh(db, a.id, a.action)
