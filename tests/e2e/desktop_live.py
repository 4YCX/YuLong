"""Opt-in real Qt + two-host trial. GUI restarts in an independent process."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from yulong.core import check, dump
from yulong.db import DB
import workflow_lab as lab
import peer
from phase03 import begin, end, grant, nodes, segment, validate


def desktop(root, part):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gui"))
    from driver import Driver, W, wait_for, QTest, rss

    t = time.monotonic()
    app = W.QApplication(["YuLong"])
    check(app.platformName() in ("xcb", "wayland"), "REAL_DESKTOP_REQUIRED")
    calls = Path(os.environ["YL_CALLS"])
    before = calls.stat().st_size
    d = Driver(root)
    w = d.w
    db = DB(root)
    QTest.qWait(350)
    check(before == calls.stat().st_size, "IDLE_SSH")
    info = json.loads((root / "lab.json").read_text())
    spec = json.loads((root / "graph.json").read_text())
    stats = dict(
        platform=app.platformName(),
        idle_ssh=0,
        first_view_s=time.monotonic() - t,
        package=sys.modules["yulong"].__file__,
    )

    def mark(name):
        check(w.grab().save(str(root / (name + ".png"))), "SCREENSHOT")
        (root / (name + ".json")).write_text(dump(w.v))
        print(
            name,
            round(time.monotonic() - t, 1),
            [(n["key"], n["state"], n["step"]) for n in w.nodes],
            flush=True,
        )

    def compare():
        v = lab.cli(db, "view", "project", "--project", "demo", "--execution", w.fid)
        for k in ("runs", "flow", "resources", "checkpoints", "transfers", "attempts"):
            check(v[k] == w.v[k], "GUI_CLI_MISMATCH", key=k)
        return v

    def until(pred):
        wait_for(lambda: (not w.pending and pred()) or not w.timer.isActive(), 130)
        d.idle()
        check(pred(), "WATCH_STOPPED")
        d.action("stop")

    try:
        if part == "first":
            d.page(3)
            for r in w.v["resources"]:
                d.choose(w.resources, r["id"])
                d.action("capacity", True)
                check(r["capacity"] == 1, "BAD_CAPACITY")
            d.action("history", True)
            d.page(1)
            d.graph(spec)
            d.action("validate", True)
            d.action("plan", duplicate=True)
            check(len(w.nodes) == 4, "PLAN_FAILED")
            d.action("approve", True)
            d.action("start")
            d.action("watch")
            d.action("stop")
            check(
                not w.v["runs"] and nodes(w.flow)["PREPARE"]["state"] == "ready",
                "EARLY_DISPATCH",
            )
            d.gate("PREPARE")
            mark("ready")
            stats["first_dispatch_s"] = time.monotonic() - t
            d.click(w, "watch")
            check(not w.findChild(W.QPushButton, "watch").isEnabled(), "DOUBLE_CLICK")
            wait_for(
                lambda: db.rows("SELECT 1 FROM attempt WHERE finished_at IS NULL")
                or not w.pending
            )
            stats["competitor"] = lab.cli(
                db, "controller", "tick", "--execution", w.fid, error="CONTROLLER_BUSY"
            )["error"]
            d.idle()
            check(w.flow["busy"] == 2, "NOT_RUNNING")
            d.page(2)
            until(
                lambda: len(w.v["runs"]) == 2
                and all(
                    r["step"] and r["execution_state"] == "running" for r in w.v["runs"]
                )
            )
            check(w.runs.topLevelItemCount() == 2, "MISSING_LANE")
            compare()
            mark("parallel")
            stats.update(busy_rss_kib=rss())
            d.page(1)
            d.action("pause")
            check(w.flow["state"] == "paused" and w.flow["busy"] == 2, "PAUSE")
            stats.update(execution=w.fid, paused_s=time.monotonic() - t)
            mark("paused")
        else:
            last = json.loads((root / "paused.json").read_text())
            check(
                w.fid == last["flow"]["id"]
                and w.flow["busy"] == 2
                and w.flow["state"] == "paused"
                and not w.timer.isActive(),
                "RESTART",
            )
            compare()
            d.page(1)
            d.action("reconcile")
            check(
                any(
                    r["step"]
                    > next(x["step"] for x in last["runs"] if x["id"] == r["id"])
                    for r in w.v["runs"]
                ),
                "NO_PROGRESS_AFTER_CLOSE",
            )
            mark("reopened")
            fault = time.monotonic()
            os.environ["YULONG_ALLOWED_RESOURCES"] = "b"
            try:
                d.action("reconcile")
                d.page(2)
                r = next(
                    r
                    for r in w.v["runs"]
                    if r["resource_id"] == db.get("resource", "a")["id"]
                )
                d.choose(w.runs, r["id"])
                check(
                    r["observation"] == "unknown"
                    and "上次" in w.runs.currentItem().text(1)
                    and nodes(w.flow)["BASELINE"]["state"] == "uncertain",
                    "UNKNOWN_VIEW",
                )
                compare()
                mark("unknown")
            finally:
                os.environ.pop("YULONG_ALLOWED_RESOURCES", None)
            d.page(1)
            d.action("reconcile")
            stats["offline_test_s"] = time.monotonic() - fault
            d.action("continue")
            d.page(2)
            d.action("logs", True)
            d.page(1)
            d.action("watch")
            until(lambda: w.flow["busy"] == 0)
            segment(w.flow)
            mark("blocked")
            compare()
            stats["segment_s"] = time.monotonic() - t
            d.page(4)
            check(w.artifacts.topLevelItemCount() == 1, "MISSING_CHECKPOINT")
            auth = grant(db, info, Path(os.environ["YL_TRUST"]))
            try:

                def choose(dialog):
                    d.pick(dialog, "targetWorkspace", info["a"]["binding_id"])
                    d.enter(dialog, "peerConfig", auth["config"])

                d.action("migrate", True, choose)
                check(w.v["migrations"][-1]["status"] == "checked", "MIGRATION_CHECK")
                mark("planned")
                d.action("copy", True)
                check(w.v["migrations"][-1]["status"] == "ready", "NOT_READY")
                check(
                    len(w.v["runs"]) == 2 and w.transfers.topLevelItemCount() > 0,
                    "EARLY_RESUME",
                )
                mark("copied")
            finally:
                peer.revoke(db, auth)
            os.environ["YULONG_ALLOWED_RESOURCES"] = "a"
            lab.cli(db, "resource", "refresh", "b", error="RESOURCE_DENIED")
            d.action(
                "verify",
                True,
                lambda x: d.pick(x, "verifyAt", db.get("resource", "a")["id"]),
            )
            check("已完成" in w.notice.text(), "VERIFY_FAILED")
            d.action("resume", True)
            check(w.flow["busy"] == 1 and len(w.v["runs"]) == 2, "RESERVE_FAILED")
            d.page(2)
            stats["resume_s"] = time.monotonic() - t
            d.action("watch")
            until(lambda: w.flow["busy"] == 0)
            validate(compare())
            mark("recovered")
            d.page(1)
            d.gate("COMPARE")
            check(w.flow["state"] == "succeeded", "GATE_FAILED")
            mark("complete")
            d.page(5)
            d.action("handoff", True, button="dismiss")

            def preview(dialog):
                d.on_dialog(button="dismiss")

            d.action("taskExport", True, preview)
            check(w.events, "NO_ACTIVITY")
            stats.update(execution=w.fid, done_s=time.monotonic() - t)
            if d.shell:
                from review_run import review

                stats["review"] = review(d.shell, root)
    finally:
        stats.update(d.stats())
        (root / (part + ".json")).write_text(dump(stats))
        d.close()
        db.conn.close()


def main(args):
    db, info, spec, start, results = begin(args)
    os.environ["YL_TRUST"] = str(args.temporary_peer_keys)
    for part in ("first", "second"):
        p = subprocess.run([sys.executable, __file__, part, str(db.root)], timeout=360)
        check(p.returncode == 0, "GUI_TRIAL_INCOMPLETE")
        results[part] = json.loads((db.root / (part + ".json")).read_text())
    end(db, info, results["second"]["execution"], results, start)


if __name__ == "__main__":
    if sys.argv[1] in ("first", "second"):
        desktop(Path(sys.argv[2]), sys.argv[1])
    else:
        main(lab.options())
