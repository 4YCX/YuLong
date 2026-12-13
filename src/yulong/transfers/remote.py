"""Remote transfer operations. Publication is a separate, controller-only call."""

import fcntl
import hashlib
import select
from uuid import uuid4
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


def capabilities(q):
    with parent(q["path"]) as (fd, _):
        first = ".yulong-probe-" + str(uuid4())
        second = first + ".link"
        own = {}
        feature = "CREATE"
        try:
            with os.fdopen(
                os.open(first, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600, dir_fd=fd),
                "r+b",
            ) as f:
                own[first] = os.fstat(f.fileno())
                feature = "FLOCK"
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                feature = "XATTR"
                os.setxattr(f.fileno(), "user.yulong.attempt", b"probe")
                require(
                    os.getxattr(f.fileno(), "user.yulong.attempt") == b"probe",
                    "XATTR_UNAVAILABLE",
                )
                feature = "HARDLINK"
                os.link(
                    first, second, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False
                )
                own[second] = own[first]
                feature = "FSYNC"
                os.fsync(f.fileno())
                os.fsync(fd)
        except OSError:
            raise RuntimeError(feature + "_UNAVAILABLE")
        finally:
            for name, s in own.items():
                if os.path.samestat(s, os.stat(name, dir_fd=fd, follow_symlinks=False)):
                    os.unlink(name, dir_fd=fd)
        return {"flock": True, "xattr": True, "hardlink": True, "fsync": True}


def hash_prefix(f, n):
    h = hashlib.sha256()
    while n:
        data = f.read(min(BLOCK, n))
        require(data, "RESUME_PREFIX_MISMATCH")
        h.update(data)
        n -= len(data)
    return h.hexdigest()


def source_prefix(q):
    with parent(q["path"]) as (fd, name), regular(fd, name) as (f, s):
        require(0 < q["offset"] <= s.st_size, "RESUME_OFFSET_INVALID")
        return {"hash": hash_prefix(f, q["offset"])}


def owned(f, q):
    try:
        owner = os.getxattr(f.fileno(), "user.yulong.attempt")
    except OSError:
        raise RuntimeError("PARTIAL_UNOWNED")
    require(owner == q["attempt"].encode(), "PARTIAL_UNOWNED")


def receive(q):
    offset = q.get("offset", 0)
    require(type(offset) is int and 0 <= offset <= q["size"], "INVALID_SIZE")
    with parent(q["path"]) as (fd, name):
        temp = partial(q)
        flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
        if not offset:
            flags |= os.O_CREAT | os.O_EXCL
        with os.fdopen(os.open(temp, flags, 0o600, dir_fd=fd), "r+b", buffering=0) as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("REMOTE_BUSY")
            st = os.fstat(f.fileno())
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "PARTIAL_UNOWNED")
            if offset:
                owned(f, q)
                require(
                    st.st_size == offset and hash_prefix(f, offset) == q["prefix_hash"],
                    "RESUME_PREFIX_MISMATCH",
                )
                require(
                    os.fstat(f.fileno()).st_size == offset, "RESUME_PREFIX_MISMATCH"
                )
            else:
                os.setxattr(f.fileno(), "user.yulong.attempt", q["attempt"].encode())
            remaining = q["size"] - offset
            storage = os.fstatvfs(fd)
            require(
                storage.f_bavail * storage.f_frsize >= remaining, "INSUFFICIENT_SPACE"
            )
            while True:
                require(
                    select.select([0], [], [], q.get("idle", 120))[0], "TRANSFER_IDLE"
                )
                data = os.read(0, min(BLOCK, remaining or 1))
                if not remaining:
                    require(not data, "SOURCE_CHANGED")
                    break
                require(data, "TRANSFER_INTERRUPTED")
                require(f.write(data) == len(data), "SHORT_WRITE")
                remaining -= len(data)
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
            if q["op"] == "prefix":
                require(s.st_nlink == 1, "PARTIAL_UNOWNED")
                require(0 < s.st_size <= q["size"], "RESUME_OFFSET_INVALID")
                return {"offset": s.st_size, "hash": hash_prefix(f, s.st_size)}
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
        f.seek(q.get("offset", 0))
        sent = 0
        os.set_blocking(out.fileno(), False)
        for block in iter(lambda: f.read(BLOCK), b""):
            data = memoryview(block)
            while data:
                require(
                    select.select([], [out.fileno()], [], q.get("idle", 120))[1],
                    "TRANSFER_IDLE",
                )
                n = os.write(out.fileno(), data)
                sent += n
                data = data[n:]
            if q.get("limit"):
                time.sleep(len(block) / (q["limit"] * 1024))
        out.flush()
        return sent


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
            sent = stream(q, p.stdin)
            p.stdin.close()
            require(p.wait(timeout=90) == 0, "DIRECT_COPY_FAILED")
            return dict(json.loads(p.stdout.read(2048)), sent=sent)
        finally:
            if p.poll() is None:
                p.kill()


OPS.update(
    progress=sample,
    capabilities=capabilities,
    prefix=finish,
    source_prefix=source_prefix,
    target=inspect_target,
    receive=receive,
    publish=finish,
    discard=finish,
    send=send,
    probe=direct,
    direct=direct,
)
