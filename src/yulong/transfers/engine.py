"""Transfer planner, copy backends and crash reconciliation."""

import fcntl
import sqlite3
import subprocess
import time
import threading
from yulong.db import DB
from pathlib import Path
from contextlib import contextmanager
from yulong import artifacts, resources, transport
from yulong.core import Error, check, now, uid, remote_path

REMOTE = artifacts.REMOTE + "\n" + Path(__file__).with_name("remote.py").read_text()


def peer(db, rid, config, q):
    r, ep = resources.active(db, rid)
    q = dict(q, expected=r["identity_evidence"])
    return [
        "ssh",
        *transport.OPTIONS,
        "-oControlPath=none",
        *(["-F", remote_path(config)] if config else []),
        "-p",
        str(ep["port"]),
        "-l",
        ep["username"],
        ep["host"],
        transport.command(q, REMOTE if q["op"] == "receive" else ""),
    ]


def probe(db, source, target, config):
    argv = peer(db, target, config, {"op": "identity"})
    result = resources.call(db, source, "probe", REMOTE, peer=argv)
    check(result.get("reason") != "HOST_IDENTITY_MISMATCH", "HOST_IDENTITY_MISMATCH")
    if result["ok"]:
        check(
            result.get("identity") == db.get("resource", target)["identity_evidence"],
            "HOST_IDENTITY_MISMATCH",
        )
    return result


def fields(t):
    return dict(path=t["target_path"], id=t.get("id"), attempt=t.get("attempt"))


def target(db, t, op="target", **params):
    return resources.call(
        db, t["target_resource_id"], op, REMOTE, timeout=900, **fields(t), **params
    )


def agrees(artifact, m):
    return (
        m
        and m["size"] == artifact["size_bytes"]
        and m["sha256"] == artifact["sha256"]
        and bool(artifact["sha256"])
    )


def plan(
    db,
    aid,
    source,
    dest,
    path,
    mode="auto",
    allow_relay=False,
    config=None,
    source_path=None,
):
    src, _ = resources.active(db, source)
    dst, _ = resources.active(db, dest)
    check(src["id"] != dst["id"], "SAME_RESOURCE")
    loc = artifacts.location(db, aid, src["id"], source_path)
    check(
        loc["verification_level"] != "unknown"
        or loc["observed_size_bytes"] is not None,
        "SOURCE_UNVERIFIED",
    )
    loc = artifacts.verify(db, loc)
    a = db.get("artifact", aid)
    t = dict(
        artifact_id=aid,
        source_location_id=loc["id"],
        target_resource_id=dst["id"],
        target_path=remote_path(path),
        bytes_total=a["size_bytes"],
        peer_config=config,
    )
    info = target(db, t)
    route = None
    if info["target"]:
        check(agrees(a, info["target"]), "TARGET_CONFLICT")
        mode = "reuse"
    else:
        check(info["free"] >= a["size_bytes"], "INSUFFICIENT_SPACE")
        if mode != "relay":
            try:
                route = probe(db, src["id"], dst["id"], config)
            except Error as e:
                if e.code == "HOST_IDENTITY_MISMATCH":
                    raise
                route = {"ok": False, "reason": e.code}
            if route["ok"]:
                mode = "direct"
            else:
                check(
                    mode == "auto" and allow_relay,
                    "NO_DIRECT_ROUTE",
                    reason=route.get("reason"),
                )
                mode = "relay"
    try:
        with db.tx():
            row = db.add("transfer", **t, mode=mode, status="planned", updated_at=now())
            db.event(
                "transfer",
                row["id"],
                "route",
                mode=mode,
                reason=route and route.get("reason"),
            )
    except sqlite3.IntegrityError:
        raise Error("TARGET_BUSY") from None
    return dict(
        **row,
        source_path=loc["remote_path"],
        resumable=False,
        local_stream=mode == "relay",
        free_bytes=info["free"],
        route=route,
    )


def relay(db, src, dst, send, receive):
    # The OS pipe is the only local data buffer. No payload is read into Python.
    def command(rid, q):
        r, ep = resources.active(db, rid)
        return transport.argv(ep, dict(q, expected=r["identity_evidence"]), REMOTE)

    source = command(src, send)
    sink = command(dst, receive)
    with subprocess.Popen(
        source,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as left:
        right = None
        try:
            right = subprocess.Popen(
                sink,
                stdin=left.stdout,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            left.stdout.close()
            rc1 = left.wait(timeout=3600)
            rc2 = right.wait(timeout=120)
            check(
                rc1 == rc2 == 0, "RELAY_COPY_FAILED", source_exit=rc1, target_exit=rc2
            )
        except subprocess.TimeoutExpired:
            raise Error("SSH_TIMEOUT") from None
        finally:
            for proc in (left, right):
                if proc and proc.poll() is None:
                    proc.kill()
                if proc:
                    proc.wait()


@contextmanager
def progress(db, t):
    """Sample the receiver, never infer confirmed data from bytes sent."""
    stop = threading.Event()

    def sample():
        start = time.monotonic()
        while not stop.wait(2):
            try:
                local = DB(db.root)
                try:
                    n = resources.call(
                        local,
                        t["target_resource_id"],
                        "progress",
                        REMOTE,
                        timeout=10,
                        **fields(t),
                    )["size"]
                    if n is not None and not stop.is_set():
                        with local.tx():
                            current = local.get("transfer", t["id"])
                            if (
                                current["status"] != "running"
                                or current["attempt"] != t["attempt"]
                            ):
                                return
                            local.event(
                                "transfer",
                                t["id"],
                                "progress",
                                bytes_observed=n,
                                bytes_per_second=round(n / (time.monotonic() - start)),
                            )
                finally:
                    local.conn.close()
            except (Error, OSError, sqlite3.Error):
                return

    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=1)


def copy(db, t, loc, limit):
    src, dst = loc["resource_id"], t["target_resource_id"]
    receive = dict(op="receive", size=t["bytes_total"], **fields(t))
    send = dict(
        path=loc["remote_path"],
        size=t["bytes_total"],
        mtime=loc["mtime_ns"],
        limit=limit,
    )
    if t["mode"] == "relay":
        relay(db, src, dst, dict(op="send", **send), receive)
    else:
        argv = peer(db, dst, t["peer_config"], receive)
        result = resources.call(
            db, src, "direct", REMOTE, timeout=3600, peer=argv, **send
        )
        check(result.get("received") == t["bytes_total"], "DIRECT_COPY_FAILED")


@contextmanager
def lock(db, tid):
    with (db.root / (tid + ".lock")).open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Error("TRANSFER_BUSY") from None
        yield


def update(db, t, status, **params):
    with db.tx():
        return db.change("transfer", t["id"], status=status, updated_at=now(), **params)


def commit(db, t, m, elapsed):
    check(agrees(db.get("artifact", t["artifact_id"]), m), "CHECKSUM_MISMATCH")
    with db.tx():
        loc = artifacts.place(
            db, t["artifact_id"], t["target_resource_id"], t["target_path"], m
        )
        return db.change(
            "transfer",
            t["id"],
            status="completed",
            bytes_confirmed=t["bytes_total"],
            target_location_id=loc["id"],
            updated_at=now(),
            elapsed_ms=elapsed,
            error_code=None,
        )


def run(db, tid, action, limit=None):
    row = db.get("transfer", tid)
    check(action != "resume", "RESUME_UNSUPPORTED", retry=True)
    check(limit is None or limit > 0)
    with lock(db, row["id"]):
        t = db.get("transfer", tid)
        if t["status"] == "completed":
            return t
        check(t["status"] != "cancelled", "TRANSFER_CANCELLED")
        if action == "start":
            check(t["status"] == "planned", "RETRY_REQUIRED")
        if action == "retry":
            check(
                t["status"] in ("interrupted", "failed", "running", "verifying"),
                "NOT_RETRYABLE",
            )
        if t["status"] == "failed":
            try:
                t = update(db, t, "interrupted")
            except sqlite3.IntegrityError:
                raise Error("TARGET_BUSY") from None
        a = db.get("artifact", t["artifact_id"])
        begin = time.monotonic()

        def elapsed():
            return round((time.monotonic() - begin) * 1000)

        try:
            info = target(db, t)
            check(not info.get("busy"), "REMOTE_BUSY")
            if info["target"]:
                check(agrees(a, info["target"]), "TARGET_CONFLICT")
                if info["partial"] is not None:
                    target(db, t, "discard")
                return commit(db, t, info["target"], elapsed())
            if action == "cancel":
                if info["partial"] is not None:
                    target(db, t, "discard")
                return update(db, t, "cancelled", error_code=None)
            if action == "reconcile":
                return update(
                    db,
                    t,
                    "interrupted",
                    error_code="TRANSFER_INTERRUPTED",
                    bytes_confirmed=info["partial"],
                )
            check(t["mode"] != "reuse", "TARGET_CHANGED")
            loc = artifacts.verify(db, db.get("location", t["source_location_id"]))
            if info["partial"] is not None:
                target(db, t, "discard")
            check(target(db, t)["free"] >= t["bytes_total"], "INSUFFICIENT_SPACE")
            t = update(
                db,
                t,
                "running",
                started_at=now(),
                error_code=None,
                attempt=uid(),
                bytes_confirmed=None,
            )
            with progress(db, t):
                copy(db, t, loc, limit)
            t = update(db, t, "verifying")
            fresh = artifacts.verify(db, loc)
            check(fresh["mtime_ns"] == loc["mtime_ns"], "SOURCE_CHANGED")
            target(db, t, "publish", sha256=a["sha256"], size=t["bytes_total"])
            m = target(db, t)["target"]
            ms = elapsed()
            with db.tx():
                db.event(
                    "transfer",
                    tid,
                    "verified",
                    elapsed_ms=ms,
                    bytes_per_second=round(t["bytes_total"] * 1000 / ms)
                    if ms
                    else None,
                )
            return commit(db, t, m, ms)
        except (Error, KeyboardInterrupt, OSError, sqlite3.Error) as e:
            code = e.code if isinstance(e, Error) else "TRANSFER_INTERRUPTED"
            state = (
                "interrupted"
                if code
                in (
                    "REMOTE_BUSY",
                    "SSH_TIMEOUT",
                    "SSH_UNREACHABLE",
                    "TRANSFER_INTERRUPTED",
                    "RELAY_COPY_FAILED",
                    "DIRECT_COPY_FAILED",
                )
                else "failed"
            )
            update(db, t, state, error_code=code, elapsed_ms=elapsed())
            raise Error(
                code, transfer_id=tid, **(e.info if isinstance(e, Error) else {})
            ) from None
