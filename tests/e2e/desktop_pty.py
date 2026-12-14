"""Explicit opt-in on an isolated pair already inspected by the trusted operator."""

import sys
import json
import time
from pathlib import Path
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from yulong.gui.shell import Desktop
from yulong.core import check


def wait(predicate):
    deadline = time.monotonic() + 30
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(30)
    check(predicate(), "PTY_TIMEOUT")


def trial(root, pins):
    app = QApplication(["YuLong"])
    check(app.platformName() in ("wayland", "xcb"), "DISPLAY_REQUIRED")
    win = Desktop(root)
    win.show()
    wait(lambda: not win.pending)
    check(win.ready and len(win.data["resources"]) == 2, "PAIR_REQUIRED")
    for r in win.data["resources"]:
        check(r["alias"] in ("a", "b"), "UNEXPECTED_RESOURCE")
        expected = json.loads((pins / (r["alias"] + "-preflight.json")).read_text())[
            "expected"
        ]
        check(r["profile"]["identity"] == expected, "WRONG_INSTANCE")
        win.run_action("Open Terminal", r)
        wait(lambda: not win.pending)
        session = win.term_tabs.currentWidget()
        check(session and session.is_running(), "NO_PTY")
        win.go("Projects")
        session.send(b"printf 'YL_%s_OK\\n' terminal; exit 0\n")
        wait(lambda: not session.is_running())
        QTest.qWait(100)
        check(
            session.proc.returncode == 0
            and "YL_terminal_OK" in session.view.toPlainText(),
            "PTY_OUTPUT",
        )
    win.close()
    print("PASS", app.platformName(), 2)


if __name__ == "__main__":
    trial(Path(sys.argv[1]), Path(sys.argv[2]))
