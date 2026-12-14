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


def compose(w, name, values, x=None):
    def submit():
        dialog = W.QApplication.activeModalWidget()
        for key, value in values.items():
            field = dialog.findChild(W.QWidget, key)
            if isinstance(field, W.QPlainTextEdit):
                field.setPlainText(value)
            elif isinstance(field, W.QComboBox):
                field.setCurrentIndex(field.findData(value))
            else:
                field.setText(value)
        if root := os.getenv("YL_CAPTURE"):
            dialog.grab().save(str(Path(root) / (name + ".png")))
        dialog.findChild(W.QPushButton, "submit").click()

    C.QTimer.singleShot(100, submit)
    w.run_action(name, x)
    idle(w)
    assert not w.alert.isVisible(), w.alert.text()


def test_offline_journey(qt, tmp_path):
    w = Desktop(tmp_path)
    w.show()
    idle(w)
    compose(w, "New Project", dict(name="Project Cedar", objective="Trace scope"))
    assert w.route == "Overview"
    pid = w.pid
    compose(w, "New Task", dict(name="Confirm coverage"))
    assert w.route == "Work" and w.selection["state"] == "Todo"
    compose(w, "New Session", dict(name="Independent"))
    assert not w.selection["task_id"]
    compose(w, "New Note", dict(name="Evidence", body="中文检索", category="Finding"))
    n = w.selection
    assert n["state"] == "Candidate" and len(w.data["attention"]) == 1
    compose(w, "Confirm", dict(reason="Checked"), n)
    assert w.data["knowledge"][0]["state"] == "Confirmed" and not w.data["attention"]
    w.go("Home")
    w.open_project(pid, True)
    assert w.route == "Knowledge" and w.selection["id"] == n["id"]
    w.close()


def test_s3_pty_env_metrics_and_workflow_bridge(qt, tmp_path):
    from yulong.product import command
    from yulong.db import DB
    from yulong.gui.terminal import PtySession

    db = DB(tmp_path)
    p = command(db, "project", name="S3Proj", root=str(tmp_path), index_only=True)
    pid = p["id"]
    env = command(
        db, "environment", project_id=pid, name="local-env", workdir=str(tmp_path)
    )
    exp = command(db, "experiment", project_id=pid, name="Exp1")
    run = command(
        db, "register_run", project_id=pid, experiment_id=exp["id"], name="r1"
    )
    command(
        db,
        "ingest_metrics",
        project_id=pid,
        run_id=run["id"],
        name="loss",
        step=1,
        value=0.8,
    )
    command(
        db,
        "ingest_metrics",
        project_id=pid,
        run_id=run["id"],
        name="loss",
        step=2,
        value=0.4,
    )

    w = Desktop(tmp_path)
    w.show()
    idle(w)
    w.go("Environments", pid, "Environments", env["id"])
    assert w.selection["id"] == env["id"]
    w.run_action("Check readiness", env)
    idle(w)
    assert w.data["environments"][0]["readiness"] == "ready"

    w.open_terminal({"environment_id": env["id"], "project_id": pid})
    for _ in range(100):
        QTest.qWait(20)
        if w.term_tabs.count() == 1:
            break
    assert w.term_tabs.count() == 1
    sess = w.term_tabs.widget(0)
    assert isinstance(sess, PtySession) and sess.is_running()
    sess.send(b"echo YULONG_PTY_MARKER\n")
    for _ in range(150):
        QTest.qWait(20)
        if "YULONG_PTY_MARKER" in sess.view.toPlainText():
            break
    assert "YULONG_PTY_MARKER" in sess.view.toPlainText()

    # Switching route/project keeps bound terminal untouched
    w.go("Experiments", pid, "Compare")
    idle(w)
    from yulong.gui.terminal import MetricChart

    assert w.findChild(MetricChart).series[0]["points"] == [(1, 0.8), (2, 0.4)]
    assert w.term_tabs.count() == 1 and sess.title.startswith("S3Proj")
    w.go("Work", pid)
    w.run_action("Workflows")
    assert len(w.children_windows) == 1
    win = w.children_windows[0]
    for _ in range(150):
        QTest.qWait(15)
        if not win.pending:
            break
    win.close()
    sess.terminate()
    w.close()


def test_edit_manual_handoff(qt, tmp_path):
    w = Desktop(tmp_path)
    w.show()
    idle(w)
    compose(w, "New Project", dict(name="Continuity"))
    compose(w, "New Session", dict(name="Source"))
    old = w.selection
    seen = []

    def step():
        dialog = W.QApplication.activeModalWidget()
        if not dialog:
            C.QTimer.singleShot(20, step)
            return
        if dialog.objectName() == "composer":
            dialog.findChild(W.QLineEdit, "objective").setText(
                "Compare baselines" if not seen else "Review revised results"
            )
            dialog.findChild(W.QPushButton, "submit").click()
        elif dialog.objectName() == "handoff_preview":
            seen.append(dialog.findChild(W.QPlainTextEdit).toPlainText())
            if root := os.getenv("YL_CAPTURE"):
                dialog.grab().save(str(Path(root) / "Handoff.png"))
            dialog.findChild(
                W.QPushButton, "Edit" if len(seen) == 1 else "Prepare package"
            ).click()
        if len(seen) < 2:
            C.QTimer.singleShot(30, step)

    C.QTimer.singleShot(60, step)
    w.run_action("Handoff", old)
    for _ in range(200):
        QTest.qWait(20)
        if len(seen) == 2 and not w.pending:
            break
        if w.alert.isVisible():
            break
    assert len(seen) == 2 and "Review revised results" in seen[-1], w.alert.text()
    idle(w)
    assert len(w.data["sessions"]) == 2 and w.data["packages"][0]["state"] == "Prepared"
    w.close()


def test_asset_register_and_migration_bridge(qt, tmp_path):
    from yulong.product import command

    db = DB(tmp_path)
    db.project("Other")
    folder = tmp_path / "workspace"
    folder.mkdir()
    (folder / "review.md").write_text("result")
    pid = command(db, "project", name="Main", root=str(folder), index_only=True)["id"]
    w = Desktop(tmp_path)
    w.show()
    idle(w)
    w.go("Assets", pid)
    compose(w, "Register Asset", dict(rel="review.md", asset_type="Reports"))
    assert w.data["assets"][0]["size_bytes"] == 6
    w.go("Assets", pid, "Reports")
    assert w.table.rowCount() == 1
    w.go("Assets", pid, "Code")
    assert w.table.rowCount() == 0
    w.go("Environments", pid)
    w.run_action("Migrate")
    child = w.children_windows[-1]
    idle(child)
    assert child.project.currentData() == pid and child.view.currentIndex() == 4
    child.close()
    w.close()


def test_settings_and_chinese_scale(qt, tmp_path):
    from yulong.gui.preferences import validated
    from yulong.gui.design import PAGES

    w = Desktop(tmp_path)
    w.show()
    idle(w)
    w.resize(1024, 640)
    for tab in PAGES["Settings"][2]:
        w.go("Settings", tab=tab)
        assert w.tab == tab
        QTest.qWait(30)

    def select(tab, key, i):
        w.go("Settings", tab=tab)
        QTest.qWait(25)
        b = next(
            x for x in w.findChildren(W.QComboBox, "setting_" + key) if x.isVisible()
        )
        b.activated.emit(i)

    select("General", "language", 1)
    select("Appearance", "theme", 2)
    select("Appearance", "scale", 3)
    select("Appearance", "density", 1)
    select("Background Services", "poll", 1)
    w.close()
    w = Desktop(tmp_path)
    w.show()
    idle(w)
    assert w.dark and w.trn("Settings") == "设置" and w.prefs["density"] == "Compact"
    assert w.local_poll.isActive() and w.prefs["scale"] == 1.5
    w.resize(1024, 640)
    w.go("Settings", tab="Appearance")
    QTest.qWait(100)
    assert w.width() == 1024
    if root := os.getenv("YL_CAPTURE"):
        w.grab().save(str(Path(root) / "Settings-ZH-150.png"))
    with pytest.raises(ValueError):
        validated({"utility": "Ctrl+B"})
    with pytest.raises(ValueError):
        validated({"scale": 55})
    w.close()


def test_two_editors_keep_conflict(qt, tmp_path):
    from yulong.product import command

    db = DB(tmp_path)
    pid = command(db, "project", name="Research")["id"]
    n = command(
        db, "note", project_id=pid, name="Plan", body="Original", category="Note"
    )
    w = Desktop(tmp_path)
    w.show()
    idle(w)
    w.go("Knowledge", pid)
    command(
        db,
        "note",
        project_id=pid,
        id=n["id"],
        base=1,
        name="Plan",
        body="Other writer",
        category="Note",
    )
    seen = []

    def keep():
        dlg = qt.activeModalWidget()
        if dlg and dlg.objectName() == "note_conflict":
            seen.append(dlg.findChild(W.QPlainTextEdit).toPlainText())
            if root := os.getenv("YL_CAPTURE"):
                dlg.grab().save(str(Path(root) / "Conflict.png"))
            dlg.findChild(W.QPushButton, "Save as candidate").click()
        elif not seen and w.isVisible():
            C.QTimer.singleShot(40, keep)

    C.QTimer.singleShot(160, keep)
    compose(w, "Edit note", dict(body="My text"), n)
    idle(w)
    assert seen and "-Other writer" in seen[0] and "+My text" in seen[0]
    a, b = w.data["knowledge"]
    assert (
        a["source"] == "conflict"
        and a["state"] == "Candidate"
        and b["body"] == "Other writer"
    )
    assert a["refs"][0]["id"] == b["id"]
    command(
        db,
        "note",
        project_id=pid,
        id=b["id"],
        base=2,
        name="Plan",
        body="Third writer",
        category="Note",
    )
    status = command(db, "compare_note", project_id=pid, id=a["id"])
    assert status["evidence_issues"] == [[b["id"], "revision changed"]]
    package = command(db, "compile", project_id=pid, refs=[a["id"]])
    assert a["id"] in package["package"]["unknowns"]
    w.close()
