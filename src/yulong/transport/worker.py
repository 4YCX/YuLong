"""Standalone remote helper. Receives a single JSON argument, never shell input."""

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def require(ok, code):
    if not ok:
        raise RuntimeError(code)


def read(path):
    try:
        return Path(path).read_text()[:4096].strip()
    except OSError:
        return None


def identity():
    values = [platform.node(), read("/etc/machine-id"), platform.machine(), os.getuid()]
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def profile(q):
    home = Path.home()
    disk = shutil.disk_usage(home)
    gpu = {"status": "unavailable", "exit": None}
    if shutil.which("nvidia-smi"):
        try:
            p = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.total,driver_version,utilization.gpu,memory.used,temperature.gpu",
                    "--format=csv,noheader",
                ],
                capture_output=True,
                timeout=6,
            )
            gpu = {
                "status": "ok" if not p.returncode else "failed",
                "exit": p.returncode,
                "snapshot": p.stdout[:4096].decode(errors="replace").splitlines(),
            }
        except (OSError, subprocess.TimeoutExpired):
            gpu["status"] = "probe_error"
    mem = read("/proc/meminfo") or ""
    return dict(
        identity=identity(),
        system=platform.system(),
        os_release=(read("/etc/os-release") or "").splitlines()[:4],
        kernel=platform.release(),
        arch=platform.machine(),
        user=__import__("getpass").getuser(),
        home=str(home),
        cwd=os.getcwd(),
        cpu_count=os.cpu_count(),
        memory_bytes=next(
            (
                int(s.split()[1]) * 1024
                for s in mem.splitlines()
                if s.startswith("MemTotal:")
            ),
            None,
        ),
        disk_total_bytes=disk.total,
        disk_free_bytes=disk.free,
        python=platform.python_version(),
        executable=sys.executable,
        tools={
            name: bool(shutil.which(name))
            for name in ["git", "ssh", "rsync", "sha256sum", "python3", "ssh-keygen"]
        },
        pid1=read("/proc/1/comm"),
        docker_hint=Path("/.dockerenv").exists(),
        gpu=dict(
            gpu,
            source="nvidia-smi",
            fields=[
                "model",
                "memory_total",
                "driver",
                "utilization",
                "memory_used",
                "temperature",
            ],
            observed_at=__import__("time").time(),
        ),
        network={"ssh_inbound": True, "peer": "unknown"},
        test_write="unknown",
        exit=0,
    )


OPS = {"profile": profile, "identity": lambda q: {"identity": identity()}}


def main():
    os.umask(0o077)
    try:
        q = json.loads(sys.argv[1])
        if q.get("expected"):
            require(q["expected"] == identity(), "HOST_IDENTITY_MISMATCH")
        result = OPS[q["op"]](q)
        if result is not None:
            print(json.dumps(result))
    except (
        RuntimeError,
        OSError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
    ) as e:
        code = str(e) if isinstance(e, RuntimeError) else "REMOTE_COMMAND_FAILED"
        if isinstance(e, FileNotFoundError):
            code = "MISSING"
        if isinstance(e, FileExistsError):
            code = "TARGET_CONFLICT"
        if isinstance(e, OSError) and e.errno == 28:
            code = "INSUFFICIENT_SPACE"
        print("YULONG_ERROR " + code, file=sys.stderr)
        sys.exit(42)
