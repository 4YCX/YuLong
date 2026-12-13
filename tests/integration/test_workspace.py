import json
import subprocess
import os
from concurrent.futures import ThreadPoolExecutor
from yulong import artifacts


def test_parallel_handoff(lab, tmp_path):
    def cli(*args):
        return json.loads(
            subprocess.check_output(
                ["yulong", "--state-dir", tmp_path, *args, "--json"]
            )
        )

    def run(h):
        task = cli("task", "add", "--project", "demo", "--title", "check " + h)
        r = cli(
            "run", "add", "--task", task["id"], "--resource", h, "--agent", "tester"
        )
        return cli(
            "run",
            "update",
            r["id"],
            "--progress",
            "75" if h == "a" else "15",
            "--evidence",
            "/private/path",
        )

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(run, "ab")
    assert a["task_id"] != b["task_id"] and a["resource_id"] != b["resource_id"]
    path = tmp_path / "private.bin"
    path.write_bytes(os.urandom(2048))
    art = artifacts.register(lab, "demo", "a", str(path), full=True, run=a["id"])
    report = cli("status", "--project", "demo")
    assert sorted(r["progress"] for r in report["runs"]) == [15, 75]
    export = cli("handoff", "export", "--project", "demo", "--task", a["task_id"])
    assert len(export["runs"]) == 1 and export["runs"][0]["id"] == a["id"]
    assert export["verified_locations"][0]["artifact_id"] == art["id"]
    assert "private" not in json.dumps(export["runs"] + export["verified_locations"])
    assert "example.invalid" not in json.dumps(export)
    assert b["id"] not in json.dumps(export)
