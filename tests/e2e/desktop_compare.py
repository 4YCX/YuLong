"""Single-window benchmark. For recovery faults and restart see desktop_live."""

from pathlib import Path
import os
import sys
import time
from unittest.mock import patch

from measure import Measure
import peer
from phase03 import begin, end, grant, nodes, segment, validate
from yulong.core import check, dump
import workflow_lab as lab


def run(args):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gui"))
    from driver import Driver, W, wait_for, rss, QTest, Window

    db, info, spec, start, result = begin(args)
    app = W.QApplication(["YuLong"])
    check(app.platformName() in ("xcb", "wayland"), "REAL_DESKTOP_REQUIRED")
    calls = []
    invoke = Window.call

    def observe(window, argv, *pos, **kw):
        calls.append([time.monotonic(), *argv[:2]])
        return invoke(window, argv, *pos, **kw)

    with patch.object(Window, "call", observe):
        d = Driver(db.root)
        w = d.w

        def until(ok):
            wait_for(lambda: not w.pending and (ok() or not w.timer.isActive()), 150)
            check(ok(), "WATCH_STOPPED")

        def capture(name):
            check(w.grab().save(str(db.root / (name + ".png"))), "SCREENSHOT")
            (db.root / (name + ".json")).write_text(dump(w.v))

        try:
            QTest.qWait(400)
            check(
                Path(os.environ["YL_CALLS"]).stat().st_size == result["ssh_setup"],
                "IDLE_SSH",
            )
            d.page(3)
            for resource in w.v["resources"]:
                d.choose(w.resources, resource["id"])
                d.action("capacity", True)
                check(resource["capacity"] == 1, "CAPACITY")
            d.page(1)
            d.graph(spec)
            d.action("validate", True)
            d.action("plan")
            d.action("approve", True)
            d.action("start")
            check(
                not w.v["runs"] and nodes(w.flow)["PREPARE"]["state"] == "ready",
                "EARLY_RUN",
            )
            event_start = len(d.actions)
            active_start = d.active
            timer = Measure(db)
            d.gate("PREPARE")
            d.action("watch")
            d.page(2)
            until(
                lambda: len(w.v["runs"]) == 2
                and all(
                    r["step"] and r["execution_state"] == "running" for r in w.v["runs"]
                )
            )
            check(w.runs.topLevelItemCount() == 2, "MISSING_LANE")
            result.update(live=w.flow, busy_rss_kib=rss())
            capture("parallel")
            until(lambda: w.flow["busy"] == 0)
            d.action("stop")
            segment(w.flow)
            capture("blocked")
            d.page(4)
            auth = grant(db, info, args.temporary_peer_keys)
            try:

                def choose(dialog):
                    d.pick(dialog, "targetWorkspace", info["a"]["binding_id"])
                    d.enter(dialog, "peerConfig", auth["config"])

                d.action("migrate", True, choose)
                check(w.v["migrations"][-1]["status"] == "checked", "CHECK_FAILED")
                d.action("copy", True)
                check(
                    len(w.v["runs"]) == 2
                    and w.v["migrations"][-1]["status"] == "ready",
                    "COPY",
                )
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
            d.action("watch")
            d.page(2)
            until(lambda: w.flow["busy"] == 0)
            d.action("stop")
            validate(w.v)
            d.page(1)
            d.gate("COMPARE")
            check(w.flow["state"] == "succeeded", "GATE_FAILED")
            result.update(
                core=timer.finish(),
                core_active_s=d.active - active_start,
                core_events=d.actions[event_start:],
                platform=app.platformName(),
            )
            capture("complete")
            d.page(5)
            d.action("handoff", True, button="dismiss")
            result.update(driver=d.stats(), gui_commands=calls)
            fid = w.fid
        finally:
            d.close()
    end(db, info, fid, result, start)


if __name__ == "__main__":
    run(lab.options())
