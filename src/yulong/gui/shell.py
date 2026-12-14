"""Two navigation spaces and their shared panels. Business data comes from Core."""

from pathlib import Path
import json
import sys
from .design import (
    W,
    C,
    G,
    GLOBAL,
    PROJECT,
    PAGES,
    ZH,
    icon,
    panel,
    put,
    clear,
    label,
    scroll,
    style,
)
from .pages import Pages
from .actions import Actions


class Desktop(Actions, Pages, W.QMainWindow):
    def __init__(self, root):
        super().__init__()
        self.root = Path(root).absolute()
        self.setWindowTitle("玉龙   YuLong")
        # Leave room for desktop panels and window decorations on scaled Wayland.
        screen = self.screen().availableGeometry()
        self.resize(
            min(1440, screen.width() * 4 // 5), min(900, screen.height() * 4 // 5)
        )
        self.setMinimumSize(780, 520)
        self.prefs = {}
        self.layouts = {}
        self.pending = set()
        self.children_windows = []
        self.backstack = []
        self.forwardstack = []
        self.last_global = "Home"
        self.route = "Home"
        self.pid = None
        self.selection = None
        self.tab = ""
        self.pin = False
        self.epoch = 0
        self.data = {}
        self.ready = False
        self.compact = False
        self.working = False
        self.theme()
        base, stack = panel(space=0)
        self.setCentralWidget(base)
        self.header, self.top = panel(True, role="bar")
        self.header.setFixedHeight(48)
        self.top.setContentsMargins(10, 0, 14, 0)
        body, body_l = panel(True, space=0)
        self.rail, self.nav = panel(margin=9, space=4, role="nav")
        self.sidebar = scroll(self.rail)
        self.sidebar.setHorizontalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
        self.vertical = W.QSplitter(C.Qt.Vertical)
        self.split = W.QSplitter()
        for s in [self.split, self.vertical]:
            s.setChildrenCollapsible(False)
            s.setHandleWidth(2)
        self.vertical.addWidget(self.split)
        workspace, wl = panel(space=0)
        self.alert = label("", "error", True)
        self.alert.hide()
        self.body, self.content = panel(margin=23, space=14)
        self.canvas = scroll(self.body)
        put(wl, self.alert, self.canvas)
        self.inside, self.details = panel(margin=14, role="surface")
        self.inspector = scroll(self.inside)
        self.inspector.setMinimumWidth(260)
        self.inspector.setMaximumWidth(480)
        self.split.addWidget(workspace)
        self.split.addWidget(self.inspector)
        self.split.setStretchFactor(0, 1)
        self.inspector.hide()
        self.utility, self.tools = panel(margin=7, role="surface")
        self.utility.setMinimumHeight(140)
        self.vertical.addWidget(self.utility)
        self.utility.hide()
        self.vertical.setStretchFactor(0, 1)
        put(body_l, self.sidebar, self.vertical)
        self.footer, self.bottom = panel(True, role="surface")
        self.footer.setFixedHeight(26)
        self.bottom.setContentsMargins(12, 0, 12, 0)
        put(stack, self.header, body, self.footer)
        self.setup_tools()
        self.draw()
        self.refresh(initial=True)

    def trn(self, key):
        return ZH.get(key, key) if self.prefs.get("language") == "中文" else key

    def theme(self):
        tone = self.prefs.get("theme", "System")
        self.dark = (
            tone == "Dark"
            or tone == "System"
            and G.QGuiApplication.styleHints().colorScheme() == C.Qt.ColorScheme.Dark
        )
        self.colors, qss = style(
            self.dark,
            float(self.prefs.get("scale", 1)),
            self.prefs.get("density") == "Compact",
        )
        self.setStyleSheet(qss)

    def btn(self, text, fn, role="", glyph=None, key=None):
        b = W.QPushButton(self.trn(text))
        b.setObjectName(key or text or glyph or "")
        b.setAccessibleName(self.trn(key or text or glyph or ""))
        b.setToolTip(b.accessibleName())
        b.setCursor(C.Qt.PointingHandCursor)
        b.setProperty("role", role)
        if glyph:
            b.setIcon(
                icon(
                    glyph,
                    self.colors[
                        3 if role == "primary" else 2 if role == "current" else 0
                    ],
                )
            )
            b.setIconSize(C.QSize(18, 18))
        b.clicked.connect(lambda checked=False: fn())
        return b

    def action(self, name, primary=False, item=None):
        b = self.btn(
            name,
            lambda: self.run_action(name, item),
            "primary" if primary else "",
            "plus" if name.startswith(("New ", "Add ", "Register ")) else None,
        )
        b.setEnabled(self.ready and not self.working)
        return b

    def row(self, *items):
        w, layout = panel(True)
        put(layout, *items)
        return w

    def title(self, s):
        return label(self.trn(s), "heading")

    def project(self, pid=None):
        return next(
            (x for x in self.data.get("projects", []) if x["id"] == (pid or self.pid)),
            {},
        )

    def error(self, text):
        self.alert.setText(str(text))
        self.alert.setVisible(bool(text))

    def request(self, args, done, payload=None, write=False):
        epoch = self.epoch
        p = C.QProcess(self)
        self.pending.add(p)
        if write:
            self.working = True

        def finish(code, *_):
            if p not in self.pending:
                return
            self.pending.remove(p)
            if write:
                self.working = False
            raw = bytes(
                p.readAllStandardOutput() if code == 0 else p.readAllStandardError()
            )
            try:
                response = json.loads(raw)
            except (ValueError, RecursionError):
                response = {"error": "CORE_UNAVAILABLE"}
                code = 1
            p.deleteLater()
            if (
                code
                and write
                and payload
                and payload.get("op") == "note"
                and response.get("error") == "REVISION_CONFLICT"
            ):
                return self.note_conflict(payload)
            if epoch != self.epoch:
                if write:
                    self.refresh()
                return
            if code:
                if not write and not self.data:
                    self.ready = False
                    self.alert.setText("Core unavailable")
                    self.draw()
                self.error(
                    response.get("error", "CORE_UNAVAILABLE")
                    + "   ·   "
                    + response.get("hint", "Check inputs or refresh / 检查输入或刷新")
                )
            else:
                done(response)

        p.finished.connect(finish)
        p.errorOccurred.connect(
            lambda err: finish(1) if err == C.QProcess.FailedToStart else None
        )
        p.start(
            sys.executable,
            ["-I", "-m", "yulong.cli", "--state-dir", str(self.root), "--json", *args],
        )
        if payload is not None:
            p.write(json.dumps(payload, ensure_ascii=False).encode())
        p.closeWriteChannel()

    def remember(self):
        if not self.ready:
            return
        key = self.pid or "global"
        saved = self.layouts.setdefault(key, {})
        saved.update(
            route=self.route,
            tab=self.tab,
            utility=not self.utility.isHidden(),
            inspector=not self.inspector.isHidden(),
            compact=self.compact,
            selected=self.selection and self.selection["id"],
        )
        if saved["utility"]:
            saved["height"] = self.utility.height()
        if saved["inspector"]:
            saved["width"] = self.inspector.width()
        if self.pid and self.selection:
            saved["resume"] = [self.route, self.tab, self.selection["id"]]
        self.saved_pid = self.pid
        self.persist()

    def persist(self):
        if not self.ready:
            return
        doc = {
            "prefs": self.prefs,
            "layouts": self.layouts,
            "last": getattr(self, "saved_pid", None),
        }
        f = C.QSaveFile(str(self.root / "desktop-layout.json"))
        if f.open(C.QIODevice.WriteOnly):
            f.setPermissions(C.QFile.ReadOwner | C.QFile.WriteOwner)
            raw = json.dumps(doc).encode()
            if f.write(raw) == len(raw) and f.commit():
                return
        self.error("Layout could not be saved")

    def restore(self):
        try:
            p = self.root / "desktop-layout.json"
            if not p.is_symlink() and p.stat().st_size < 1048576:
                d = json.loads(p.read_bytes())
                from .preferences import validated, schedule

                self.prefs = validated(d["prefs"])
                if not isinstance(d["layouts"], dict):
                    raise ValueError
                self.layouts = {
                    k: v
                    for k, v in d["layouts"].items()
                    if isinstance(v, dict)
                    and all(isinstance(v.get(n, 0), int) for n in ("height", "width"))
                    and (
                        not v.get("resume")
                        or isinstance(v["resume"], list)
                        and len(v["resume"]) == 3
                    )
                }
                schedule(self)
                self.theme()
                if self.prefs.get("startup") == "Restore":
                    pid = d.get("last")
                    if pid and self.project(pid):
                        self.pid = pid
                    s = self.layouts.get(self.pid or "global", {})
                    if s.get("route") in (PROJECT if self.pid else GLOBAL):
                        self.route = s["route"]
                        self.tab = s.get("tab", "")
                self.last_global = self.layouts.get("global", {}).get("route", "Home")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def load_layout(self):
        s = self.layouts.get(self.pid or "global", {})
        self.compact = s.get("compact", False)
        self.utility.setVisible(s.get("utility", False))
        if not self.utility.isHidden():
            self.vertical.setSizes(
                [
                    max(200, self.vertical.height() - s.get("height", 240)),
                    s.get("height", 240),
                ]
            )

    def go(self, r, pid=None, tab="", obj=None, history=True):
        if r in PROJECT:
            pid = pid or self.pid
            if not self.project(pid):
                self.error("Project unavailable / 项目不可用")
                return
        else:
            pid = None
        if r not in PAGES:
            return
        self.remember()
        if history:
            self.backstack.append(
                (
                    self.route,
                    self.pid,
                    self.tab,
                    self.selection and self.selection["id"],
                )
            )
            self.forwardstack.clear()
        self.epoch += 1
        changed = self.pid != pid
        self.pid = pid
        self.route = r
        self.tab = tab
        self.selection = None
        if not pid:
            self.last_global = r
        if changed:
            self.load_layout()
        if not self.pin:
            self.inspector.hide()
        self.error("")
        self.draw()
        self.canvas.verticalScrollBar().setValue(0)
        if obj:
            self.select_id(obj)
        self.remember()

    def previous(self, forward=False):
        a, b = (
            (self.forwardstack, self.backstack)
            if forward
            else (self.backstack, self.forwardstack)
        )
        if a:
            b.append(
                (
                    self.route,
                    self.pid,
                    self.tab,
                    self.selection and self.selection["id"],
                )
            )
            self.go(*a.pop(), history=False)

    def open_project(self, pid, resume=False):
        s = self.layouts.get(pid, {})
        if resume and s.get("resume"):
            r, t, o = s["resume"]
            self.go(r, pid, t, o)
        else:
            self.go(
                s.get("route", "Overview"),
                pid,
                s.get("tab", ""),
                s.get("selected") if s.get("inspector") else None,
            )

    def draw(self):
        for layout in [self.top, self.nav, self.content, self.bottom]:
            clear(layout)
        self.table = None
        self.visible_items = []
        self.sidebar.setFixedWidth(
            52 if self.compact else 180 if self.width() <= 1100 else 224
        )
        self.nav.setContentsMargins(*([5 if self.compact else 10] * 4))

        def tool(glyph, fn):
            return self.btn("", fn, "flat", glyph)

        search = self.btn(
            self.trn("Search / commands")
            + "                  "
            + self.prefs.get("search", "Ctrl+K"),
            self.palette,
            "search",
            "Search",
            "palette",
        )
        search.setMaximumWidth(345)
        search.setMinimumWidth(180)
        search.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Fixed)
        put(
            self.top,
            tool("menu", self.toggle_nav),
            label("玉龙  YuLong", "heading"),
            None,
            search,
            None,
            self.btn(
                "Inbox", lambda: self.run_action("Attention Inbox"), "flat", "Inbox"
            ),
            tool("Utility", self.toggle_tools),
            tool("Inspector", self.toggle_info),
            tool("Theme", self.cycle),
        )

        def nav(name, fn=None, glyph=None):
            b = self.btn(
                "" if self.compact else name,
                fn or (lambda: self.go(name)),
                "current" if self.route == name else "nav",
                glyph or name,
                name,
            )
            if self.compact:
                b.setFixedWidth(40)
            self.nav.addWidget(b)

        def section(name):
            if not self.compact:
                put(self.nav, 10, label(" " + self.trn(name).upper(), "section"))

        projects = self.data.get("projects", [])
        if self.pid:
            nav("Global Workspace", lambda: self.go(self.last_global))
            section("Current project")
            if not self.compact:
                pick = W.QComboBox()
                pick.setObjectName("switchProject")
                pick.setMinimumContentsLength(8)
                pick.setSizeAdjustPolicy(
                    W.QComboBox.AdjustToMinimumContentsLengthWithIcon
                )
                for p in projects:
                    pick.addItem(p["name"], p["id"])
                pick.setCurrentIndex(pick.findData(self.pid))
                pick.activated.connect(lambda i: self.open_project(pick.itemData(i)))
                put(self.nav, pick)
            section("Project Space")
            for n in PROJECT:
                nav(n if n != "Environments" else "Resources", lambda n=n: self.go(n))
            if self.route == "Environments":
                self.nav.itemAt(self.nav.count() - 1).widget().setProperty(
                    "role", "current"
                )
        else:
            section("Workspace")
            for n in GLOBAL[:-1]:
                nav(n)
            if projects:
                section("Recent projects")
                for p in [x for x in projects if x.get("state") == "Active"][:8]:
                    nav(
                        ("★ " if p.get("pinned") else "") + p["name"][:19],
                        lambda p=p: self.open_project(p["id"]),
                        "Projects",
                    )
        self.nav.addStretch()
        nav("Settings")
        crumbs = self.btn(
            self.project().get("name", "Global Workspace"),
            lambda: self.go("Overview" if self.pid else "Home"),
            "link",
        )
        display = "Resources" if self.route == "Environments" else self.route
        head = self.row(
            self.btn("‹", self.previous, "flat", key="Back"),
            self.btn("›", lambda: self.previous(True), "flat", key="Forward"),
            crumbs,
            label(" /  " + self.trn(display), "muted"),
            None,
            self.btn("↻", self.refresh, "flat", key="Refresh"),
        )
        self.content.addWidget(head)
        subtitle, actions, tabs = PAGES[self.route]
        self.content.addWidget(
            self.row(
                label(self.trn(display), "title"),
                None,
                *[self.action(a, i == 0) for i, a in enumerate(actions)],
            )
        )
        self.content.addWidget(label(self.trn(subtitle), "muted", True))
        if not self.ready:
            self.content.addWidget(
                label(
                    "Loading …"
                    if not self.alert.text()
                    else "Core unavailable · check the state directory and refresh",
                    "muted",
                )
            )
            if self.route == "Settings":
                self.content.addWidget(
                    label("YuLong 0.0.4 · " + str(self.root), "muted", True)
                )
        else:
            if tabs:
                if self.tab not in tabs:
                    self.tab = tabs[0]
                if self.route != "Knowledge":
                    t = W.QTabBar()
                    t.setExpanding(False)
                    t.setUsesScrollButtons(True)
                    t.setObjectName("sections")
                    for n in tabs:
                        t.addTab(self.trn(n))
                    t.setCurrentIndex(tabs.index(self.tab))
                    t.currentChanged.connect(
                        lambda i: self.go(self.route, self.pid, tabs[i])
                        if i >= 0
                        else None
                    )
                    self.content.addWidget(t)
            if self.data.get("partial"):
                self.content.addWidget(
                    label(
                        "Partial view · "
                        + ", ".join(self.data["partial"])
                        + " · use desk pagination for more",
                        "muted",
                        True,
                    )
                )
            self.render_page()
        self.content.addStretch()
        for text, dest in [
            (("●  Core" if self.ready else "○  Core …"), "Settings"),
            (self.resources_count(), "Resources"),
            (
                str(len(self.active())) + "  " + self.trn("Running Now")
                if self.ready
                else "…",
                "Activity",
            ),
        ]:
            b = self.btn(
                text, lambda d=dest: self.go(d), "ok" if dest == "Settings" else "link"
            )
            b.setStyleSheet("min-height:16px; padding:0 2px;font-size:12px;")
            put(self.bottom, b)
        put(
            self.bottom,
            None,
            label(
                self.project().get("name", self.trn("Global Workspace"))[:24]
                + "    ·    "
                + self.data.get("time", ""),
                "muted",
            ),
        )

    def inspect(self, item):
        self.selection = item
        if item and item.get("kind") == "session" and hasattr(self, "session_view"):
            svc = (
                self.find_item(item.get("service_id"))
                if item.get("service_id")
                else None
            )
            env = (
                self.find_item(item.get("environment_id"))
                if item.get("environment_id")
                else None
            )
            self.session_view.setPlainText(
                "\n".join(
                    [
                        f"Session: {item.get('name')} ({item.get('id')})",
                        f"Project: {self.project(item.get('project_id')).get('name', '—')}",
                        f"Service: {svc['name'] if svc else 'Manual / Unbound'}",
                        f"Environment: {env['workdir'] if env else 'Local / Unbound'}",
                        f"Native ID: {item.get('native_id') or 'None'}",
                        f"Source: {item.get('source', 'manual')} · State: {item.get('state')}",
                        f"Handoff package: {item.get('handoff_ref') or 'None'}",
                        f"Notes: {item.get('notes') or '—'}",
                    ]
                )
            )
        if not self.pin:
            self.inspected = item
            self.fill_details(item)
            if self.inspector.isHidden():
                self.toggle_info()
        self.remember()

    def select_id(self, oid):
        item = next((x for x in self.visible_items if x["id"] == oid), None)
        if item:
            self.inspect(item)
        else:
            self.error("Selection unavailable in this view / 对象不在当前列表")

    def fill_details(self, item):
        clear(self.details)
        put(
            self.details,
            self.row(
                label(self.trn("Inspector").upper(), "section"),
                None,
                self.btn("Unpin" if self.pin else "Pin", self.toggle_pin, "link"),
                self.btn("×", self.toggle_info, "flat"),
            ),
        )
        if item:
            put(
                self.details,
                label(item.get("name", ""), "heading", True),
                label(
                    self.project(item.get("project_id")).get("name", "Global")
                    if item.get("project_id")
                    else "Global",
                    "muted",
                    True,
                ),
            )
            if item.get("kind") == "resource":
                profile = item.get("profile") or {}
                gpu = profile.get("gpu") or {}
                put(
                    self.details,
                    label(
                        "CPU · "
                        + str(profile.get("cpu_count") or "Unknown")
                        + "   /   "
                        + str(item.get("capacity") or "—")
                        + " slots",
                        "bold",
                        True,
                    ),
                    label(
                        "GPU · "
                        + str(gpu.get("source") or "Unknown")
                        + "   "
                        + str(item.get("updated_at") or ""),
                        "muted",
                        True,
                    ),
                )
                if gpu.get("fields"):
                    put(self.details, label(" · ".join(gpu["fields"]), "muted", True))
                for line in gpu.get("snapshot") or ["Unknown"]:
                    put(self.details, label(line, "bold", True))
            self.item_actions(self.details, item)
            put(
                self.details,
                self.btn("Open full detail", lambda: self.full_detail(item)),
            )
            for k, v in item.items():
                if v is None or v == "" or k in ("name", "kind"):
                    continue
                put(
                    self.details,
                    label(k.replace("_", " ").capitalize(), "muted"),
                    label(str(v)[:600], wrap=True),
                )
        else:
            put(self.details, label("Select a row to inspect", "muted"))
        self.details.addStretch()

    def toggle_pin(self):
        self.pin = not self.pin
        self.fill_details(self.inspected)

    def toggle_info(self):
        if self.inspector.isHidden():
            if not self.details.count():
                self.fill_details(None)
            self.inspector.show()
            w = self.layouts.get(self.pid or "global", {}).get("width", 320)
            self.split.setSizes([max(300, self.split.width() - w), w])
        else:
            self.inspector.hide()
            self.pin = False

    def toggle_tools(self):
        self.utility.setVisible(self.utility.isHidden())
        if self.utility.isVisible():
            self.vertical.setSizes([max(200, self.vertical.height() - 240), 240])

    def toggle_nav(self):
        self.compact = not self.compact
        self.draw()

    def cycle(self):
        self.prefs["theme"] = "Light" if self.dark else "Dark"
        self.theme()
        self.draw()
        self.persist()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "utility"):
            self.utility.setMaximumHeight(max(140, int((self.height() - 74) * 0.6)))
            if self.width() < 1100 and not self.pin:
                self.inspector.hide()
            self.sidebar.setFixedWidth(
                52 if self.compact else 180 if self.width() <= 1100 else 224
            )

    def keyPressEvent(self, e):
        if getattr(self.focusWidget(), "pty", False):
            return super().keyPressEvent(e)
        key = G.QKeySequence(e.keyCombination())
        for n, default, fn in [
            ("search", "Ctrl+K", self.palette),
            ("nav", "Ctrl+B", self.toggle_nav),
            ("utility", "Ctrl+J", self.toggle_tools),
        ]:
            if key == G.QKeySequence(self.prefs.get(n, default)):
                fn()
                return
        if e.key() == C.Qt.Key_Escape and self.inspector.isVisible():
            self.toggle_info()
            return
        super().keyPressEvent(e)

    def closeEvent(self, e):
        if self.pending:
            self.error("Waiting for Core …")
            e.ignore()
            return
        if self.prefs.get("close_notice", False) and self.active():
            from .forms import confirm

            if not confirm(
                self,
                "Close Window",
                "Independent jobs continue. A separate workflow window controls new dispatch and must be closed separately. Close the workspace?",
            ):
                e.ignore()
                return
        if not self.close_tools():
            e.ignore()
            return
        self.remember()
        e.accept()
