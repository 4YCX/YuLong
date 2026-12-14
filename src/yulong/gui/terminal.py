"""Built-in PTY terminal tabs, metric charts, bounded log viewers, file explorer and read-only Git diff."""

import fcntl
import os
import pty
import re
import shutil
import signal
import struct
import subprocess
import termios
from .design import W, C, G, put, label

ANSI = re.compile(
    r"\x1b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])"
)


def strip_ansi(text):
    return "".join(
        ch if ch in "\n\r\t" or ch.isprintable() else "" for ch in ANSI.sub("", text)
    )


class TerminalView(W.QPlainTextEdit):
    typed = C.Signal(bytes)
    resized = C.Signal(int, int)

    def __init__(self):
        super().__init__()
        self.pty = True
        self.setReadOnly(True)
        self.setMaximumBlockCount(4000)
        self.setFont(G.QFontDatabase.systemFont(G.QFontDatabase.FixedFont))
        self.setTextInteractionFlags(
            C.Qt.TextSelectableByMouse
            | C.Qt.TextSelectableByKeyboard
            | C.Qt.TextEditable
        )

    def keyPressEvent(self, e):
        k = e.key()
        mods = e.modifiers()
        if (
            mods & C.Qt.ControlModifier
            and mods & C.Qt.ShiftModifier
            and k == C.Qt.Key_C
        ):
            self.copy()
            return
        if mods & C.Qt.ControlModifier:
            if k == C.Qt.Key_C:
                self.typed.emit(b"\x03")
                return
            if k == C.Qt.Key_D:
                self.typed.emit(b"\x04")
                return
            if k == C.Qt.Key_Z:
                self.typed.emit(b"\x1a")
                return
        seq = {
            C.Qt.Key_Return: b"\r",
            C.Qt.Key_Enter: b"\r",
            C.Qt.Key_Backspace: b"\x7f",
            C.Qt.Key_Tab: b"\t",
            C.Qt.Key_Up: b"\x1b[A",
            C.Qt.Key_Down: b"\x1b[B",
            C.Qt.Key_Right: b"\x1b[C",
            C.Qt.Key_Left: b"\x1b[D",
        }.get(k)
        if seq:
            self.typed.emit(seq)
            return
        txt = e.text()
        if txt:
            self.typed.emit(txt.encode("utf-8"))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        fm = self.fontMetrics()
        cols = max(20, int(self.viewport().width() / max(1, fm.horizontalAdvance("M"))))
        rows = max(4, int(self.viewport().height() / max(1, fm.height())))
        self.resized.emit(rows, cols)


class PtySession(W.QWidget):
    def __init__(self, ui, title, argv, cwd, target=None):
        self.target = target
        super().__init__()
        self.ui = ui
        self.title = title
        self.argv = argv
        self.cwd = cwd
        self.master = None
        self.proc = None
        self.notifier = None
        self.popped = None
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        self.status = label(title, "muted")
        self.find = W.QLineEdit()
        self.find.setPlaceholderText(ui.trn("Search"))
        self.find.setMaximumWidth(150)
        self.reconnect_btn = ui.btn("Reconnect", self.reconnect, "link")
        self.reconnect_btn.hide()
        bar = ui.row(
            self.status,
            None,
            self.find,
            ui.btn("Find", lambda: self.view.find(self.find.text()), "flat"),
            ui.btn("Copy", self.view_copy, "flat"),
            ui.btn("Pop out", self.pop_out, "flat"),
            ui.btn("External", self.open_external, "flat"),
            self.reconnect_btn,
        )
        self.view = TerminalView()
        self.view.typed.connect(self.send)
        self.view.resized.connect(self.resize_pty)
        put(layout, bar, self.view)
        self.start()

    def view_copy(self):
        self.view.copy()

    def is_running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        self.terminate()
        self.reconnect_btn.hide()
        try:
            master, slave = pty.openpty()
            os.set_blocking(master, False)
            self.proc = subprocess.Popen(
                self.argv,
                cwd=self.cwd,
                stdin=slave,
                stdout=slave,
                stderr=slave,
                start_new_session=True,
                close_fds=True,
                env={**os.environ, "TERM": "xterm-256color"},
            )
            os.close(slave)
            self.master = master
            self.notifier = C.QSocketNotifier(master, C.QSocketNotifier.Read, self)
            self.notifier.activated.connect(self.read_pty)
            self.status.setText(self.title + " · active")
            self.view.setFocus()
        except OSError as exc:
            self.view.appendPlainText(f"[Terminal failed to start: {exc}]")
            self.status.setText(self.title + " · error")
            self.reconnect_btn.show()

    def send(self, data):
        if self.master is not None and self.is_running():
            try:
                os.write(self.master, data)
            except OSError:
                pass

    def resize_pty(self, rows, cols):
        if self.master is not None and self.is_running():
            try:
                fcntl.ioctl(
                    self.master,
                    termios.TIOCSWINSZ,
                    struct.pack("HHHH", rows, cols, 0, 0),
                )
            except OSError:
                pass

    def read_pty(self):
        if self.master is None:
            return
        try:
            chunk = os.read(self.master, 4096)
        except BlockingIOError:
            return
        except OSError:
            chunk = b""
        if chunk:
            clean = (
                strip_ansi(chunk.decode("utf-8", errors="replace"))
                .replace("\r\n", "\n")
                .replace("\r", "")
            )
            c = self.view.textCursor()
            c.movePosition(G.QTextCursor.End)
            c.insertText(clean)
            self.view.setTextCursor(c)
            self.view.ensureCursorVisible()
        if not chunk or (self.proc and self.proc.poll() is not None):
            rc = self.proc.poll() if self.proc else None
            if rc is not None:
                self.cleanup_fd()
                self.view.appendPlainText(f"\n[Process exited: {rc}]")
                self.status.setText(f"{self.title} · exited ({rc})")
                self.reconnect_btn.show()

    def cleanup_fd(self):
        if self.notifier:
            self.notifier.setEnabled(False)
            self.notifier.deleteLater()
            self.notifier = None
        if self.master is not None:
            try:
                os.close(self.master)
            except OSError:
                pass
            self.master = None

    def terminate(self):
        self.cleanup_fd()
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
                self.proc.wait(timeout=1.5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except OSError:
                    pass
        self.proc = None

    def pop_out(self):
        if self.popped is None:
            dlg = W.QDialog(self.ui)
            idx = self.ui.term_tabs.indexOf(self)
            self.ui.term_tabs.removeTab(idx)
            self.ui.detached_terms.add(self)

            def restore(*_):
                self.ui.detached_terms.discard(self)
                n = self.ui.term_tabs.addTab(self, self.title[:28])
                self.ui.term_tabs.setCurrentIndex(n)
                self.popped = None
                dlg.deleteLater()

            dlg.finished.connect(restore)
            dlg.setWindowTitle(self.title)
            dlg.resize(860, 520)
            box = W.QVBoxLayout(dlg)
            box.addWidget(self)
            self.popped = dlg
            dlg.show()

    def checked(self, fn):
        if not self.target:
            return fn()

        def verified(info):
            if info["argv"] != self.argv or info["cwd"] != self.cwd:
                return self.ui.error("Target changed · open a new terminal")
            fn()

        self.ui.request(["desk"], verified, self.target)

    def reconnect(self):
        self.checked(self.start)

    def open_external(self):
        self.checked(self.external)

    def external(self):
        term = shutil.which("x-terminal-emulator") or shutil.which("gnome-terminal")
        if not term:
            self.ui.error("No external terminal emulator found")
            return
        flag = "--" if "gnome-terminal" in term else "-e"
        subprocess.Popen([term, flag, *self.argv], cwd=self.cwd, start_new_session=True)


class MetricChart(W.QWidget):
    def __init__(self, series=None):
        super().__init__()
        self.series = series or []
        self.smoothed = False
        self.setMinimumHeight(180)

    def set_series(self, series, smoothed=False):
        self.series = series
        self.smoothed = smoothed
        self.update()

    def paintEvent(self, event):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.Antialiasing)
        r = self.rect().adjusted(42, 16, -16, -28)
        p.fillRect(self.rect(), G.QColor("#00000000"))
        if not self.series or all(not s.get("points") for s in self.series):
            p.setPen(G.QColor("#7a8694"))
            p.drawText(self.rect(), C.Qt.AlignCenter, "Metrics not configured")
            return
        all_pts = [pt for s in self.series for pt in s["points"]]
        xs = [x for x, _ in all_pts]
        ys = [y for _, y in all_pts]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        if max_x == min_x:
            max_x = min_x + 1.0
        if max_y == min_y:
            max_y = min_y + 1.0
        p.setPen(G.QPen(G.QColor("#9aa6b2"), 1))
        p.drawLine(r.bottomLeft(), r.bottomRight())
        p.drawLine(r.bottomLeft(), r.topLeft())
        p.drawText(4, r.top() + 10, f"{max_y:.4g}")
        p.drawText(4, r.bottom(), f"{min_y:.4g}")
        p.drawText(r.left(), self.height() - 6, f"{min_x:g}")
        p.drawText(r.right() - 40, self.height() - 6, f"{max_x:g}")
        palette = ["#087c78", "#2d6cdf", "#b46a0c", "#b83b5e", "#5b5ea6"]
        for idx, s in enumerate(self.series):
            pts = s["points"]
            if not pts:
                continue
            vals = []
            ema = pts[0][1]
            for x, y in pts:
                ema = 0.6 * ema + 0.4 * y if self.smoothed else y
                vals.append((x, ema))
            pen = G.QPen(G.QColor(palette[idx % len(palette)]), 2)
            p.setPen(pen)
            poly = G.QPolygonF(
                [
                    C.QPointF(
                        r.left() + (x - min_x) / (max_x - min_x) * r.width(),
                        r.bottom() - (y - min_y) / (max_y - min_y) * r.height(),
                    )
                    for x, y in vals
                ]
            )
            if len(poly) == 1:
                p.drawEllipse(poly[0], 3, 3)
            else:
                p.drawPolyline(poly)
            p.drawText(r.left() + 8 + idx * 140, 14, f"● {s['label'][:20]}")


def show_files_dialog(ui, title, target_kw):
    w = W.QDialog(ui)
    w.setWindowTitle(title)
    w.resize(780, 520)
    layout = W.QVBoxLayout(w)
    path_lbl = label("", "muted")
    lst = W.QListWidget()
    preview = W.QPlainTextEdit()
    preview.setReadOnly(True)
    state = {"rel": ""}
    put(layout, path_lbl)
    split = W.QSplitter()
    split.addWidget(lst)
    split.addWidget(preview)
    split.setSizes([260, 500])
    put(layout, split)

    def load(rel=""):
        state["rel"] = rel
        ui.request(
            ["desk"],
            render_dir,
            dict(op="browse", project_id=ui.pid, rel=rel, **target_kw),
        )

    def render_dir(res):
        path_lbl.setText(res["path"] + (" (truncated)" if res.get("truncated") else ""))
        lst.clear()
        if state["rel"]:
            it = W.QListWidgetItem("..  (parent)")
            it.setData(C.Qt.UserRole, dict(kind="up"))
            lst.addItem(it)
        for e in res["entries"]:
            tag = (
                "[DIR] "
                if e["kind"] == "dir"
                else "[SYM] "
                if e["kind"] == "symlink"
                else ""
            )
            it = W.QListWidgetItem(f"{tag}{e['name']}  ({e['size']} B)")
            it.setData(C.Qt.UserRole, e)
            lst.addItem(it)

    def picked(item):
        e = item.data(C.Qt.UserRole)
        if e["kind"] == "up":
            parts = state["rel"].split("/")[:-1]
            load("/".join(parts))
        elif e["kind"] == "dir":
            nxt = (state["rel"] + "/" + e["name"]).strip("/")
            load(nxt)
        elif e["kind"] == "file":
            nxt = (state["rel"] + "/" + e["name"]).strip("/")
            ui.request(
                ["desk"],
                lambda res: preview.setPlainText(
                    res["content"]
                    if not res.get("truncated")
                    else f"[File too large for inline preview: {res['size']} B]"
                ),
                dict(op="preview_file", project_id=ui.pid, rel=nxt, **target_kw),
            )

    lst.itemActivated.connect(picked)
    put(
        layout,
        ui.row(
            None,
            ui.btn("Refresh", lambda: load(state["rel"])),
            ui.btn("Close", w.accept),
        ),
    )
    load("")
    w.exec()


def show_git_dialog(ui, title, target_kw):
    w = W.QDialog(ui)
    w.setWindowTitle(title)
    w.resize(780, 520)
    layout = W.QVBoxLayout(w)
    out = W.QPlainTextEdit()
    out.setReadOnly(True)
    out.setFont(G.QFontDatabase.systemFont(G.QFontDatabase.FixedFont))
    put(layout, out, ui.row(None, ui.btn("Close", w.accept)))

    def loaded(res):
        if not res.get("git"):
            out.setPlainText(res.get("status", "Git not initialized"))
        else:
            text = (
                f"Root: {res['root']}\n\n=== Status ===\n{res['status'] or '(clean)'}\n\n"
                f"=== Recent Commits ===\n{res['log']}\n\n=== Diff ===\n{res['diff'] or '(no unstaged diff)'}"
            )
            if res.get("truncated"):
                text += "\n\n[Diff truncated at 64 KiB]"
            out.setPlainText(text)

    ui.request(["desk"], loaded, dict(op="git_diff", project_id=ui.pid, **target_kw))
    w.exec()
