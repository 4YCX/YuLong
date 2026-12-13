"""Shared, standalone workspace operations. Runs under the approved login UID."""

import json
import os
import subprocess
import hashlib
import platform
import shutil
import stat
from pathlib import Path

if __name__ != "__main__":
    from yulong.transport.worker import require, OPS


def root_of(q):
    root = Path(q["root"])
    require(
        root.is_absolute() and root.resolve() == root and root.is_dir(),
        "WORKSPACE_CONFLICT",
    )
    return root


def inside(root, name):
    p = root / name
    require(
        name
        and str(Path(name)) == name
        and not Path(name).is_absolute()
        and ".." not in Path(name).parts
        and p.resolve() == p
        and p != root,
        "UNSAFE_PATH",
    )
    return p


def bounded_file(path, n=65536, tail=False):
    require(path.is_file() and path.resolve() == path, "UNSAFE_PATH")
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        s = os.fstat(f.fileno())
        require(stat.S_ISREG(s.st_mode), "UNSAFE_PATH")
        if tail:
            f.seek(max(0, s.st_size - n))
        data = f.read(n + 1)
        require(len(data) <= n, "SUMMARY_TOO_LARGE")
        return data


def file_digest(path):
    return hashlib.sha256(bounded_file(path, 1048576)).hexdigest()


def git(root, *args):
    # Bounded response, no shell, no ambient repository override or Git hooks.
    env = {
        "PATH": os.defpath,
        "HOME": str(Path.home()),
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ALLOW_PROTOCOL": "file",
    }
    with subprocess.Popen(
        [
            "git",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.hooksPath=/dev/null",
            "-C",
            str(root),
            *args,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
    ) as p:
        import selectors
        import time

        data = bytearray()
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(p.stdout, selectors.EVENT_READ)
                deadline = time.monotonic() + 12
                while True:
                    require(
                        sel.select(max(0, deadline - time.monotonic())), "GIT_TIMEOUT"
                    )
                    chunk = os.read(p.stdout.fileno(), 8192)
                    if not chunk:
                        break
                    data.extend(chunk)
                    require(len(data) <= 65536, "GIT_OUTPUT_LIMIT")
            require(p.wait(timeout=3) == 0, "CODE_UNAVAILABLE")
            return bytes(data).decode(errors="replace").strip()
        finally:
            if p.poll() is None:
                p.kill()


def get_profile(q):
    root = root_of(q)
    repo = root / ".git"
    sha = dirty = None
    if repo.is_dir() and not repo.is_symlink():
        sha = git(root, "rev-parse", "--verify", "HEAD^{commit}")
        dirty = bool(
            git(
                root,
                "status",
                "--porcelain",
                "--untracked-files=normal",
                "--",
                ".",
                ":(exclude).yulong",
            )
        )
    manifest = {
        "git_commit": sha,
        "dirty": dirty,
        "writable": os.access(root, os.W_OK | os.X_OK),
        "free": shutil.disk_usage(root).free,
    }
    if q.get("config"):
        manifest["config_hash"] = file_digest(inside(root, q["config"]))
    if q.get("python"):
        code = """import json,sys,platform,importlib.metadata as im
def ver(name):
    try:return im.version(name)[:100]
    except im.PackageNotFoundError:return None
print(json.dumps(dict(version=platform.python_version(),implementation=platform.python_implementation(),packages={k:ver(k) for k in sys.argv[1:]})))"""
        try:
            r = subprocess.run(
                [q["python"], "-I", "-B", "-c", code, *q["packages"]],
                capture_output=True,
                timeout=12,
                cwd=root,
                env={"PATH": os.defpath, "CUDA_VISIBLE_DEVICES": ""},
            )
            require(r.returncode == 0 and len(r.stdout) < 16384, "ENV_INCOMPATIBLE")
            env = json.loads(r.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            raise RuntimeError("ENV_INCOMPATIBLE")
        manifest["environment"] = dict(
            **env, system=platform.system(), arch=platform.machine()
        )
    return manifest


def checkout(q):
    path = Path(q["root"])
    require(
        path.parent.resolve() == path.parent
        and path.parent.is_dir()
        and not os.path.lexists(path),
        "WORKSPACE_CONFLICT",
    )
    source = Path(q["source"])
    require(
        source.resolve() == source
        and (source / ".git").is_dir()
        and not (source / ".git").is_symlink(),
        "CODE_UNAVAILABLE",
    )
    require(
        git(source, "rev-parse", "--verify", q["commit"] + "^{commit}") == q["commit"],
        "CODE_UNAVAILABLE",
    )
    path.mkdir(mode=0o700)
    git(
        path.parent,
        "clone",
        "--no-local",
        "--no-checkout",
        "--",
        str(source),
        str(path),
    )
    git(path, "checkout", "--detach", q["commit"])
    require(git(path, "rev-parse", "HEAD") == q["commit"], "CODE_NOT_REPRODUCIBLE")
    return {"commit": q["commit"]}


OPS.update(workspace=get_profile, checkout=checkout)
