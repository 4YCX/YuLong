"""Run-scoped launcher and bounded reads."""

import json
import sys
import subprocess
import time
from uuid import UUID
from pathlib import Path

if __name__ != "__main__":
    from yulong.transport.worker import require, OPS
    from yulong.workspace.remote import root_of, inside, bounded_file, git


def run_dir(q):
    return inside(root_of(q), ".yulong/runs/" + str(UUID(q["id"])))


def managed(q):
    d = run_dir(q)
    if q["action"] == "launch":
        script = inside(root_of(q), q["argv"][3])
        require(
            script.is_file()
            and git(root_of(q), "ls-files", "--error-unmatch", "--", script.name)
            == script.name,
            "CODE_NOT_REPRODUCIBLE",
        )
        try:
            d.mkdir(mode=0o700, parents=True)
        except FileExistsError:
            raise RuntimeError("RUN_ALREADY_STARTED")
        q["directory"] = str(d)
        runner = q.pop("supervisor")
        subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", runner, json.dumps(q)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
            cwd=d,
        )
        for _ in range(50):
            if (d / "state.json").exists():
                break
            time.sleep(0.025)
    require((d / "state.json").is_file(), "RUN_STATE_UNKNOWN")
    data = json.loads(bounded_file(d / "state.json", 4096))
    require(
        data.get("nonce") == q["nonce"] and data.get("id") == q["id"],
        "RUN_IDENTITY_MISMATCH",
    )
    if q["action"] == "logs":
        lines = (
            bounded_file(d / "log", 32768, True).decode(errors="replace").splitlines()
        )
        return {
            "lines": lines[-q["tail"] :],
            "truncated": len(lines) > q["tail"] or (d / "log").stat().st_size > 32768,
        }
    if q["action"] == "manifest":
        return json.loads(bounded_file(d / "manifest.json", 32768))
    if data["phase"] in ("starting", "running"):
        try:
            stat = (
                Path("/proc/" + str(int(data["pid"])) + "/stat")
                .read_text()
                .rsplit(")", 1)[1]
                .split()
            )
            require(stat[19] == data["birth"] and stat[0] != "Z", "RUN_STATE_UNKNOWN")
        except OSError:
            raise RuntimeError("RUN_STATE_UNKNOWN")
        if q["action"] == "cancel" and not (d / "cancel").exists():
            with (d / "cancel").open("x") as f:
                f.write(q["nonce"])
    if (d / "progress.jsonl").is_file():
        for line in reversed(
            bounded_file(d / "progress.jsonl", 32768, True).splitlines()
        ):
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict) and type(item.get("step")) is int:
                data["step"] = item["step"]
                break
    if data["phase"] == "succeeded" and (d / "result.json").is_file():
        data["result"] = json.loads(bounded_file(d / "result.json", 8192))
    data["manifest"] = (d / "manifest.json").is_file()
    return data


OPS["managed"] = managed
