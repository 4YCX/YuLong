"""Review the recovered attempt via the new project workspace."""

from PySide6 import QtWidgets as W, QtCore as C
from PySide6.QtTest import QTest
from driver import wait_for


def review(shell, root):
    shell.refresh()
    wait_for(lambda: not shell.pending)
    run = next(x for x in shell.data["runs"] if x.get("resumed_from_run_id"))
    assert run["step"] == 100 and run["migration_id"]
    shell.go("Experiments", run["project_id"], "Runs", run["id"])
    QTest.qWait(100)

    def submit():
        dialog = W.QApplication.activeModalWidget()
        dialog.findChild(W.QPushButton, "submit").click()

    C.QTimer.singleShot(100, submit)
    shell.run_action("Record finding", run)
    wait_for(lambda: not shell.pending)
    note = shell.data["knowledge"][0]
    assert note["state"] == "Candidate" and note["refs"][0]["id"] == run["id"]
    shell.grab().save(str(root / "candidate.png"))

    def accept():
        dlg = W.QApplication.activeModalWidget()
        dlg.findChild(W.QLineEdit, "reason").setText(
            "Reviewed run lineage and continuity only"
        )
        submit()

    C.QTimer.singleShot(100, accept)
    shell.run_action("Confirm", note)
    wait_for(lambda: not shell.pending)
    assert shell.data["knowledge"][0]["state"] == "Confirmed"
    return ["Candidate", "Confirmed"]
