"""Local-only fallback. Both workers and their temporary payloads live on one host."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import time
from unittest.mock import patch

from yulong import experiments, execution, recovery, transport, resources
from yulong.core import check, dump, now, uid, Error
from yulong.db import DB
from yulong.transfers import engine
from yulong.workspace import bindings
from phase02 import DEMO, ROOT, experiment_spec
import lab02


def run(args):
    os.umask(0o077)
    root = args.evidence.resolve() / uid()
    check(not root.is_relative_to(ROOT), "PRIVATE_DIR_REQUIRED")
    root.mkdir(mode=0o700, parents=True)
    db = DB(root / "state")
    homes = {}
    for host in ("a.invalid", "b.invalid"):
        home = root / host
        home.mkdir()
        homes[host] = home
    result = dict(environment="simulated transport, two directories on one host")
    start = time.monotonic()

    def worker(host, q, extra):
        return [
            "env",
            "HOME=" + str(homes[host]),
            "sh",
            "-c",
            transport.command(q, extra),
        ]

    def local(ep, q, extra=""):
        return worker(ep["host"], q, extra)

    def peer(db, rid, config, q):
        r, ep = resources.active(db, rid)
        return worker(
            ep["host"], dict(q, expected=r["identity_evidence"]), engine.REMOTE
        )

    def wait(r):
        deadline = time.monotonic() + 120
        while r["execution_state"] not in execution.TERMINAL:
            check(time.monotonic() < deadline, "TIMEOUT")
            time.sleep(0.25)
            r = execution.refresh(db, r["id"])
        check(
            r["status"] == "succeeded" and r["exit_code"] == 0,
            r["error_code"] or "TRAIN_FAILED",
        )
        return json.loads(r["metrics"])

    def training(name, steps):
        with db.tx():
            task = db.add(
                "task",
                project_id=project["id"],
                title=name,
                status="running",
                created_at=now(),
            )
        snapshot = info["a"]
        spec = experiment_spec(snapshot["id"], name, steps)
        exp = experiments.add(db, task["id"], spec)
        r = execution.start(db, exp["id"], snapshot["binding_id"], uid())
        result[name] = wait(r)
        return r

    with patch.object(transport, "argv", local), patch.object(engine, "peer", peer):
        session = uid()
        project = db.project("demo")
        for h in "ab":
            resources.register(db, h, host=h + ".invalid", user="demo", port=2222)
            resources.inspect_resource(db, h)
        info = dict(session=session, dirs=lab02.setup(db, session))
        for h in "ab":
            code = lab02.operate(
                db,
                session,
                h,
                "deploy",
                **{n: (DEMO / n).read_text() for n in ("train.py", "config.json")},
            )
            binding = bindings.bind(db, "demo", h, code["path"])
            info[h] = bindings.snapshot(
                db, binding["id"], str(args.python.absolute()), "config.json", ["torch"]
            )
        (root / "lab.json").write_text(dump(info))
        try:
            training("reference", 100)
            a = training("continuity", 30)
            cid = db.one("SELECT id FROM checkpoint")["id"]
            plan = recovery.plan(db, a["experiment_id"], cid, info["b"]["binding_id"])
            check(plan["status"] == "checked", plan["last_error"] or "BLOCKED")
            pid = plan["id"]
            check(
                recovery.apply(db, pid, approve=True)["status"] == "ready", "NOT_READY"
            )
            with patch.dict(os.environ, YULONG_ALLOWED_RESOURCES="b"):
                try:
                    resources.active(db, "a")
                except Error as e:
                    check(e.code == "RESOURCE_DENIED", e.code)
                else:
                    raise Error("UNRESTRICTED")
                b = recovery.resume(db, pid, approve=True)
                res = wait(b)
                result["resumed"] = res
                check(
                    b["resumed_from_run_id"] == a["id"]
                    and res["loaded"] == result["continuity"]["final"],
                    "BAD_RESUME",
                )
                check(
                    res["first_step"] == 31
                    and res["final_step"] == 100
                    and all(
                        res[k] == result["reference"][k]
                        for k in ("lr", "loss", "final")
                    ),
                    "REFERENCE_MISMATCH",
                )
                hand = json.loads(
                    subprocess.check_output(
                        [
                            "yulong",
                            "--state-dir",
                            db.root,
                            "handoff",
                            "export",
                            "--project",
                            "demo",
                            "--task",
                            a["task_id"],
                            "--json",
                        ]
                    )
                )
                check(
                    len(hand["runs"]) == 2
                    and hand["checkpoints"][0]["resume_validation"] == "verified",
                    "HANDOFF_INCOMPLETE",
                )
                result["status"] = "PASS"
        finally:
            if not db.rows(
                "SELECT id FROM run WHERE execution_state IN ('starting','running')"
            ):
                lab02.cleanup(db, info)
                result["cleanup"] = "verified"
            result["elapsed_ms"] = round((time.monotonic() - start) * 1000)
            (root / "observations.json").write_text(dump(result))
        print(
            result["status"],
            result["environment"],
            res["framework"],
            result["elapsed_ms"],
            "ms",
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--python", required=True, type=Path)
    p.add_argument("--evidence", required=True, type=Path)
    run(p.parse_args())
