"""Explicit double-host CLI control, with checks shared by the desktop trial."""

import os
import time
import shutil
import resource
from datetime import datetime
from pathlib import Path
from yulong.core import check, dump, Error
from yulong.artifacts import checkpoints
from phase02 import ROLES, local_check
import peer
import workflow_lab as lab
from measure import Measure


def begin(args, managed=True):
    t = time.monotonic()
    p = args.evidence.resolve()
    p.mkdir(parents=True, exist_ok=True)
    wrapper = p / "ssh"
    ssh = shutil.which("ssh")
    check(ssh and " " not in ssh and not wrapper.exists(), "NEED_FRESH_DIRECTORY")
    wrapper.write_text('#!/bin/sh\nprintf x >> "$YL_CALLS"\nexec "' + ssh + '" "$@"\n')
    wrapper.chmod(0o700)
    os.environ.update(
        YL_CALLS=str(p / "ssh.count"),
        PATH=str(p) + os.pathsep + os.environ["PATH"],
        TMPDIR=str(p),
    )
    db, info = lab.setup(args)
    spec = lab.graph(db, info) if managed else None
    (db.root / "graph.json").write_text(dump(spec))
    start = time.monotonic()
    return (
        db,
        info,
        spec,
        start,
        dict(
            setup_s=round(start - t, 3),
            delay=args.delay,
            ssh_setup=(p / "ssh.count").stat().st_size,
        ),
    )


def grant(db, info, keys):
    aid = db.one("SELECT artifact_id FROM member")["artifact_id"]
    return peer.authorize(db, info["session"], "b", "a", keys, artifact_ids=[aid])


def nodes(view):
    return {n["key"]: n for n in view["nodes"]}


def segment(v):
    n = nodes(v)
    check(
        n["BASELINE"]["state"] == "succeeded"
        and n["METHOD"]["state"] == "needs_recovery"
        and n["METHOD"]["step"] == 30
        and n["COMPARE"]["state"] == "waiting_dependency",
        "EARLY_UNLOCK",
    )
    return n["METHOD"]["id"]


def validate(view):
    n = nodes(view["flow"])
    check(
        n["COMPARE"]["state"] == "ready" and n["METHOD"]["attempt_no"] == 2, "NOT_READY"
    )
    by_id = {r["id"]: r for r in view["runs"]}
    base, b = [by_id[n[k]["run_id"]] for k in ("BASELINE", "METHOD")]
    a = by_id[b["resumed_from_run_id"]]
    check(
        len(by_id) == 3
        and a["exit_code"] == 0
        and a["step"] == 30
        and b["step"] == base["step"] == 100
        and b["experiment_id"] == a["experiment_id"]
        and b["task_id"] == a["task_id"]
        and a["resource_id"] != b["resource_id"] == base["resource_id"]
        and b["migration_id"] == n["METHOD"]["migration_id"],
        "BROKEN_LINEAGE",
    )
    res = b["metrics"]
    check(
        res["start_step"] == 30
        and res["first_step"] == 31
        and res["loaded"] == a["metrics"]["final"]
        and res["final_step"] == 100,
        "BAD_RESUME",
    )
    check(
        set(res["final"]) == set(ROLES)
        and all(
            res[k] == base["metrics"][k] for k in ("framework", "final", "lr", "loss")
        ),
        "REFERENCE_MISMATCH",
    )
    return res


def end(db, info, fid, results, start):
    v = lab.cli(db, "view", "project", "--project", "demo", "--execution", fid)
    hand = lab.cli(db, "workflow", "handoff", fid)
    check(
        hand["state"] == "succeeded"
        and not hand["remaining"]
        and len(hand["nodes"]) == 4
        and "/" not in dump(hand),
        "HANDOFF",
    )
    lab.cli(db, "view", "activity", "--project", "demo")
    transfer = db.one("SELECT * FROM transfer")
    artifact = db.get("artifact", transfer["artifact_id"])
    check(
        transfer["mode"] == "direct"
        and transfer["bytes_sent_this_attempt"] == artifact["size_bytes"],
        "NOT_DIRECT",
    )
    elapsed = time.monotonic() - start
    start_ov = max(r["process_started_at"] for r in v["runs"] if not r["migration_id"])
    end_ov = min(r["ended_at"] for r in v["runs"] if not r["migration_id"])
    overlap = (
        datetime.fromisoformat(end_ov) - datetime.fromisoformat(start_ov)
    ).total_seconds()
    check(overlap > 0, "NO_OVERLAP")
    results.update(
        wall_s=round(elapsed, 3),
        ssh_total=Path(os.environ["YL_CALLS"]).stat().st_size,
        view=v,
        handoff=hand,
        bytes_sent=artifact["size_bytes"],
        direct_ms=transfer["elapsed_ms"],
        overlap=[start_ov, end_ov, overlap],
        files_scanned=local_check(db.root.parent, artifact),
    )
    (db.root / "before.json").write_text(dump(results))
    os.environ.pop("YULONG_ALLOWED_RESOURCES", None)
    t = time.monotonic()
    results.update(
        cleanup=lab.cleanup(db, info), cleanup_s=round(time.monotonic() - t, 3)
    )
    ck = checkpoints.show(db, v["checkpoints"][0]["id"])
    check(
        ck["byte_integrity"] == "unavailable" and ck["resume_validation"] == "verified",
        "CLEANUP_HISTORY",
    )
    for mode, who in [
        ("self", resource.RUSAGE_SELF),
        ("children", resource.RUSAGE_CHILDREN),
    ]:
        r = resource.getrusage(who)
        results[mode] = dict(cpu_s=r.ru_utime + r.ru_stime, peak_kib=r.ru_maxrss)
    (db.root / "result.json").write_text(dump(results))
    print("PASS", results["wall_s"], overlap, artifact["size_bytes"])


def run(args):
    compare = args.comparison
    db, info, spec, start, out = begin(args)

    def cli(*args, **kw):
        return lab.cli(db, *args, **kw)

    def wf(*args, **kw):
        return cli("workflow", *args, **kw)

    def wait():
        deadline = time.monotonic() + 160
        while time.monotonic() < deadline:
            time.sleep(2)
            v = cli("controller", "tick", "--execution", fid)
            if not v["busy"]:
                return v
        raise Error("TIMEOUT")

    rev = wf("import", "--project", "demo", "--spec", str(db.root / "graph.json"))["id"]
    wf("validate", rev)
    f = wf("plan", rev)
    fid = f["id"]
    wf("approve", fid, "--digest", f["digest"])
    wf("start", fid)
    v = cli("controller", "tick", "--execution", fid)
    check(not v["busy"], "EARLY_RUN")
    timer = Measure(db)
    wf("gate", nodes(v)["PREPARE"]["id"], "--approve", "--evidence", "fixture-verified")
    v = cli("controller", "tick", "--execution", fid)
    check(v["busy"] == 2, "NO_PARALLEL")
    if compare:
        for _ in range(5):
            time.sleep(2)
            current = cli("controller", "tick", "--execution", fid)
            if all(
                nodes(current)[k]["state"] == "running" and nodes(current)[k]["step"]
                for k in ("METHOD", "BASELINE")
            ):
                out["live"] = current
                break
        check("live" in out, "PARALLEL_PROGRESS_MISSING")
    else:
        time.sleep(5)
        wf("pause", fid)
        out["live"] = wf("reconcile", fid)
        wf("continue", fid)
    iid = segment(wait())
    auth = grant(db, info, args.temporary_peer_keys)
    try:
        p = wf(
            "migrate",
            iid,
            "--to-workspace",
            info["a"]["binding_id"],
            "--peer-config",
            auth["config"],
        )
        opts = [iid, "--migration", p["id"], "--digest", p["plan_digest"]]
        if not compare:
            wf("copy", *opts, error="APPROVAL_REQUIRED")
        check(wf("copy", *opts, "--approve")["status"] == "ready", "COPY")
    finally:
        peer.revoke(db, auth)
    os.environ["YULONG_ALLOWED_RESOURCES"] = "a"
    cli("resource", "refresh", "b", error="RESOURCE_DENIED")
    cli("checkpoint", "verify", p["checkpoint_id"], "--resource", "a")
    if not compare:
        wf("resume-run", *opts, error="APPROVAL_REQUIRED")
    wf("resume-run", *opts, "--approve")
    cli("controller", "tick", "--execution", fid)
    wait()
    view = cli("view", "project", "--project", "demo")
    validate(view)
    wf(
        "gate",
        nodes(view["flow"])["COMPARE"]["id"],
        "--approve",
        "--evidence",
        "equal-six-states",
    )
    out["core"] = timer.finish()
    end(db, info, fid, out, start)


if __name__ == "__main__":
    run(lab.options(comparison=True))
