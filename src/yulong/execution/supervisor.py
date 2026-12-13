"""Per-run supervisor, transmitted as static source and never installed."""

import json
import os
import subprocess
import sys
import time
import signal
from pathlib import Path
from datetime import datetime, timezone


def birth(pid):
    return Path("/proc/" + str(pid) + "/stat").read_text().rsplit(")", 1)[1].split()[19]


def run(q):
    d = Path(q["directory"])
    marker = dict(
        id=q["id"], nonce=q["nonce"], pid=os.getpid(), birth=birth(os.getpid())
    )

    def publish(phase, **extra):
        data = dict(
            **marker,
            phase=phase,
            updated_at=datetime.now(timezone.utc).isoformat(),
            **extra,
        )
        tmp = d / "state.tmp"
        with tmp.open("x") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(d / "state.json")

    publish("starting")
    env = {
        "PATH": os.defpath,
        "HOME": str(d),
        "TMPDIR": str(d),
        "LANG": "C.UTF-8",
        "PYTHONNOUSERSITE": "1",
        "CUDA_VISIBLE_DEVICES": "",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "YULONG_RUN_DIR": str(d),
        "YULONG_RUN_ID": q["id"],
        "YULONG_EXPERIMENT_ID": q["experiment"],
        "YULONG_INPUTS": json.dumps(q["inputs"]),
    }
    try:
        with (d / "log").open("xb") as log:
            child = subprocess.Popen(
                q["argv"],
                env=env,
                cwd=q["root"],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
    except OSError:
        publish("failed", exit=127)
        return
    marker.update(
        child=child.pid,
        child_birth=birth(child.pid),
        process_started_at=datetime.now(timezone.utc).isoformat(),
    )
    publish("running")
    cancel = False
    while child.poll() is None:
        if (d / "cancel").is_file() and (d / "cancel").read_text() == q["nonce"]:
            if (
                os.getpgid(child.pid) == child.pid
                and birth(child.pid) == marker["child_birth"]
            ):
                cancel = True
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    if (
                        child.poll() is None
                        and birth(child.pid) == marker["child_birth"]
                    ):
                        os.killpg(child.pid, signal.SIGKILL)
                break
        time.sleep(0.1)
    rc = child.wait()
    publish("cancelled" if cancel else "succeeded" if rc == 0 else "failed", exit=rc)


if __name__ == "__main__":
    run(json.loads(sys.argv[1]))
