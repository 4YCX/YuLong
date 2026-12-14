"""Opt-in Phase 03 fixtures. Never use personal projects or default state."""

import argparse
import os
import json
from pathlib import Path
import subprocess
import time
from yulong.core import dump, check, now, uid
from yulong.db import DB
from yulong import experiments
from yulong.orchestration import plans, queue
import lab02
from phase02 import DEMO, ROOT, experiment_spec


def options(*, comparison=False):
    parser = argparse.ArgumentParser()
    for h in "ab":
        parser.add_argument("--" + h, required=True)
    for flag in ("expected-dir", "evidence", "temporary-peer-keys"):
        parser.add_argument(
            "--" + flag, type=Path, required=flag != "temporary-peer-keys"
        )
    parser.add_argument("--delay", type=float, default=0.14)
    if comparison:
        parser.add_argument(
            "--comparison",
            action="store_true",
            help="Exclude fault injection from the matched DAG trial",
        )
    return parser.parse_args()


def setup(args, source=None):
    os.umask(0o077)
    root = args.evidence.resolve() / uid()
    check(not root.is_relative_to(ROOT), "PRIVATE_DIR_REQUIRED")
    db = DB(root)
    expected = {
        h: json.loads((args.expected_dir / (h + "-preflight.json")).read_text())[
            "expected"
        ]
        for h in "ab"
    }
    check(len(set(expected.values())) == 2, "SAME_HOST")
    if not source:
        check(0 <= args.delay <= 1, "INVALID_DELAY")
        source = (
            (DEMO / "train.py")
            .read_text()
            .replace(
                "progress.flush()",
                f"progress.flush()\n            __import__('time').sleep({args.delay})",
            )
        )
    info = lab02.prepare(
        db,
        [args.a, args.b],
        source,
        (DEMO / "config.json").read_text(),
        ["torch"],
        expected,
    )
    return db, info


def task(db, name):
    with db.tx():
        return db.add(
            "task",
            project_id=db.get("project", "demo")["id"],
            title=name,
            status="pending",
            created_at=now(),
        )["id"]


def gate(db, name):
    return dict(
        key=name,
        kind=plans.GATE,
        task_id=task(db, name),
        completion=dict(type="manual_approval"),
    )


def job(db, info, h, name, steps=100, script=None):
    s = info[h]
    tid = task(db, name)
    spec = script or experiment_spec(s["id"], name, steps)
    e = experiments.add(db, tid, spec)
    return dict(
        key=name,
        task_id=tid,
        experiment_id=e["id"],
        kind=plans.JOB,
        binding_id=s["binding_id"],
        snapshot_id=s["id"],
        slots=1,
        priority=0,
        completion=dict(type="experiment_target"),
    )


def graph(db, info):
    nodes = [
        gate(db, "PREPARE"),
        job(db, info, "a", "BASELINE"),
        job(db, info, "b", "METHOD", 30),
        gate(db, "COMPARE"),
    ]
    return dict(
        schema_version=1,
        name="Continuity",
        max_parallel=2,
        nodes=nodes,
        edges=[
            ["PREPARE", "BASELINE"],
            ["PREPARE", "METHOD"],
            ["BASELINE", "COMPARE"],
            ["METHOD", "COMPARE"],
        ],
    )


def activate(db, spec):
    rev = plans.save(db, "demo", spec)
    flow = plans.plan(db, rev["id"])
    plans.approve(db, flow["id"], flow["digest"])
    queue.transition(db, flow["id"], "start")
    return flow["id"]


def cli(db, *argv, error=None):
    t = time.monotonic()
    cmd = ["yulong", "--state-dir", db.root, *argv, "--json"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        issued_ms = round((time.monotonic() - t) * 1000, 3)
        try:
            stdout, stderr = proc.communicate(timeout=240)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise
        p = subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)
    x = json.loads(p.stderr if p.returncode else p.stdout)
    with (db.root / "calls.jsonl").open("a") as f:
        f.write(
            dump(
                dict(
                    at=now(),
                    issued_at=t,
                    issued_ms=issued_ms,
                    args=argv,
                    ms=round((time.monotonic() - t) * 1000),
                    rc=p.returncode,
                    result=x,
                )
            )
            + "\n"
        )
    if p.returncode:
        check(error is not None and x["error"] == error, x["error"])
    else:
        check(not error, "EXPECTED_ERROR")
    return x


def cleanup(db, info):
    check(
        not db.rows(
            "SELECT id FROM run WHERE execution_state IN ('starting','running')"
        ),
        "STILL_RUNNING",
    )
    check(
        not db.rows("SELECT id FROM reservation WHERE released_at IS NULL"),
        "STILL_RESERVED",
    )
    lab02.cleanup(db, info)
    check(not db.rows("PRAGMA foreign_key_check"), "FK")
    return "verified"
