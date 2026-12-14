import os
from pathlib import Path
from PySide6 import QtWidgets as W, QtCore as C
from PySide6.QtTest import QTest
import pytest
from yulong.gui.shell import Desktop, GLOBAL, PROJECT
from yulong.db import DB


@pytest.fixture(scope="session")
def qt():
    return W.QApplication.instance() or W.QApplication(["YuLong"])


def idle(w):
    for _ in range(500):
        QTest.qWait(10)
        if not w.pending:
            QTest.qWait(35)
            return
    raise AssertionError("Core timeout")


def test_routes(qt, tmp_path):
    db = DB(tmp_path)
    p = db.project("Project Meridian")
    w = Desktop(tmp_path)
    w.show()
    idle(w)
    assert w.ready
    for size in [(1440, 900), (1024, 640)]:
        w.resize(*size)
        for theme in ["Light", "Dark"]:
            w.prefs["theme"] = theme
            w.theme()
            for r in GLOBAL + PROJECT:
                w.go(r, p["id"])
                QTest.qWait(18)
                assert w.route == r and w.width() == size[0]
                if root := os.getenv("YL_CAPTURE"):
                    assert w.grab().save(str(Path(root) / f"{theme}-{size[0]}-{r}.png"))
    w.go("Home")
    w.go("Projects")
    w.previous()
    assert w.route == "Home"
    w.previous(True)
    assert w.route == "Projects"
    QTest.keyClick(w, C.Qt.Key_J, C.Qt.ControlModifier)
    assert w.utility.isVisible()
    QTest.keyClick(w, C.Qt.Key_B, C.Qt.ControlModifier)
    assert w.sidebar.width() == 52
    w.go("Work", p["id"])
    w.prefs["startup"] = "Restore"
    w.close()
    w = Desktop(tmp_path)
    w.show()
    idle(w)
    assert w.pid == p["id"] and w.route == "Work"
    w.close()


def test_empty(qt, tmp_path):
    w = Desktop(tmp_path)
    w.show()
    idle(w)
    assert (
        w.ready
        and not w.data["projects"]
        and not w.utility.isVisible()
        and not w.inspector.isVisible()
    )
    titles = [x.text() for x in w.findChildren(W.QLabel) if x.isVisible()]
    assert [
        titles.index(n)
        for n in [
            "Continue Working",
            "Needs Attention",
            "Running Now",
            "Infrastructure",
        ]
    ] == sorted(
        titles.index(n)
        for n in [
            "Continue Working",
            "Needs Attention",
            "Running Now",
            "Infrastructure",
        ]
    )
    w.close()
