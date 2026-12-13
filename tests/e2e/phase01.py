"""Opt-in two-host acceptance. Never run by pytest. See docs/TEST_PROTOCOL.md."""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path
from contextlib import contextmanager
import fixture
import peer
from yulong.core import uid, check, dump, Error
from yulong.db import DB


@contextmanager
def temporary_access(db, session, known_hosts, src, dst):
    if not known_hosts:
        yield []
        return
    info = peer.authorize(db, session, src, dst, known_hosts)
    try:
        yield ["--peer-config", info["config"]]
    finally:
        peer.revoke(db, info)


def run(args):
    os.umask(0o077)
    session = uid()
    state = args.evidence / session
    db = DB(state)

    def cli(*commands, offline=False):
        where = state / "simulation" if offline else state
        p = subprocess.run(
            ["yulong", "--state-dir", str(where), *commands, "--json"],
            capture_output=True,
        )
        if p.returncode:
            raise Error(json.loads(p.stderr)["error"])
        return json.loads(p.stdout)

    def remote(side, action, name=""):
        return fixture.fixture(db, session, side, action, name)

    def save(name, data):
        (state / name).write_text(dump(data))

    for side, alias in (("a", args.a), ("b", args.b)):
        cli("resource", "add", "--alias", side, "--ssh-alias", alias)
        cli("resource", "inspect", side)
    cli(
        "project",
        "add",
        "--name",
        "demo",
        "--description",
        "Migrate one stable artifact",
    )
    task = cli("task", "add", "--project", "demo", "--title", "Remote migration")
    run = cli(
        "run", "add", "--task", task["id"], "--resource", "a", "--agent", "manual"
    )
    roots = fixture.setup(db, session)
    name = "sample.pt"
    paths = {h: roots[h] + "/" + name for h in roots}
    owned = set()
    artifact = None
    try:
        remote("a", "generate", name)
        digest = remote("a", "digest", name)
        owned.add("a")
        artifact = cli(
            "artifact",
            "register",
            "--resource",
            "a",
            "--path",
            paths["a"],
            "--project",
            "demo",
            "--kind",
            "checkpoint",
            "--run",
            run["id"],
            "--hash",
        )
        aid = artifact["id"]
        check(artifact["sha256"] == digest["sha256"], "SOURCE_CHANGED")
        if args.temporary_peer_keys:
            with temporary_access(
                db, session, args.temporary_peer_keys, "b", "a"
            ) as opts:
                cli("transfer", "probe", "--from", "b", "--to", "a", *opts)
        with temporary_access(db, session, args.temporary_peer_keys, "a", "b") as opts:
            plan = cli(
                "transfer",
                "plan",
                aid,
                "--from",
                "a",
                "--to",
                "b",
                "--target",
                paths["b"],
                "--mode",
                args.mode,
                *opts,
            )
            check(plan["mode"] != "reuse", "UNEXPECTED_TARGET")
            start = time.monotonic()
            result = cli("transfer", "start", plan["id"])
            wall = round((time.monotonic() - start) * 1000)
            check(result["status"] == "completed", "NOT_COMPLETED")
            owned.add("b")
        check(remote("b", "digest", name) == digest, "CHECKSUM_MISMATCH")
        cli(
            "run",
            "update",
            run["id"],
            "--status",
            "succeeded",
            "--progress",
            "100",
            "--evidence",
            "T08",
        )
        cli("task", "update", task["id"], "--status", "completed")
        simulation = DB(state / "simulation")
        db.conn.backup(simulation.conn)
        simulation.conn.close()
        cli(
            "resource",
            "mark-released",
            "a",
            "--reason",
            "simulation only",
            offline=True,
        )
        obj = cli("artifact", "verify", aid, "--resource", "b", offline=True)
        check(
            obj["id"] == aid
            and obj["recoverability"] == "verified"
            and len(obj["locations"]) == 2,
            "OFFLINE_RECOVERY",
        )
        handoff = cli(
            "handoff", "export", "--project", "demo", "--task", task["id"], offline=True
        )
        check(
            len(handoff["verified_locations"]) == 1
            and handoff["verified_locations"][0]["id"] == result["target_location_id"],
            "HANDOFF_FAILED",
        )
        save("handoff.json", handoff)
        save(
            "observations.json",
            dict(plan=plan, transfer=result, observed=obj, wall_ms=wall, digest=digest),
        )
    finally:
        for side in sorted(owned):
            if remote(side, "digest", name) != digest:
                raise Error("CHANGED_TEST_FILE")
            remote(side, "delete", name)
            if artifact:
                try:
                    cli("artifact", "verify", artifact["id"], "--resource", side)
                except Error as e:
                    check(e.code == "MISSING", "CLEANUP_UNVERIFIED")
                else:
                    raise Error("CLEANUP_UNVERIFIED")
        for side in roots:
            check(
                remote(side, "inventory")["names"] == ["marker"], "UNEXPECTED_REMAINDER"
            )
            remote(side, "remove")
            check(not remote(side, "exists")["exists"], "CLEANUP_UNVERIFIED")
    return dict(
        mode=result["mode"],
        wall_ms=wall,
        size_bytes=digest["size"],
        sha256=digest["sha256"],
        cleanup="verified",
        offline_recheck=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a", required=True, help="approved SSH alias")
    parser.add_argument("--b", required=True, help="approved SSH alias")
    parser.add_argument(
        "--evidence",
        required=True,
        type=Path,
        help="private directory outside repository",
    )
    parser.add_argument("--mode", choices=("direct", "relay"), default="direct")
    parser.add_argument(
        "--temporary-peer-keys",
        type=Path,
        help="explicitly authorize restricted ephemeral keys. Value is a trusted ED25519 known_hosts file.",
    )
    args = parser.parse_args()
    if args.mode == "relay" and args.temporary_peer_keys:
        parser.error("peer keys are for direct only")
    if Path(__file__).resolve().parents[2] in [
        args.evidence.resolve(),
        *args.evidence.resolve().parents,
    ]:
        parser.error("keep real-host evidence outside the repository")
    try:
        print(dump(run(args)))
    except Error as e:
        raise SystemExit(e.code)
