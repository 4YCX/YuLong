"""Fault injection on an isolated, explicitly authorized 64 MiB transfer."""

import time
import json
import os
from unittest.mock import patch
from yulong import artifacts, resources
from yulong.core import Error, check
from yulong.transfers import engine
from fixture import fixture
import peer

FLIP = r"""
def flip(q):
    with parent(q["path"]) as (fd,_):
        with os.fdopen(os.open(partial(q),os.O_NOFOLLOW|os.O_RDWR,dir_fd=fd),"r+b") as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            owned(f,q)
            b=f.read(1)
            f.seek(0)
            f.write(bytes([b[0]^1]))
            os.fsync(f.fileno())
    return {"flipped":True}
OPS["flip"]=flip
"""


def interrupted(db, tid):
    # Close the real sender's stdin to the peer after exactly 64 blocks.
    text = engine.REMOTE
    marker = '            if q.get("limit"):'
    check(text.count(marker) == 1, "FAULT_SETUP")
    with patch.object(
        engine,
        "REMOTE",
        text.replace(marker, "            if sent==16777216:break\n" + marker),
    ):
        try:
            engine.run(db, tid, "start")
        except Error as e:
            check(e.code == "DIRECT_COPY_FAILED", e.code)
        else:
            raise Error("FAULT_NOT_TRIGGERED")
    r = db.get("transfer", tid)
    info = engine.target(db, r)
    check(
        not info["target"] and not info.get("busy") and info["partial"] == 16777216,
        "EXPECTED_PARTIAL",
    )
    return r


def run(db, info, known):
    session = info["session"]
    name = "recovery.pt"

    def file(h, action):
        return fixture(db, session, h, action, name, 64)

    file("a", "generate")
    a = artifacts.register(db, "demo", "a", info["dirs"]["a"] + "/" + name, full=True)
    auth = peer.authorize(db, session, "a", "b", known)
    try:
        desktop = os.getenv("YL_DESKTOP4") == "1"
        if desktop:
            from yulong.product import command

            pid = db.get("project", "demo")["id"]
            env = command(
                db,
                "environment",
                project_id=pid,
                resource_id=db.get("resource", "b")["id"],
                name="Receiver",
                workdir=info["dirs"]["b"],
            )
            plan = command(
                db,
                "plan_transfer",
                project_id=pid,
                location_id=a["locations"][0]["id"],
                target_environment_id=env["id"],
                rel=name,
                config=auth["config"],
                confirm=True,
            )
        else:
            plan = engine.plan(
                db,
                a["id"],
                "a",
                "b",
                info["dirs"]["b"] + "/" + name,
                "direct",
                config=auth["config"],
            )
        tid = plan["id"]
        start = time.monotonic()
        r = interrupted(db, tid)
        first_ms = round((time.monotonic() - start) * 1000)

        def flip():
            resources.call(db, "b", "flip", engine.REMOTE + FLIP, **engine.fields(r))

        flip()
        try:
            engine.run(db, tid, "resume")
        except Error as e:
            check(e.code == "RESUME_PREFIX_MISMATCH", e.code)
        else:
            raise Error("CORRUPTION_NOT_DETECTED")
        flip()
        if desktop:
            for action in ("reconcile", "resume"):
                current = command(db, "review_transfer", project_id=pid, id=tid)
                t = command(
                    db,
                    "run_transfer",
                    project_id=pid,
                    id=tid,
                    digest=current["digest"],
                    action=action,
                    confirm=True,
                )
        else:
            engine.run(db, tid, "reconcile")
            t = engine.run(db, tid, "resume")
        check(
            t["verified_prefix_bytes"] == 16777216
            and t["bytes_sent_this_attempt"] == 50331648
            and t["status"] == "completed",
            "RESUME_FAILED",
        )
        check(engine.run(db, tid, "resume") == t, "NOT_IDEMPOTENT")
        d = file("a", "digest")
        check(
            d == file("b", "digest") and d["sha256"] == a["sha256"], "CHECKSUM_MISMATCH"
        )
        metrics = {
            k: t[k]
            for k in (
                "mode",
                "attempt_number",
                "verified_prefix_bytes",
                "bytes_sent_this_attempt",
                "bytes_total",
                "elapsed_ms",
            )
        }
        metrics.update(
            sha256=d["sha256"],
            first_ms=first_ms,
            corrupt_prefix="RESUME_PREFIX_MISMATCH",
        )
        (db.root / "offset.json").write_text(json.dumps(metrics))
    finally:
        peer.revoke(db, auth)
    for h in "ab":
        file(h, "delete")
        loc = artifacts.location(db, a["id"], db.get("resource", h)["id"])
        try:
            artifacts.verify(db, loc)
        except Error as e:
            check(e.code == "MISSING", e.code)
    return metrics
