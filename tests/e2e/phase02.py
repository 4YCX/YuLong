"""Explicitly authorized, isolated CPU experiment. Evidence stays outside Git."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

from yulong.artifacts import checkpoints
from yulong.core import check, dump, uid
from yulong.db import DB
import lab02
import peer

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "examples" / "phase02_demo"
ROLES = ["model", "optimizer", "scheduler", "rng", "global_step", "data_cursor"]


def experiment_spec(snapshot_id, name, steps):
    spec = dict(
        schema_version=1,
        name=name,
        snapshot=snapshot_id,
        argv=["python", "train.py", "--steps", str(steps)],
        progress="jsonl",
        target_steps=100,
    )
    if steps == 30:
        spec.update(
            segment_steps=30,
            checkpoint=dict(
                format="toy-torch-v1",
                roles=ROLES,
                validation="state-hashes-v1",
                resume_argv=[
                    "python",
                    "train.py",
                    "--steps",
                    "100",
                    "--resume",
                    "{checkpoint_path}",
                ],
            ),
        )
    return spec


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def local_check(root, artifact):
    count = 0
    for tree in (root, ROOT):
        for path in tree.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            count += 1
            check(path.name != "state.pt", "LOCAL_PAYLOAD")
            if path.stat().st_size == artifact["size_bytes"]:
                check(
                    file_hash(path) != artifact["sha256"],
                    "LOCAL_PAYLOAD",
                )
    return count


def run(args):
    os.umask(0o077)
    start = time.monotonic()
    root = args.evidence.resolve() / uid()
    check(not root.is_relative_to(ROOT), "PRIVATE_DIR_REQUIRED")
    root.mkdir(mode=0o700, parents=True)
    tmp = root / "tmp"
    tmp.mkdir()
    env = dict(os.environ, TMPDIR=str(tmp))
    db = DB(root)
    results = {"elapsed_ms": {}, "commands": 0, "cleanup": "pending"}
    results["initial_db_bytes"] = (
        db.one("PRAGMA page_count")["page_count"]
        * db.one("PRAGMA page_size")["page_size"]
    )
    results["initial_local_bytes"] = sum(
        f.stat().st_size for f in root.rglob("*") if f.is_file()
    )

    def store():
        (root / "observations.json").write_text(dump(results))

    def measure(k):
        nonlocal start
        end = time.monotonic()
        results["elapsed_ms"][k] = round((end - start) * 1000)
        start = end
        store()

    def cli(*cmd, error=None):
        r = subprocess.run(
            ["yulong", "--state-dir", str(root), *cmd, "--json"],
            env=env,
            capture_output=True,
            timeout=300,
        )
        results["commands"] += 1
        data = json.loads(r.stderr if r.returncode else r.stdout)
        with (root / "cli.jsonl").open("a") as f:
            f.write(dump(dict(args=cmd, rc=r.returncode, result=data)) + "\n")
        if r.returncode:
            check(
                error is not None and data.get("error") == error,
                data.get("error", "CLI_FAILED"),
            )
        else:
            check(not error, "EXPECTED_BLOCK")
        return data

    def finish(r, n):
        deadline = time.monotonic() + 120
        while r["execution_state"] in ("starting", "running"):
            check(time.monotonic() < deadline, "TIMEOUT")
            time.sleep(0.6)
            r = cli("run", "refresh", r["id"])
        cli("run", "logs", r["id"], "--tail", "5")
        check(
            r["status"] == "succeeded" and r["exit_code"] == 0 and r["step"] == n,
            r["error_code"] or "TRAIN_FAILED",
        )
        return r, json.loads(r["metrics"])

    expected = {
        h: json.loads((args.expected_dir / (h + "-preflight.json")).read_text())[
            "expected"
        ]
        for h in "ab"
    }
    info = lab02.prepare(
        db,
        [args.a, args.b],
        (DEMO / "train.py").read_text(),
        (DEMO / "config.json").read_text(),
        ["torch"],
        expected,
    )

    if args.offset_only:
        import offset

        measure("setup")
        results["offset"] = offset.run(db, info, args.temporary_peer_keys)
        measure("offset")
        results["files_scanned"] = local_check(
            root,
            dict(
                size_bytes=results["offset"]["bytes_total"],
                sha256=results["offset"]["sha256"],
            ),
        )
        results["db_bytes"] = (
            db.one("PRAGMA page_count")["page_count"]
            * db.one("PRAGMA page_size")["page_size"]
        )
        results["local_bytes"] = sum(
            f.stat().st_size for f in root.rglob("*") if f.is_file()
        )
        lab02.cleanup(db, info)
        results["cleanup"] = "verified"
        measure("cleanup")
        print("PASS", results["offset"]["bytes_sent_this_attempt"])
        return

    def train(name, steps):
        t = cli(
            "task",
            "add",
            "--project",
            "demo",
            "--title",
            name,
            "--objective",
            "Train toy model to step 100",
        )
        spec = experiment_spec(info["a"]["id"], name, steps)
        path = root / (name + ".json")
        path.write_text(dump(spec))
        exp = cli("experiment", "add", "--task", t["id"], "--spec", str(path))
        cli("task", "update", t["id"], "--status", "running")
        return finish(
            cli(
                "run",
                "start",
                "--experiment",
                exp["id"],
                "--workspace",
                info["a"]["binding_id"],
                "--request-id",
                uid(),
            ),
            steps,
        )

    try:
        measure("setup")
        reference, baseline = train("reference", 100)
        cli("task", "update", reference["task_id"], "--status", "completed")
        results["reference"] = baseline
        measure("reference")
        a, segment = train("continuity", 30)
        results["source"] = segment
        eid = a["experiment_id"]
        cid = cli("checkpoint", "register", "--run", a["id"])["id"]
        aid = checkpoints.members(db, cid)[0]["artifact_id"]
        artifact = db.get("artifact", aid)
        results["size_bytes"] = artifact["size_bytes"]
        results["sha256"] = artifact["sha256"]
        measure("source")
        auth = peer.authorize(
            db, info["session"], "a", "b", args.temporary_peer_keys, artifact_ids=[aid]
        )
        try:
            pid = cli(
                "migration",
                "plan",
                "--experiment",
                eid,
                "--checkpoint",
                cid,
                "--to-workspace",
                info["b"]["binding_id"],
                "--peer-config",
                auth["config"],
            )["id"]
            check(
                cli("migration", "execute", pid, "--approve")["status"] == "ready",
                "NOT_READY",
            )
        finally:
            peer.revoke(db, auth)
        transfer = db.one("SELECT * FROM transfer")
        check(
            transfer["mode"] == "direct"
            and transfer["bytes_sent_this_attempt"] == artifact["size_bytes"],
            "NOT_DIRECT",
        )
        results["direct_ms"] = transfer["elapsed_ms"]
        measure("migration")
        env["YULONG_ALLOWED_RESOURCES"] = "b"
        results["denial"] = cli("resource", "refresh", "a", error="RESOURCE_DENIED")[
            "error"
        ]
        cli("checkpoint", "verify", cid, "--resource", "b")
        b, res = finish(cli("migration", "resume-run", pid, "--approve"), 100)
        results["resumed"] = res
        check(
            b["resumed_from_run_id"] == a["id"]
            and b["experiment_id"] == eid
            and b["task_id"] == a["task_id"],
            "BROKEN_LINEAGE",
        )
        check(
            res["start_step"] == 30
            and res["first_step"] == 31
            and res["loaded"] == segment["final"]
            and res["final_step"] == 100,
            "BAD_RESUME",
        )
        check(
            set(res["final"]) == set(ROLES)
            and all(
                res[k] == baseline[k] for k in ("framework", "final", "lr", "loss")
            ),
            "REFERENCE_MISMATCH",
        )
        measure("recovery")
        cli("task", "update", a["task_id"], "--status", "completed")
        hand = cli("handoff", "export", "--project", "demo", "--task", a["task_id"])
        (root / "handoff.json").write_text(dump(hand))
        hand = json.loads((root / "handoff.json").read_text())
        check(
            {r["id"] for r in hand["runs"]} == {a["id"], b["id"]}
            and len(hand["verified_locations"]) == 2,
            "HANDOFF_INCOMPLETE",
        )
        check(
            all(
                s not in dump(hand)
                for s in (args.a, args.b, *info["dirs"].values(), "remote_path", "argv")
            ),
            "HANDOFF_PRIVATE",
        )
        check(
            cli("experiment", "show", hand["experiments"][0]["id"])["id"] == eid,
            "UNKNOWN_EXPERIMENT",
        )
        check(
            cli("migration", "show", hand["migrations"][0]["id"])["status"] == "ready",
            "UNKNOWN_PLAN",
        )
        check(
            cli("checkpoint", "show", hand["checkpoints"][0]["id"])["resume_validation"]
            == "verified",
            "UNVERIFIED",
        )
        check(
            cli("artifact", "show", hand["artifacts"][0]["id"])["sha256"]
            == artifact["sha256"],
            "UNKNOWN_ARTIFACT",
        )
        check(
            len(
                cli("report", "--project", hand["project"]["id"], "--format", "json")[
                    "runs"
                ]
            )
            == 3,
            "HISTORY_INCOMPLETE",
        )
        results["files_scanned"] = local_check(root, artifact)
        results["db_bytes"] = (
            db.one("PRAGMA page_count")["page_count"]
            * db.one("PRAGMA page_size")["page_size"]
        )
        results["local_bytes"] = sum(
            f.stat().st_size for f in root.rglob("*") if f.is_file()
        )
        measure("handoff")
    finally:
        if not db.rows(
            "SELECT id FROM run WHERE execution_state IN ('starting','running')"
        ):
            lab02.cleanup(db, info)
            results["cleanup"] = "verified"
            results["post_cleanup"] = [
                checkpoints.show(db, c["id"])["byte_integrity"]
                for c in db.rows("SELECT id FROM checkpoint")
            ]
        measure("cleanup")
    check(
        results["cleanup"] == "verified" and results["post_cleanup"] == ["unavailable"],
        "CLEANUP_UNVERIFIED",
    )
    print("PASS", results["elapsed_ms"], results["size_bytes"], res["loss"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for flag in ("a", "b"):
        parser.add_argument("--" + flag, required=True)
    for flag in ("evidence", "temporary-peer-keys", "expected-dir"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--offset-only", action="store_true")
    run(parser.parse_args())
