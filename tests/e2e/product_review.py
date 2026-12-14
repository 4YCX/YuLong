"""Additional offline acceptance against an installed [gui] wheel. No caller state."""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from PySide6 import QtWidgets as W, QtCore as C
from PySide6.QtTest import QTest
from yulong.db import DB
from yulong.core import Error
from yulong.product import command
from yulong.gui.shell import Desktop
from yulong.gui import preferences, forms


def idle(win):
    for _ in range(400):
        QTest.qWait(15)
        if not win.pending:
            return
    raise AssertionError("Timeout")


def trial(root):
    db = DB(root)
    pid = command(db, "project", name="Test")["id"]

    def do(op, **kwargs):
        return command(db, op, project_id=pid, **kwargs)

    doc = dict(name="Knowledge", category="Note", body="A short **note**")
    n = do("note", **doc)
    large = do("note", **dict(doc, body="文" * 21400))
    args = dict(name="Review", objective="Read evidence", refs=[n["id"], large["id"]])
    result = do("preview_handoff", **args)
    assert (
        result["package"]["excluded"][0][0] == large["id"] and result["bytes"] < 65536
    )
    assert result["package"]["candidates"][0]["revision"] == 1
    for bad, code in [
        (dict(objective="x" * 65536), "PACKAGE_TOO_LARGE"),
        (dict(refs=["invalid"]), "INVALID_REFERENCE"),
        (dict(risks="bearer " + "example"), "SENSITIVE_INPUT"),
    ]:
        try:
            do("preview_handoff", **dict(args, **bad))
        except Error as exc:
            assert exc.code == code
        else:
            raise AssertionError(code)
    assert not do("view")["packages"]
    do(
        "review",
        id=large["id"],
        base=1,
        action="Reject",
        confirm=True,
        reason="Requires editing",
    )
    do("note", id=n["id"], base=1, **doc)
    win = Desktop(root)
    win.show()
    idle(win)

    def click(name):
        QTest.qWait(50)
        btn = next(b for b in win.findChildren(W.QPushButton, name) if b.isVisible())
        btn.click()
        idle(win)

    click("Review")
    reminder = win.selection["id"]
    assert win.selection["occurrences"] == 2
    win.go("Overview", pid)
    click("Knowledge review")
    assert win.selection["id"] == reminder
    win.go("Activity")

    def select():
        dialog = W.QApplication.activeModalWidget()
        lst = dialog.findChild(W.QTabWidget).widget(0)
        lst.setCurrentRow(0)
        lst.itemActivated.emit(lst.currentItem())

    C.QTimer.singleShot(60, select)
    win.inbox()
    assert win.selection["id"] == reminder
    click("Read")
    assert win.data["notifications"][0]["seen"]
    win.go("Home")
    click("Review")
    click("Snoozed")
    assert not win.data["attention"] and not do("view")["attention"]
    win.go("Knowledge", pid)
    reader = forms.Reader()
    reader.setMarkdown("# Heading\n\n**note**")
    assert (
        "Heading" in reader.toPlainText()
        and reader.loadResource(0, C.QUrl("file:///")) == C.QByteArray()
    )
    win.go("Settings", tab="Workspace & Data")
    path = root / "prefs.json"

    def load(prefs):
        path.write_text(json.dumps(dict(schema=1, preferences=prefs)))
        with patch.object(
            W.QFileDialog, "getOpenFileName", return_value=(str(path), "JSON")
        ):
            preferences.import_prefs(win)

    load({"utility": "Ctrl+B"})
    assert "conflicting" in win.alert.text()
    with patch.object(preferences, "confirm", return_value=False):
        load({"theme": "Dark"})
    assert not win.prefs.get("theme")
    with patch.object(preferences, "confirm", return_value=True):
        load({"theme": "Dark"})
    assert win.prefs["theme"] == "Dark"
    win.close()
    db.conn.close()
    print("PASS · size, missing, sensitivity, attention, reader, preference conflicts")


if __name__ == "__main__":
    app = W.QApplication([])
    with tempfile.TemporaryDirectory() as folder:
        trial(Path(folder))
