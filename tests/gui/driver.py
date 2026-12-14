"""Exercise real widgets via QtTest, retaining no target values in public traces."""

import time
from pathlib import Path
from PySide6.QtTest import QTest
from yulong.gui.console import Window, W, C


def rss():
    return int(Path("/proc/self/status").read_text().split("VmRSS:")[1].split()[0])


def wait_for(fn, limit=15):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        QTest.qWait(12)
        if fn():
            return
    raise AssertionError("GUI timeout")


def timed(action):
    def measure(self, *args, **kw):
        start = time.monotonic()
        previous = self.active
        try:
            return action(self, *args, **kw)
        finally:
            self.active = previous + time.monotonic() - start

    return measure


class Driver:
    def __init__(self, root):
        self.actions = []
        self.active = 0
        self.errors = []
        self.completed = []
        self.beats = []
        self.t = time.monotonic()
        self.timer = C.QTimer()
        self.timer.setInterval(40)
        self.worker_intervals = []
        self.observed_job = None

        def heartbeat():
            if not hasattr(self, "w"):
                return
            t = time.monotonic()
            if self.observed_job is not None and self.observed_job in self.w.pending:
                self.worker_intervals.append(t - self.beats[-1])
            self.beats.append(t)
            self.observed_job = next(iter(self.w.pending), None)

        self.timer.timeout.connect(heartbeat)
        self.timer.start()
        self.shell = None
        import os

        if os.getenv("YL_DESKTOP4") == "1":
            from yulong.gui.shell import Desktop

            self.shell = win = Desktop(root)
            win.show()
            wait_for(lambda: not win.pending)
            assert win.ready and len(win.data["projects"]) == 1
            pid = win.data["projects"][0]["id"]
            win.go("Work", pid)
            QTest.qWait(50)
            self.click(win, "Workflows")
            self.w = win.children_windows[-1]
        else:
            self.w = Window(root)
        self.w.show()
        self.idle()
        self.startup = time.monotonic() - self.t
        self.idle_rss = rss()

    def idle(self):
        wait_for(lambda: not self.w.pending, 180)
        if self.errors:
            raise self.errors.pop()

    def stats(self):
        return dict(
            events=self.actions,
            active_s=self.active,
            startup_s=self.startup,
            idle_kib=self.idle_rss,
            rss_kib=rss(),
            max_heartbeat_ms=1000
            * max((y - x for x, y in zip(self.beats, self.beats[1:])), default=0),
            heartbeat_count=len(self.beats),
            max_worker_ms=1000 * max(self.worker_intervals, default=0),
            worker_samples=len(self.worker_intervals),
        )

    def record(self, key, kind="click"):
        self.actions.append([round(time.monotonic() - self.t, 4), kind, key])

    @timed
    def click(self, scope, key):
        b = scope.findChild(W.QPushButton, key)
        assert b and b.isEnabled() and b.isVisible(), key
        self.record(key)
        QTest.mouseClick(b, C.Qt.LeftButton)

    @timed
    def pick(self, scope, key, value):
        w = scope.findChild(W.QComboBox, key)
        i = w.findData(value)
        assert i >= 0, key
        if i != w.currentIndex():
            self.record(key, "select")
            w.setCurrentIndex(i)
        assert w.currentData() == value

    @timed
    def enter(self, scope, key, value):
        self.record(key, "entry")
        scope.findChild(W.QLineEdit, key).setText(value)

    def page(self, i):
        t = time.monotonic()
        self.record("page" + str(i))
        w = self.w.nav
        QTest.mouseClick(
            w.viewport(), C.Qt.LeftButton, pos=w.visualItemRect(w.item(i)).center()
        )
        self.active += time.monotonic() - t
        self.idle()
        assert w.currentRow() == i

    @timed
    def choose(self, grid, id):
        self.record(grid.objectName(), "select")
        assert grid.choose(id)

    def on_dialog(self, fn=None, button="confirm"):
        def callback():
            d = W.QApplication.activeModalWidget()
            if not d:
                if time.monotonic() > end:
                    self.errors.append(AssertionError("missing dialog"))
                    return
                C.QTimer.singleShot(15, callback)
                return
            try:
                if fn:
                    fn(d)
                if button:
                    self.click(d, button)
                self.completed.append(d.windowTitle())
            except BaseException as ex:
                self.errors.append(ex)
                d.reject()

        end = time.monotonic() + 20
        C.QTimer.singleShot(15, callback)

    def action(self, key, dialog=False, fn=None, button="confirm", duplicate=False):
        count = len(self.completed)
        if dialog:
            self.on_dialog(fn, button)
        self.click(self.w, key)
        if duplicate:
            b = self.w.findChild(W.QPushButton, key)
            assert not b.isEnabled()
            self.record(key + "-duplicate")
            QTest.mouseClick(b, C.Qt.LeftButton)
        self.idle()
        if dialog:
            assert len(self.completed) > count, (key, self.w.notice.text())

    def gate(self, key):
        self.choose(
            self.w.node_table, next(n["id"] for n in self.w.nodes if n["key"] == key)
        )
        self.action("gate", True, lambda d: self.enter(d, "proof", "verified-" + key))

    def graph(self, spec, negative=False):
        def add(d):
            self.enter(d, "graphName", spec["name"])
            assert d.limit.value() == spec["max_parallel"]
            for n in spec["nodes"]:
                self.enter(d, "nodeKey", n["key"])
                self.pick(d, "taskChoice", n["task_id"])
                if n.get("experiment_id"):
                    self.pick(d, "expChoice", n["experiment_id"])
                    self.pick(d, "snapshotChoice", n["snapshot_id"])
                self.click(d, "saveNode")
            for a, b in spec["edges"]:
                self.pick(d, "edgeFrom", a)
                self.pick(d, "edgeTo", b)
                self.click(d, "addEdge")
            if negative:
                self.click(d, "addEdge")
                assert "DUPLICATE_EDGE" in d.warning.text()
                self.pick(d, "edgeFrom", b)
                self.pick(d, "edgeTo", a)
                self.click(d, "addEdge")
                assert "CYCLE" in d.warning.text()
            assert d.edges == spec["edges"] and len(d.nodes) == len(spec["nodes"])

        self.action("newGraph", True, add, "saveGraph")
        assert self.w.revisions.count(), self.w.notice.text()

    def close(self):
        self.timer.stop()
        self.w.close()
        wait_for(lambda: not self.w.isVisible())
        if self.shell:
            self.shell.close()
