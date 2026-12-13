"""Remote transfer operations. Publication is a separate, controller-only call."""

import fcntl
import time
import os
import stat
import subprocess
import sys
import json
from uuid import UUID

if __name__ != "__main__":
    from yulong.artifacts.remote import metadata, parent, regular
    from yulong.transport.worker import require, OPS

BLOCK = 256 * 1024


def partial(q):
    return ".yulong-" + str(UUID(q["id"])) + "-" + str(UUID(q["attempt"])) + ".partial"


def sample(q):
    with parent(q["path"]) as (fd, _):
        try:
            s = os.stat(partial(q), dir_fd=fd, follow_symlinks=False)
            return {"size": s.st_size if stat.S_ISREG(s.st_mode) else None}
        except FileNotFoundError:
            return {"size": None}


def inspect_target(q):
    with parent(q["path"]) as (fd, name):
        space = os.fstatvfs(fd)
        result = {
            "free": space.f_bavail * space.f_frsize,
            "target": None,
            "partial": None,
        }
        require(os.access(".", os.W_OK | os.X_OK, dir_fd=fd), "TARGET_PERMISSION")
        try:
            result["target"] = metadata(fd, name, True)
        except FileNotFoundError:
            pass
        if q.get("attempt"):
            temp = partial(q)
            try:
                s = os.stat(temp, dir_fd=fd, follow_symlinks=False)
                require(stat.S_ISREG(s.st_mode), "UNSAFE_PATH")
                result["partial"] = s.st_size
                with os.fdopen(
                    os.open(
                        temp, os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDONLY, dir_fd=fd
                    ),
                    "rb",
                ) as f:
                    try:
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        result["busy"] = True
            except FileNotFoundError:
                pass
        return result


def receive(q):
    require(0 <= q["size"], "INVALID_SIZE")
    with parent(q["path"]) as (fd, name):
        temp = partial(q)
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
        with os.fdopen(os.open(temp, flags, 0o600, dir_fd=fd), "wb", buffering=0) as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                os.setxattr(f.fileno(), "user.yulong.attempt", q["attempt"].encode())
            except OSError:
                if os.path.samestat(
                    os.fstat(f.fileno()),
                    os.stat(temp, dir_fd=fd, follow_symlinks=False),
                ):
                    os.unlink(temp, dir_fd=fd)
                raise RuntimeError("XATTR_UNAVAILABLE")
            remaining = q["size"]
            while remaining:
                data = sys.stdin.buffer.read(min(BLOCK, remaining))
                require(data, "TRANSFER_INTERRUPTED")
                require(f.write(data) == len(data), "SHORT_WRITE")
                remaining -= len(data)
            require(not sys.stdin.buffer.read(1), "SOURCE_CHANGED")
            os.fsync(f.fileno())
    return {"received": q["size"]}


def finish(q):
    with parent(q["path"]) as (fd, name):
        temp = partial(q)
        with os.fdopen(
            os.open(temp, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd), "rb"
        ) as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("REMOTE_BUSY")
            s = os.fstat(f.fileno())
            require(
                stat.S_ISREG(s.st_mode)
                and os.getxattr(f.fileno(), "user.yulong.attempt")
                == q["attempt"].encode(),
                "PARTIAL_UNOWNED",
            )
            require(
                os.path.samestat(s, os.stat(temp, dir_fd=fd, follow_symlinks=False)),
                "PARTIAL_UNOWNED",
            )
            if q["op"] == "publish":
                m = metadata(fd, temp, True)
                require(
                    m["size"] == q["size"] and m["sha256"] == q["sha256"],
                    "CHECKSUM_MISMATCH",
                )
                os.link(temp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                os.fsync(fd)
            os.unlink(temp, dir_fd=fd)
            os.fsync(fd)
    return {"done": True}


def stream(q, out):
    with parent(q["path"]) as (fd, name), regular(fd, name) as (f, s):
        require(
            s.st_size == q["size"] and s.st_mtime_ns == q["mtime"], "SOURCE_CHANGED"
        )
        for block in iter(lambda: f.read(BLOCK), b""):
            out.write(block)
            if q.get("limit"):
                time.sleep(len(block) / (q["limit"] * 1024))
        out.flush()


def send(q):
    stream(q, sys.stdout.buffer)


def direct(q):
    if q["op"] == "probe":
        p = subprocess.run(
            q["peer"], stdin=subprocess.DEVNULL, capture_output=True, timeout=15
        )
        if p.returncode:
            if (
                b"HOST_IDENTITY_MISMATCH" in p.stderr
                or b"IDENTIFICATION HAS CHANGED" in p.stderr
            ):
                return {"ok": False, "reason": "HOST_IDENTITY_MISMATCH"}
            return {
                "ok": False,
                "reason": "AUTH_REQUIRED"
                if b"Permission denied" in p.stderr
                else "HOST_KEY"
                if b"Host key" in p.stderr
                else "SSH_UNREACHABLE",
            }
        result = json.loads(p.stdout)
        return {"ok": True, "identity": result["identity"]}
    with subprocess.Popen(
        q["peer"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as p:
        try:
            stream(q, p.stdin)
            p.stdin.close()
            require(p.wait(timeout=90) == 0, "DIRECT_COPY_FAILED")
            return json.loads(p.stdout.read(2048))
        finally:
            if p.poll() is None:
                p.kill()


OPS.update(
    progress=sample,
    target=inspect_target,
    receive=receive,
    publish=finish,
    discard=finish,
    send=send,
    probe=direct,
    direct=direct,
)
