"""Plain text controls. Keys on items always refer to the displayed snapshot."""

import html
import json
import os
from datetime import datetime
from PySide6 import QtWidgets as W, QtCore as C, QtGui as G

STYLE = """
QMainWindow, QDialog {background:#f4f7fa;}
QWidget {color:#1b3449; font-family:"Noto Sans CJK SC",sans-serif; font-size:10pt;}
#rail {background:#112a40;}
#logo {color:#84ebce; font-size:19pt;font-weight:700;}
#caption {color:#a3bfd2;}
#nav {background:transparent; border:none; color:#d2e1ed; outline:none;}
#nav::item {padding:13px 9px;border-radius:6px;}
#nav::item:selected {background:#21506a;color:white;}
#nav::item:hover {background:#26455b;}
#heading {font-size:17pt; font-weight:700;}
#stats {background:#e0f4ef; color:#09675d;font-weight:600;padding:10px;border-radius:6px;}
#stamp {color:#546b80;}
#notice {background:#e6edf4; padding:6px; border-radius:5px;}
QPushButton,QComboBox,QSpinBox,QLineEdit {background:white;padding:5px 8px; border:1px solid #cddae5; border-radius:5px;min-height:20px;}
QPushButton:hover,QComboBox:hover {background:#e5f5f2;border-color:#85bbb6;}
QPushButton:focus,QComboBox:focus,QLineEdit:focus,QSpinBox:focus {border-color:#169688;}
QPushButton[role="primary"] {background:#087c70;color:white;font-weight:600;border:1px solid #087c70;}
QPushButton[role="primary"]:hover {background:#0e9584;}
QPushButton[role="danger"] {color:#ae3d35;}
QPushButton:disabled,QPushButton[role="primary"]:disabled {color:#97aaba;background:#e8eef3;border-color:#d9e3ec;}
QAbstractItemView, QPlainTextEdit, QGraphicsView {background:white;alternate-background-color:#f7fafc;border:1px solid #dce5ed;border-radius:6px;selection-background-color:#d2eee9;selection-color:#125954;}
QPlainTextEdit {padding:7px;}
QHeaderView::section {background:#edf2f7; color:#4c6379;border:none; padding:7px; font-weight:600;}
QTreeView::item {padding:5px 2px;}
QSplitter::handle {background:transparent;}
QToolTip {color:#1b3449; background:white;}
"""


def clean(value):
    return "".join(
        c if c.isprintable() or c in "\n\t" else "�"
        for c in str(value if value is not None else "—")
    )


def pretty(data):
    return clean(
        data
        if isinstance(data, str)
        else json.dumps(data, ensure_ascii=False, indent=2)
    )


def local(value):
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%m-%d %H:%M:%S")
    except ValueError:
        return "时间未知"


def label(text, name=""):
    w = W.QLabel()
    w.setTextFormat(C.Qt.PlainText)
    w.setText(clean(text))
    w.setObjectName(name)
    return w


def button(text, key, fn, role=""):
    b = W.QPushButton(text)
    b.setObjectName(key)
    b.setProperty("role", role)
    b.clicked.connect(lambda: fn())
    b.setAutoDefault(False)
    return b


def line(*widgets):
    box = W.QHBoxLayout()
    box.setSpacing(7)
    for w in widgets:
        if w is None:
            box.addStretch()
        else:
            box.addWidget(w)
    return box


def fill(box, choices, current=None):
    block = C.QSignalBlocker(box)
    box.clear()
    for text, value in choices:
        box.addItem(clean(text), value)
    if current is not None:
        i = box.findData(current)
        if i >= 0:
            box.setCurrentIndex(i)
    block.unblock()


def combo(name, choices=()):
    w = W.QComboBox()
    w.setObjectName(name)
    w.setMinimumContentsLength(7)
    w.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    w.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Fixed)
    fill(w, choices)
    return w


def field(name, hint=""):
    w = W.QLineEdit()
    w.setObjectName(name)
    w.setPlaceholderText(hint)
    return w


def number(name, value=1, low=1, high=64):
    w = W.QSpinBox()
    w.setObjectName(name)
    w.setRange(low, high)
    w.setValue(value)
    return w


def panel():
    w = W.QPlainTextEdit()
    w.setReadOnly(True)
    w.setMinimumHeight(55)
    w.setTabChangesFocus(True)
    return w


class Grid(W.QTreeWidget):
    def __init__(self, name, headers):
        super().__init__()
        self.setObjectName(name)
        self.setHeaderLabels(headers)
        self.setRootIsDecorated(False)
        self.setAlternatingRowColors(True)
        self.setUniformRowHeights(True)
        self.setIndentation(14)
        self.setMinimumHeight(60)
        self.header().setMinimumSectionSize(46)
        self.header().setSectionResizeMode(W.QHeaderView.Interactive)
        for i, h in enumerate(headers):
            self.setColumnWidth(i, max(90, len(h) * 15 + 28))

    def selected(self):
        i = self.currentItem()
        return (i.data(0, C.Qt.UserRole) or {}) if i else {}

    def choose(self, key):
        it = W.QTreeWidgetItemIterator(self)
        while it.value():
            i = it.value()
            if (i.data(0, C.Qt.UserRole) or {}).get("id") == key:
                self.setCurrentItem(i)
                return True
            it += 1
        return False

    def show_rows(self, rows, group=None):
        key = self.selected().get("id")
        self.setUpdatesEnabled(False)
        block = C.QSignalBlocker(self)
        self.clear()
        parents = {}
        first = None
        for obj, values in rows:
            parent = self
            if group:
                name = clean(group(obj))
                if name not in parents:
                    head = W.QTreeWidgetItem(self, [name])
                    head.setFlags(C.Qt.ItemIsEnabled)
                    head.setForeground(0, G.QColor("#087c70"))
                    head.setExpanded(True)
                    parents[name] = head
                parent = parents[name]
            item = W.QTreeWidgetItem(parent, [clean(x) for x in values])
            item.setData(0, C.Qt.UserRole, obj)
            if first is None:
                first = item
            for i, value in enumerate(values):
                item.setToolTip(i, "<pre>" + html.escape(clean(value)) + "</pre>")
        if (not key or not self.choose(key)) and first is not None:
            self.setCurrentItem(first)
        self.setUpdatesEnabled(True)
        block.unblock()


def ask(parent, title, fields=(), data=None, confirm="确定", hint=""):
    d = W.QDialog(parent)
    d.setWindowTitle(title)
    d.setMinimumWidth(460)
    layout = W.QVBoxLayout(d)
    layout.addWidget(label(title, "heading"))
    form = W.QFormLayout()
    for name, w in fields:
        form.addRow(name, w)
    layout.addLayout(form)
    if data is not None:
        text = panel()
        text.setObjectName("preview")
        text.setPlainText(pretty(data))
        layout.addWidget(text)
        d.resize(740, 530)
    if hint:
        tip = label(hint)
        tip.setWordWrap(True)
        layout.addWidget(tip)
    layout.addLayout(
        line(
            None,
            button("返回", "dismiss", d.reject),
            button(confirm, "confirm", d.accept, "primary"),
        )
    )
    try:
        return d.exec() == W.QDialog.Accepted
    finally:
        d.deleteLater()


def export(parent, data, private):
    if not ask(
        parent,
        "私有报告" if private else "精简交接",
        data=data,
        confirm="另存为…",
        hint="仅供本地查看，含私有信息。"
        if private
        else "已限制字段。对外分享前请复核身份、状态和引用。",
    ):
        return
    name, _ = W.QFileDialog.getSaveFileName(
        parent, "保存新文件，禁止覆盖", "", "JSON (*.json)"
    )
    if name:
        try:
            with os.fdopen(
                os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
            ) as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError:
            parent.note("无法写入，请选择可写的新文件名", True)
