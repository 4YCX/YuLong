"""Remote regular-file helpers. Included in the worker command over SSH."""

import os
import hashlib
import stat
from contextlib import contextmanager
from pathlib import Path

if __name__ != "__main__":
    from yulong.transport.worker import require, OPS


@contextmanager
def parent(path):
    parts = Path(path).parts
    require(len(parts) > 1 and parts[0] == "/" and ".." not in parts, "INVALID_PATH")
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts[1:-1]:
            try:
                new = os.open(
                    part, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=fd
                )
            except NotADirectoryError:
                raise RuntimeError("UNSAFE_PATH")
            os.close(fd)
            fd = new
        yield fd, parts[-1]
    finally:
        os.close(fd)


def signature(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


@contextmanager
def regular(fd, name):
    s = os.stat(name, dir_fd=fd, follow_symlinks=False)
    require(stat.S_ISREG(s.st_mode), "UNSAFE_PATH")
    with os.fdopen(
        os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb"
    ) as f:
        require(signature(os.fstat(f.fileno())) == signature(s), "SOURCE_CHANGED")
        yield f, s
        require(
            signature(os.stat(name, dir_fd=fd, follow_symlinks=False)) == signature(s),
            "SOURCE_CHANGED",
        )


def metadata(fd, name, full):
    with regular(fd, name) as (f, s):
        digest = None
        if full:
            h = hashlib.sha256()
            for block in iter(lambda: f.read(262144), b""):
                h.update(block)
            digest = h.hexdigest()
        return dict(size=s.st_size, mtime=s.st_mtime_ns, sha256=digest)


def observe(q):
    with parent(q["path"]) as (fd, name):
        return metadata(fd, name, q["full"])


OPS["observe"] = observe
