from .design import C
from .design import W, panel, put, label


def value(x, k):
    v = x.get(k)
    return "—" if v is None or v == "" else str(v)


class Pages:
    def active(self):
        return [
            x
            for x in self.data.get("executions", [])
            if x.get("state", "").lower()
            not in ("succeeded", "completed", "failed", "cancelled", "canceled", "done")
        ]

    def resources_count(self):
        r = [
            x
            for x in self.data.get("resources", [])
            if x.get("lifecycle") == "registered"
        ]
        return (
            f"{sum(x.get('connectivity') == 'online' for x in r)} / {len(r)} "
            + self.trn("Servers")
            if r
            else self.trn("Servers") + " · " + self.trn("Not configured")
        )

    def card(self, *items):
        w, layout = panel(margin=16, role="card")
        put(layout, *items)
        return w

    def section(self, title, link=None, fn=None):
        self.content.addWidget(
            self.row(
                self.title(title), None, *([self.btn(link, fn, "link")] if fn else [])
            )
        )

    def home(self):
        projects = [p for p in self.data["projects"] if p.get("state") != "Archived"]
        self.section("Continue Working", "All projects", lambda: self.go("Projects"))
        if not projects:
            self.content.addWidget(
                self.card(
                    self.row(
                        self.title("No projects yet"),
                        None,
                        self.action("Import Project"),
                        self.action("New Project", True),
                    )
                )
            )
        for i, p in enumerate(projects[:3]):

            def op(p=p):
                return self.open_project(p["id"])

            self.content.addWidget(
                self.card(
                    self.row(
                        label(p["name"][:45], "heading"),
                        None,
                        self.btn("Open project", op, "link"),
                        self.btn(
                            "Resume",
                            lambda p=p: self.open_project(p["id"], True),
                            "primary",
                        )
                        if not i
                        else 0,
                    ),
                    label(
                        "  ·  ".join(
                            str(v)
                            for v in [
                                p.get("stage"),
                                p.get("objective"),
                                p.get("updated_at"),
                            ]
                            if v
                        )[:180],
                        "muted",
                        True,
                    ),
                )
            )
        self.section(
            "Needs Attention", "Inbox", lambda: self.run_action("Attention Inbox")
        )
        self.content.addWidget(
            self.summary(self.data.get("attention", []), "No open attention items")
        )
        self.section("Running Now", "View activity", lambda: self.go("Activity"))
        self.content.addWidget(self.summary(self.active(), "No active executions"))
        self.section("Infrastructure")
        services = [
            x for x in self.data.get("services", []) if x.get("state") != "Archived"
        ]
        self.content.addWidget(
            self.row(
                *[
                    self.card(
                        label(self.trn(n), "muted"),
                        self.btn(v, lambda r=r: self.go(r), "link", key=n),
                    )
                    for n, v, r in [
                        (
                            "Servers",
                            self.resources_count().split(" Servers")[0],
                            "Resources",
                        ),
                        (
                            "AI Services",
                            f"{sum(x.get('health') == 'Ready' for x in services)} / {len(services)}"
                            if services
                            else self.trn("Not configured"),
                            "AI Services",
                        ),
                        (
                            "GPU Usage",
                            self.data.get("gpu", self.trn("Unknown")),
                            "Resources",
                        ),
                    ]
                ]
            )
        )

    def summary(self, items, empty="No matching records"):
        return (
            self.card(
                *[
                    self.row(
                        label(x.get("name", "")[:42], "bold", True),
                        label(str(x.get("state", "")), "muted"),
                        None,
                        self.btn("Review", lambda x=x: self.inspect(x), "link"),
                    )
                    for x in items[:3]
                ]
            )
            if items
            else self.card(label(self.trn(empty), "muted"))
        )

    def overview(self):
        p = self.project()
        self.content.addWidget(
            self.card(
                self.title("Objective & Stage"),
                label(p.get("objective") or p["name"], "heading", True),
                label(
                    " · ".join(
                        filter(
                            None,
                            [p.get("stage"), p.get("acceptance"), p.get("updated_at")],
                        )
                    ),
                    "muted",
                    True,
                ),
            )
        )
        blocks = []
        for n, key, r in [
            ("Continue / Next Steps", "tasks", "Work"),
            ("Needs Attention", "attention", "Activity"),
            ("Active Work & Runs", "executions", "Experiments"),
            ("Resource Readiness", "environments", "Environments"),
            ("Recent Findings & Assets", "knowledge", "Knowledge"),
            ("Recent Activity", "events", "Activity"),
        ]:
            entries = [
                x for x in self.data.get(key, []) if x.get("project_id") == self.pid
            ]
            if key == "knowledge":
                entries += self.owned("assets")
            if key == "executions":
                entries = [x for x in entries if x in self.active()]
            blocks.append(
                self.card(
                    self.row(
                        self.title(n),
                        None,
                        self.btn("Open", lambda r=r: self.go(r), "link"),
                    ),
                    *[
                        self.btn(x["name"][:36], lambda x=x: self.inspect(x), "link")
                        for x in entries[:2]
                    ]
                    or [label("—", "muted")],
                )
            )
        for i in range(0, 6, 2):
            self.content.addWidget(self.row(*blocks[i : i + 2]))

    def owned(self, key):
        return [
            x
            for x in self.data.get(key, [])
            if not self.pid or x.get("project_id") == self.pid
        ]

    def render_page(self):
        if self.route == "Home":
            return self.home()
        if self.route == "Overview":
            return self.overview()
        if self.route == "Settings":
            return self.settings_page()
        rows, cols = self.records()
        self.visible_items = rows
        if self.tab == "Tasks" or self.route == "Projects":
            key = "board" if self.tab == "Tasks" else "grid"

            def toggle():
                self.prefs[key] = not self.prefs.get(key, False)
                self.persist()
                self.draw()

            self.content.addWidget(
                self.row(
                    None,
                    self.btn(
                        "List" if self.prefs.get(key) else key.title(), toggle, "link"
                    ),
                )
            )
            if self.prefs.get(key) and rows:
                if key == "board":
                    return self.board(rows)
                for i in range(0, len(rows), 2):
                    self.content.addWidget(
                        self.row(
                            *[
                                self.card(
                                    self.btn(
                                        x["name"][:30],
                                        lambda x=x: self.inspect(x),
                                        "link",
                                    ),
                                    label(x.get("objective", "")[:100], "muted", True),
                                    label(x["updated_at"], "muted"),
                                )
                                for x in rows[i : i + 2]
                            ]
                        )
                    )
                return
        search = W.QLineEdit()
        search.setPlaceholderText(self.trn("Search") + " …")
        search.setObjectName("filter")
        self.content.addWidget(self.row(search, *self.filters()))
        self.table = W.QTableWidget()
        t = self.table
        t.setObjectName("records")
        t.setColumnCount(len(cols))
        t.setHorizontalHeaderLabels(
            [self.trn(c.replace("_", " ").capitalize()) for c in cols]
        )
        t.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        t.setSelectionMode(W.QAbstractItemView.SingleSelection)
        t.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        t.verticalHeader().hide()
        t.setShowGrid(False)
        t.setWordWrap(False)
        t.setMinimumHeight(265)
        t.horizontalHeader().setDefaultSectionSize(165)
        t.horizontalHeader().setStretchLastSection(True)
        t.setColumnWidth(0, 245)
        t.verticalHeader().setDefaultSectionSize(
            34 if self.prefs.get("density") == "Compact" else 40
        )
        t.setRowCount(len(rows))
        for i, x in enumerate(rows):
            for j, k in enumerate(cols):
                cell = W.QTableWidgetItem(value(x, k))
                cell.setToolTip(value(x, k)[:1000])
                t.setItem(i, j, cell)
        t.cellClicked.connect(lambda i, j: self.inspect(rows[i]))
        t.cellActivated.connect(lambda i, j: self.open_item(rows[i]))
        search.textChanged.connect(
            lambda q: [
                t.setRowHidden(i, q.casefold() not in str(x).casefold())
                for i, x in enumerate(rows)
            ]
        )
        if self.route == "Knowledge":
            from .design import PAGES

            left, layout = panel(margin=8, space=1, role="card")
            put(layout, self.title("Collections"))
            for tab in PAGES["Knowledge"][2]:
                put(
                    layout,
                    self.btn(
                        tab,
                        lambda tab=tab: self.go("Knowledge", self.pid, tab),
                        "current" if tab == self.tab else "nav",
                    ),
                )
            self.content.addWidget(self.row(left, t))
        else:
            self.content.addWidget(t)
        if not rows:
            self.content.addWidget(label(self.trn("No matching records"), "muted"))

    def filters(self):
        return []

    def settings_page(self):
        self.content.addWidget(
            self.card(self.title(self.tab), self.btn("Theme", self.cycle))
        )

    def records(self):
        key = {
            "Work": self.tab.lower(),
            "Projects": "projects",
            "Resources": "resources",
            "Activity": "executions",
            "AI Services": "services",
            "Environments": "environments",
            "Experiments": "experiments",
            "Knowledge": "knowledge",
            "Assets": "assets",
        }[self.route]
        rows = self.owned(key)
        if key == "projects" and self.tab != "All":
            rows = [x for x in rows if x.get("state", "Active") == self.tab]
        if key == "knowledge":
            from yulong.product.memory import CATEGORIES
            from .design import PAGES

            names = dict(zip(PAGES["Knowledge"][2][2:], CATEGORIES))
            if self.tab == "Inbox":
                rows = [x for x in rows if x["state"] == "Candidate"]
            if self.tab in names:
                rows = [x for x in rows if x["category"] == names[self.tab]]
            return rows, [
                "name",
                "category",
                "state",
                "source",
                "revision",
                "updated_at",
            ]
        if key == "projects":
            return rows, ["name", "objective", "stage", "active_tasks", "updated_at"]
        if key == "tasks":
            return rows, ["name", "state", "mode", "owner", "priority", "updated_at"]
        if key == "sessions":
            return rows, ["name", "state", "source", "native_id", "updated_at"]
        return rows, ["name", "state", "updated_at"]

    def board(self, rows):
        from yulong.product.projects import TRANSITIONS
        from .forms import form

        owner = self

        class Column(W.QListWidget):
            def dropEvent(self, event):
                src = event.source()
                if not isinstance(src, Column) or not src.currentItem():
                    return
                x = src.currentItem().data(C.Qt.UserRole)
                dest = self.objectName()
                event.ignore()
                if dest == x["state"]:
                    return
                q = form(
                    owner,
                    "Review",
                    [("reason", "Reason *"), ("result", "Result", "long")],
                    hint=x["name"]
                    + " → "
                    + dest
                    + " · No running jobs will be stopped.",
                )
                if q:
                    owner.api(
                        "transition",
                        dict(
                            q,
                            id=x["id"],
                            project_id=x["project_id"],
                            base=x["revision"],
                            state=dest,
                            confirm=True,
                        ),
                    )

        content, layout = panel(True)
        for state in TRANSITIONS:
            lane = Column()
            lane.setObjectName(state)
            lane.setMinimumWidth(172)
            lane.setMinimumHeight(320)
            lane.setDragDropMode(W.QAbstractItemView.DragDrop)
            lane.setDefaultDropAction(C.Qt.CopyAction)
            lane.itemClicked.connect(
                lambda item: self.inspect(item.data(C.Qt.UserRole))
            )
            for x in rows:
                if x["state"] == state:
                    it = W.QListWidgetItem(x["name"])
                    it.setData(C.Qt.UserRole, x)
                    lane.addItem(it)
            put(layout, self.card(label(state, "bold"), lane))
        self.content.addWidget(content)
