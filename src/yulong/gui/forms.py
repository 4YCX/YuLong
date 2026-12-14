"""Reusable forms, safe Markdown and bounded private exports."""

from pathlib import Path
import json
import os
from .design import W, C, put, label, scroll, panel


class Reader(W.QTextBrowser):
    def __init__(self):
        super().__init__()
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)

    def loadResource(self, *args):
        return C.QByteArray()


def form(ui, title, fields, initial=None, hint="", confirm="Save", protect=False):
    initial = initial or {}
    w = W.QDialog(ui)
    w.setObjectName("composer")
    w.setWindowTitle(ui.trn(title))
    w.resize(min(610, ui.width() - 60), min(690, ui.height() - 50))
    outer = W.QVBoxLayout(w)
    outer.setContentsMargins(20, 16, 20, 16)
    body, layout = panel(margin=10)
    put(outer, ui.title(title), label(hint, "muted", True), scroll(body))
    controls = {}
    readers = {}
    dirty = []
    for spec in fields:
        key, caption, *opts = spec
        typ = opts[0] if opts else ""
        v = initial.get(key) or ""
        if isinstance(typ, list):
            field = W.QComboBox()
            for choice in typ:
                text, data = choice if isinstance(choice, tuple) else (choice, choice)
                field.addItem(ui.trn(text), data)
            i = field.findData(v)
            if i >= 0:
                field.setCurrentIndex(i)
            readers[key] = field.currentData
        elif isinstance(typ, tuple):
            field = W.QListWidget()
            field.setFixedHeight(112)
            for text, data in typ:
                it = W.QListWidgetItem(text)
                it.setData(C.Qt.UserRole, data)
                it.setCheckState(C.Qt.Checked if data in v else C.Qt.Unchecked)
                field.addItem(it)
            readers[key] = lambda f=field: [
                f.item(i).data(C.Qt.UserRole)
                for i in range(f.count())
                if f.item(i).checkState() == C.Qt.Checked
            ]
        elif typ == "check":
            field = W.QCheckBox()
            field.setChecked(bool(v))
            readers[key] = field.isChecked
        elif typ in ("body", "long"):
            field = W.QPlainTextEdit(str(v))
            field.setMinimumHeight(165 if typ == "body" else 78)
            readers[key] = field.toPlainText
            field.textChanged.connect(lambda: dirty.append(1))
        else:
            field = W.QLineEdit(str(v))
            field.textEdited.connect(lambda *_: dirty.append(1))
            readers[key] = lambda f=field: f.text().strip()
        field.setObjectName(key)
        field.setAccessibleName(ui.trn(caption))
        controls[key] = field
        put(layout, label(ui.trn(caption), "bold", True), field)
        if typ == "body":
            preview = Reader()
            preview.hide()
            preview.setMinimumHeight(155)

            def render(b=field, p=preview):
                p.setMarkdown(b.toPlainText())
                p.setVisible(p.isHidden())

            put(layout, ui.btn("Markdown preview", render, "link"), preview)
    layout.addStretch()

    def save():
        for k, caption, *_ in fields:
            if caption.endswith("*") and not readers[k]():
                controls[k].setFocus()
                controls[k].setStyleSheet("border:1px solid #c43b3b;")
                return
        w.accept()

    buttons = ui.row(
        None, ui.btn("Cancel", w.reject), ui.btn(confirm, save, "primary", key="submit")
    )
    if protect:
        buttons.layout().insertWidget(0, ui.btn("Save draft", lambda: w.done(2)))
    put(outer, buttons)
    if controls:
        next(iter(controls.values())).setFocus()
    status = w.exec()
    if not status and protect and dirty:
        status = (
            2
            if W.QMessageBox.question(
                ui,
                "Draft",
                "Save changes as a private draft?",
                W.QMessageBox.Save | W.QMessageBox.Discard,
                W.QMessageBox.Save,
            )
            == W.QMessageBox.Save
            else 0
        )
    data = {k: read() for k, read in readers.items()}
    w.deleteLater()
    if status == 2:
        data["_draft"] = True
    return data if status else None


def confirm(ui, title, body):
    box = W.QMessageBox(ui)
    box.setWindowTitle(ui.trn(title))
    box.setTextFormat(C.Qt.PlainText)
    box.setText(str(body)[:1800])
    box.setStandardButtons(W.QMessageBox.Ok | W.QMessageBox.Cancel)
    box.setDefaultButton(W.QMessageBox.Cancel)
    return box.exec() == W.QMessageBox.Ok


def export(ui, title, value):
    text = (
        value
        if isinstance(value, str)
        else json.dumps(value, ensure_ascii=False, indent=2)
    )
    w = W.QDialog(ui)
    w.setWindowTitle(title)
    w.resize(650, 500)
    layout = W.QVBoxLayout(w)
    v = W.QPlainTextEdit(text)
    v.setReadOnly(True)
    put(
        layout,
        label("Review private data before export. Nothing is sent.", "muted"),
        v,
        ui.row(None, ui.btn("Close", w.reject), ui.btn("Save", w.accept, "primary")),
    )
    if not w.exec():
        return
    dest, _ = W.QFileDialog.getSaveFileName(ui, title)
    if dest:
        try:
            with os.fdopen(
                os.open(
                    dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
                ),
                "w",
            ) as f:
                f.write(text)
        except OSError:
            ui.error("Cannot export · choose a new file")


def read_note(ui):
    path, _ = W.QFileDialog.getOpenFileName(
        ui, "Select a note", "", "Text (*.md *.txt *.json)"
    )
    if not path:
        return
    p = Path(path)
    if not p.is_file() or p.is_symlink() or p.stat().st_size > 65536:
        ui.error("Select a regular file up to 64 KiB")
        return
    if not confirm(
        ui,
        "Import note",
        f"{p}\n{p.stat().st_size} B · Private preview. Check for sensitive content.",
    ):
        return
    try:
        text = p.read_text()
        if p.suffix == ".json":
            obj = json.loads(text)
            return {
                k: obj[k]
                for k in ("name", "body", "category", "tags", "evidence")
                if k in obj
            } | {"source": "import"}
        return dict(name=p.stem, body=text, source="import")
    except (ValueError, OSError, TypeError):
        ui.error("Unreadable note")
