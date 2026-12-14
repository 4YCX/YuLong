"""Short isolated tasks. Drop a real SSH acknowledgement in the caller only."""

import os
import time
from unittest.mock import patch
from yulong import execution
from yulong.core import check, dump, Error
from yulong.orchestration import controller, queue
import workflow_lab as lab

SCRIPT = """import time,sys,os,json,pathlib
d=pathlib.Path(os.environ["YULONG_RUN_DIR"])
if sys.argv[1]=="failure":
    marker=d.parent.parent/"once"
    if not marker.exists():
        marker.touch()
        raise SystemExit(19)
with (d/"progress.jsonl").open("x") as f:
    for step in range(1,9):
        print(json.dumps({"step":step}),file=f,flush=True)
        time.sleep(float(sys.argv[2]))
print("done")
"""


def run(args):
    start = time.monotonic()
    db, info = lab.setup(args, SCRIPT)

    def job(h, name, delay):
        return lab.job(
            db,
            info,
            h,
            name,
            script=dict(
                schema_version=1,
                snapshot=info[h]["id"],
                name=name,
                argv=["python", "train.py", name, str(delay)],
                progress="jsonl",
                target_steps=8,
            ),
        )

    def activate(nodes, edges):
        return lab.activate(
            db,
            dict(
                name="Faults",
                nodes=nodes,
                edges=edges,
                max_parallel=2,
                schema_version=1,
            ),
        )

    def finish(fid):
        end = time.monotonic() + 60
        while time.monotonic() < end:
            v = lab.cli(db, "workflow", "reconcile", fid)
            if not v["busy"]:
                return v
            time.sleep(0.5)
        raise Error("TIMEOUT")

    fid = activate(
        [job("a", "cancel", 1.5), job("b", "success", 0.8), job("b", "later", 0.01)], []
    )
    real = execution.remote

    def lose(db, r, action, **kw):
        result = real(db, r, action, **kw)
        if action == "launch" and r["resource_id"] == db.get("resource", "a")["id"]:
            raise Error("SSH_TIMEOUT")
        return result

    with patch.object(execution, "remote", lose):
        v = controller.tick(db, fid)
    a, b, later = v["nodes"]
    check(a["state"] == "uncertain" and b["state"] == "running", "ACK_TEST")

    def direct(node, request, error=None):
        return lab.cli(
            db,
            "run",
            "start",
            "--experiment",
            node["experiment_id"],
            "--workspace",
            node["binding_id"],
            "--request-id",
            request,
            error=error,
        )

    direct(a, "conflict-with-reservation", error="RESOURCE_CAPACITY")
    obs = lab.cli(db, "workflow", "reconcile", fid)
    check(all(n["state"] == "running" for n in obs["nodes"][:2]), "NO_OVERLAP")
    queue.transition(db, fid, "pause")
    with patch.dict(os.environ, YULONG_ALLOWED_RESOURCES="b"):
        off = lab.cli(db, "workflow", "reconcile", fid)["nodes"][0]
    check(
        off["state"] == "uncertain"
        and queue.budget(db, a["resource_id"])["reserved"] == 1,
        "RESERVATION_LOST",
    )
    lab.cli(db, "workflow", "reconcile", fid)
    lab.cli(db, "workflow", "node-cancel", a["id"], "--approve")
    v = finish(fid)
    check(
        [n["state"] for n in v["nodes"]]
        == ["cancelled", "succeeded", "waiting_approval"],
        "PAUSE_FAILED",
    )
    check(len(db.rows("SELECT * FROM run")) == 2, "DUPLICATE_RUN")
    queue.transition(db, fid, "continue")
    lab.cli(db, "controller", "tick", "--execution", fid)
    check(finish(fid)["nodes"][2]["state"] == "succeeded", "RESUME_FAILED")
    fid2 = activate(
        [
            job("a", "failure", 0.01),
            job("b", "independent", 0.1),
            lab.gate(db, "review"),
        ],
        [["failure", "review"]],
    )
    controller.tick(db, fid2)
    x, y, g = finish(fid2)["nodes"]
    check(
        x["exit_code"] == 19
        and y["state"] == "succeeded"
        and g["blocker"] == "DEPENDENCY_UNMET",
        "FAILURE_TEST",
    )
    lab.cli(db, "workflow", "node-retry", x["id"], "--approve")
    controller.tick(db, fid2)
    x, y, g = finish(fid2)["nodes"]
    check(
        x["attempt_no"] == 2 and x["state"] == "succeeded" and g["state"] == "ready",
        "RETRY_FAILED",
    )
    managed = job("a", "standalone", 0.4)
    original = direct(managed, "direct-one")
    direct(managed, "direct-two", error="RESOURCE_CAPACITY")
    same = direct(managed, "direct-one")
    check(same["id"] == original["id"], "DUPLICATE_RUN")
    for _ in range(25):
        if same["execution_state"] == "succeeded":
            break
        time.sleep(0.4)
        same = lab.cli(db, "run", "refresh", original["id"])
    check(
        same["execution_state"] == "succeeded"
        and len(db.rows("SELECT id FROM run")) == 7,
        "DIRECT_CAPACITY",
    )
    result = dict(
        direct_conflicts=2,
        stable_request=True,
        ack="unknown",
        reobserved=2,
        repeated_runs=0,
        pause=True,
        offline_held=True,
        cancelled=1,
        independent=True,
        first_exit=19,
        retry_exit=x["exit_code"],
        runs=len(db.rows("SELECT id FROM run")),
    )
    result["cleanup"] = lab.cleanup(db, info)
    result["elapsed_ms"] = round((time.monotonic() - start) * 1000)
    (db.root / "result.json").write_text(dump(result))
    print(dump(result))


if __name__ == "__main__":
    run(lab.options())
