"""Automate the synthetic project and capture only its Qt widgets in a new folder."""

from pathlib import Path
import argparse
import json
import time
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QPushButton, QLineEdit
from PySide6.QtTest import QTest
from yulong.gui.shell import Desktop
from preview import seed


def run(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    state = folder / "synthetic"
    pid = seed(state)
    app = QApplication([])
    ui = Desktop(state)
    ui.show()
    frames = []
    actions = []

    def grab():
        if not ui.ready:
            return
        picture = ui.grab()
        dialog = app.activeModalWidget()
        if dialog and dialog.objectName() in ("composer", "handoff_preview"):
            from PySide6.QtGui import QPainter

            painter = QPainter(picture)
            painter.drawPixmap(
                (ui.width() - dialog.width()) // 2,
                (ui.height() - dialog.height()) // 2,
                dialog.grab(),
            )
            painter.end()
        assert picture.save(str(folder / f"frame-{len(frames):04d}.png"))
        frames.append(time.monotonic())

    timer = QTimer(ui)
    timer.timeout.connect(grab)
    timer.start(200)

    def idle():
        limit = time.monotonic() + 10
        while ui.pending and time.monotonic() < limit:
            QTest.qWait(20)
        assert not ui.pending and ui.ready and not ui.alert.isVisible()

    def click(name, scope=None):
        b = next(
            b
            for b in (scope or ui).findChildren(QPushButton, name)
            if b.isVisible() and b.isEnabled()
        )
        actions.append(name)
        b.click()

    def submit():
        dialog = app.activeModalWidget()
        if dialog and dialog.objectName() == "composer":
            click("submit", dialog)

    idle()
    ui.prefs.update(language="中文", scale=1.15, theme="Light")
    ui.theme()
    ui.draw()
    QTest.qWait(1100)
    ui.open_project(pid)
    QTest.qWait(1000)
    click("Work")
    QTest.qWait(900)

    def title():
        dlg = app.activeModalWidget()
        dlg.findChild(QLineEdit, "name").setText("复核两组样本")
        QTimer.singleShot(600, submit)

    QTimer.singleShot(350, title)
    click("New Task")
    idle()
    assert ui.selection["state"] == "Todo"
    QTest.qWait(900)

    def approve():
        dlg = app.activeModalWidget()
        if dlg and dlg.objectName() == "handoff_preview":
            click("Prepare package", dlg)
        elif not ui.alert.isVisible():
            QTimer.singleShot(150, approve)

    QTimer.singleShot(950, submit)
    QTimer.singleShot(2050, approve)
    click("Handoff")
    idle()
    assert ui.data["packages"][0]["state"] == "Prepared"
    QTest.qWait(1000)
    click("Knowledge")
    QTest.qWait(700)
    ui.inspect(ui.visible_items[0])
    QTest.qWait(900)
    ui.toggle_info()
    click("Assets")
    QTest.qWait(900)
    ui.cycle()
    ui.go("Home")
    QTest.qWait(1100)
    timer.stop()
    ui.close()
    (folder / "walkthrough.json").write_text(
        json.dumps(
            dict(
                frames=len(frames),
                duration=frames[-1] - frames[0],
                actions=actions,
                platform=app.platformName(),
            )
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    run(parser.parse_args().directory)
