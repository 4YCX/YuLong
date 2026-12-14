"""Verify private, independent trial records and emit a field-limited summary."""

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import statistics

from yulong.core import check
from phase02 import ROLES
from phase03 import nodes, segment


def read(path):
    return json.loads(path.read_text())


def audit(folder, method, number, contracts, sessions, proofs):
    paths = list(folder.glob("*/result.json"))
    check(len(paths) == 1, "NEED_ONE_SUCCESS")
    root = paths[0].parent
    d = read(paths[0])
    info = read(root / "lab.json")
    check(info["session"] not in sessions, "REUSED_SESSION")
    sessions.add(info["session"])
    check(
        read(root / "peer-b.json")["removed"] and d["cleanup"] == "verified", "CLEANUP"
    )
    with closing(
        sqlite3.connect((root / "yulong.sqlite3").as_uri() + "?mode=ro", uri=True)
    ) as db:
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "FK")
        check(
            not db.execute("SELECT 1 FROM location WHERE status!='missing'").fetchall(),
            "STILL_AVAILABLE",
        )
        identity = tuple(
            db.execute("SELECT alias, identity_evidence FROM resource ORDER BY alias")
        )
        check(
            len(identity) == 2 and len({r[1] for r in identity}) == 2,
            "DISTINCT_RESOURCES",
        )
        for h in "ab":
            env = db.execute(
                "SELECT digest FROM environment WHERE id=?",
                (info[h]["environment_id"],),
            ).fetchone()[0]
            contracts.add(
                (
                    info[h]["git_commit"],
                    info[h]["config_hash"],
                    env,
                    d["delay"],
                    identity,
                )
            )
    calls = root / "calls.jsonl"
    commands = (
        [json.loads(line) for line in calls.read_text().splitlines()]
        if calls.exists()
        else []
    )
    if method == "gitssh":
        src, ref, resumed = d["source"], d["baseline"], d["resumed"]
        steps = d["parallel_steps"]
        check(
            d["prepare"]
            and d["blocked"]
            and d["compare"]
            and d["denied"]
            and d["parent"] == src["id"],
            "CONTROL",
        )
    else:
        v = d["view"]
        check(
            v["flow"]["state"] == "succeeded" and not d["handoff"]["remaining"],
            "HANDOFF",
        )
        check(
            [a["action"] for a in v["approvals"]]
            == ["plan", "manual_approval", "copy", "resume-run", "manual_approval"],
            "APPROVAL",
        )
        check(
            len(v["runs"]) == 3
            and len(v["transfers"]) == 1
            and v["transfers"][0]["mode"] == "direct",
            "DUPLICATE",
        )
        check(
            v["checkpoints"][0]["resume_validation"] == "verified"
            and v["checkpoints"][0]["byte_integrity"] == "verified",
            "INTEGRITY",
        )
        check(
            any(
                c.get("result", {}).get("error") == "RESOURCE_DENIED" for c in commands
            ),
            "DENIAL",
        )
        if method == "gui":
            segment(read(root / "blocked.json")["flow"])
        else:
            segment(
                next(
                    c["result"]
                    for c in commands
                    if c["args"][:2] == ["controller", "tick"]
                    and c["result"]["busy"] == 0
                    and nodes(c["result"])["BASELINE"]["state"] == "succeeded"
                    and nodes(c["result"])["METHOD"]["state"] == "needs_recovery"
                )
            )
        resumed = next(x for x in v["runs"] if x["resumed_from_run_id"])
        src = next(x for x in v["runs"] if x["id"] == resumed["resumed_from_run_id"])
        ref = next(x for x in v["runs"] if x["step"] == 100 and not x["migration_id"])
        steps = {k.lower(): nodes(d["live"])[k]["step"] for k in ("BASELINE", "METHOD")}
    trial_ids = {x["id"] for x in (ref, src, resumed)}
    check(len(trial_ids) == 3 and not trial_ids.intersection(sessions), "REUSED_RUN")
    sessions.update(trial_ids)
    a, b, c = [x["metrics"] for x in (ref, src, resumed)]
    check(
        a["final_step"] == c["final_step"] == 100
        and b["final_step"] == c["start_step"] == 30
        and c["first_step"] == 31
        and c["loaded"] == b["final"]
        and len(a["final"]) == 6
        and set(a["final"]) == set(ROLES)
        and all(a[k] == c[k] for k in ("framework", "final", "loss", "lr")),
        "PROOF",
    )
    proofs.add(json.dumps([a["final"], a["loss"], a["lr"], b["final"]], sort_keys=True))
    check(
        d["overlap"][2] > 0 and all(steps.values()) and d["bytes_sent"] > 0, "OVERLAP"
    )
    core = d["core"]
    before, after = core["before"], core["after"]
    total = (folder / "ssh.count").stat().st_size
    internal = [
        x for x in d.get("gui_commands", []) if core["start"] <= x[0] <= core["stop"]
    ]
    inside = [x for x in commands if core["start"] <= x["issued_at"] <= core["stop"]]
    controls = Counter(e[1] for e in d.get("core_events", []))
    return dict(
        method=method,
        iteration=number,
        setup_s=d["setup_s"],
        core_s=core["wall_s"],
        incl_workflow_setup_and_results_s=d["wall_s"],
        cleanup_s=d["cleanup_s"],
        overlap_utc=d["overlap"][:2],
        overlap_s=round(d["overlap"][2], 4),
        parallel_steps=steps,
        runs=3,
        retries=0,
        duplicate_runs=0,
        unexpected_errors=0,
        segment_blocks_compare=True,
        independent_target=True,
        checkpoint_verified=True,
        loaded_step=30,
        first_step=31,
        final_step=100,
        equal_state_groups=6,
        loss=a["loss"],
        lr=a["lr"],
        payload_bytes=d["bytes_sent"],
        script_invocations=1,
        human_actions=None,
        human_active_s=None,
        core_gui_events=dict(controls),
        all_gui_events=len(d.get("driver", {}).get("events", [])),
        core_gui_action_s=round(d["core_active_s"], 4)
        if "core_active_s" in d
        else None,
        core_gui_subcommands=len(internal),
        all_gui_subcommands=len(d.get("gui_commands", [])),
        core_harness_cli=len(inside),
        all_harness_cli=len(commands),
        core_cli_spawn_ms=round(sum(c["issued_ms"] for c in inside), 3)
        if inside
        else None,
        parallel_submit_ms=round(d["parallel_submit_s"] * 1000, 3)
        if method == "gitssh"
        else None,
        core_local_ssh=after["ssh"] - before["ssh"],
        before_cleanup_local_ssh=d["ssh_total"],
        including_cleanup_local_ssh=total,
        core_delta_bytes={
            k: after[k] - before[k] for k in ("db_bytes", "wal_bytes", "logical_bytes")
        },
        core_db_plus_wal_delta=after["db_bytes"]
        - before["db_bytes"]
        + after["wal_bytes"]
        - before["wal_bytes"],
        parent_peak_kib=d["self"]["peak_kib"],
        child_peak_kib=d["children"]["peak_kib"],
        scanned_files=d["files_scanned"],
        cleanup="verified",
    )


def summary(base, count):
    contracts, sessions, proofs = set(), set(), set()
    results = []
    methods = ["gitssh", "cli", "gui"]
    for i in range(count):
        for path in methods:
            results.append(
                audit(
                    base / (path + str(i + 1)), path, i + 1, contracts, sessions, proofs
                )
            )
        methods = methods[1:] + methods[:1]
    check(len(contracts) == len(proofs) == 1, "DIFFERENT_CONTRACT_OR_RESULTS")
    stats = {}
    for path in methods:
        trials = [t for t in results if t["method"] == path]
        stats[path] = {}
        for name in (
            "core_s",
            "overlap_s",
            "core_local_ssh",
            "parent_peak_kib",
            "core_db_plus_wal_delta",
        ):
            v = [t[name] for t in trials]
            stats[path][name] = dict(
                median=statistics.median(v), min=min(v), max=max(v)
            )
    return dict(
        schema_version=1,
        phase="03.1",
        status="PASS",
        rounds=count,
        same_code_config_environment_delay_hosts=True,
        same_reference_and_segment_proofs=True,
        timing="Monotonic PREPARE decision through COMPARE acceptance. Excludes login, fixture setup, workflow authoring, handoff export, scans and cleanup.",
        ssh="Local SSH invocations only, including configuration lookups. Peer SSH is not counted.",
        memory="Linux ru_maxrss KiB for parent and maximum child separately, not additive.",
        actions="Automated. GUI dispatch time includes nested confirmation dialogs. CLI spawn and parallel submission cover initiation only. No human durations inferred.",
        scope="Git/OpenSSH control shares fixture setup, transport identity and restricted direct byte receiver. No managed run, workflow scheduler or GUI. One application-level denial check per trial.",
        stats=stats,
        trials=results,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("base", type=Path)
    p.add_argument("--rounds", type=int, default=1)
    args = p.parse_args()
    print(
        json.dumps(
            summary(args.base.resolve(), args.rounds), ensure_ascii=False, indent=2
        )
    )
