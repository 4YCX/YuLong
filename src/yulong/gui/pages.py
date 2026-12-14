from .design import C
from .design import W, panel, put, label


def value(x, k):
    v = x.get(k)
    if k.endswith("_at") and v:
        return stamp(v)
    return "—" if v is None or v == "" else str(v)


def stamp(text):
    from datetime import datetime

    try:
        return datetime.fromisoformat(text).astimezone().strftime("%m-%d  %H:%M")
    except (ValueError, TypeError):
        return str(text or "")


class Pages:
    def active(self):
        return [
            x
            for x in self.data.get("executions", [])
            if x.get("state", "").lower()
            not in (
                "succeeded",
                "completed",
                "failed",
                "cancelled",
                "canceled",
                "done",
                "opened",
                "planned",
                "unknown",
            )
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
        projects = [p for p in self.data["projects"] if p.get("state") == "Active"]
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
                                stamp(p.get("updated_at")),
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
                            self.resources_count().split(" " + self.trn("Servers"))[0]
                            if self.data.get("resources")
                            else self.trn("Not configured"),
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
                            "GPU inventory",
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
                        label(self.trn(x.get("name", "")[:42]), "bold", True),
                        label(self.trn(str(x.get("state", ""))), "muted"),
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
        if self.route == "Experiments" and self.tab == "Compare":
            return self.compare_page()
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
        if self.route == "Environments" and self.tab == "AI Bindings":
            self.content.addWidget(
                self.row(
                    label(
                        "Project AI bindings remain Explicit/Manual; no silent delegation or credential sharing.",
                        "muted",
                    ),
                    None,
                    self.action("Bind AI Service", True),
                )
            )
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
        t.horizontalHeader().setDefaultSectionSize(123)
        t.setHorizontalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        t.horizontalHeader().setStretchLastSection(True)
        t.setColumnWidth(0, 211)
        if self.route == "AI Services" and self.tab == "Configured":
            for i, size in enumerate((148, 135, 56, 96, 108, 108, 130)):
                t.setColumnWidth(i, size)
        t.verticalHeader().setDefaultSectionSize(
            34 if self.prefs.get("density") == "Compact" else 40
        )
        t.setRowCount(len(rows))
        for i, x in enumerate(rows):
            for j, k in enumerate(cols):
                cell = W.QTableWidgetItem(
                    self.trn(value(x, k))
                    if k in ("state", "mode", "category", "observation", "health")
                    else value(x, k)
                )
                cell.setToolTip(value(x, k)[:1000])
                t.setItem(i, j, cell)
        t.cellClicked.connect(lambda i, j: self.inspect(rows[i]))
        t.cellActivated.connect(lambda i, j: self.open_item(rows[i]))
        if self.route == "Activity" and self.tab != "Events":
            search.textChanged.connect(self.activity_filter)
        else:
            search.textChanged.connect(
                lambda q: [
                    t.setRowHidden(i, q.casefold() not in str(x).casefold())
                    for i, x in enumerate(rows)
                ]
            )
        if not rows:
            choices = {
                "AI Services": (
                    "Add Service",
                    "Register a tool or a manual service. Sign-in is optional.",
                ),
                "Assets": (
                    "Register Asset",
                    "Index a file by reference. The original stays in place.",
                ),
                "Work": (
                    ("New Task" if self.tab == "Tasks" else "New Session"),
                    "Start with a task or a standalone session.",
                ),
                "Resources": (
                    "Connect Server",
                    "Use a trusted SSH profile for your first connection.",
                ),
                "Experiments": (
                    "New Experiment",
                    "Group managed or external runs in an experiment.",
                ),
                "Environments": (
                    "Attach Resource",
                    "Add an existing local or SSH workspace.",
                ),
                "Projects": (
                    "New Project",
                    "Projects can start without Git, servers or AI.",
                ),
            }
            t.setMinimumHeight(44)
            t.setMaximumHeight(48)
            if self.route in choices and self.tab in (
                "Configured",
                "All",
                "Tasks",
                "Sessions",
                "Compute",
                "Experiments",
                "Environments",
                "Active",
            ):
                title, hint = choices[self.route]
                self.content.addWidget(
                    self.card(
                        self.title("No matching records"),
                        label(self.trn(hint), "muted", True),
                        self.row(self.action(title), None),
                    )
                )
                return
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
        if self.route not in ("Activity", "Experiments", "Resources"):
            return []
        widgets = []
        if self.route == "Activity" and self.tab != "Events":
            proj = W.QComboBox()
            proj.setObjectName("filterProject")
            proj.addItem(self.trn("All projects"), "__all__")
            proj.addItem("Unassigned", "__none__")
            for p in self.data.get("projects", []):
                proj.addItem(p["name"], p["id"])
            st = W.QComboBox()
            st.setObjectName("filterState")
            st.addItem("All States", "__all__")
            for s in (
                "Running",
                "Starting",
                "Succeeded",
                "Failed",
                "Paused",
                "Unknown",
                "cancelled",
            ):
                st.addItem(s, s.casefold())

            def apply_filters():
                if not self.table:
                    return
                pv = proj.currentData()
                sv = st.currentData()
                q = self.findChild(W.QLineEdit, "filter")
                txt = q.text().casefold() if q else ""
                for i, x in enumerate(self.visible_items):
                    p_ok = (
                        pv == "__all__"
                        or (pv == "__none__" and not x.get("project_id"))
                        or x.get("project_id") == pv
                    )
                    s_ok = sv == "__all__" or str(x.get("state", "")).casefold() == sv
                    t_ok = txt in str(x).casefold()
                    self.table.setRowHidden(i, not (p_ok and s_ok and t_ok))

            self.activity_filter = lambda *_: apply_filters()
            proj.currentIndexChanged.connect(lambda *_: apply_filters())
            st.currentIndexChanged.connect(lambda *_: apply_filters())
            widgets.extend([proj, st])
        return widgets

    def compare_page(self):
        from .terminal import MetricChart

        runs = self.owned("runs")
        self.visible_items = runs
        if not runs:
            self.content.addWidget(
                self.card(label("No runs available to compare", "muted"))
            )
            return
        lst = W.QListWidget()
        lst.setMaximumHeight(130)
        for r in runs:
            it = W.QListWidgetItem(
                f"{r['name']} · {r.get('executor', '')} · {r.get('state', '')}"
            )
            it.setData(C.Qt.UserRole, r)
            it.setCheckState(C.Qt.Checked if lst.count() < 2 else C.Qt.Unchecked)
            lst.addItem(it)
        smooth = W.QCheckBox(self.trn("Smoothed"))
        warn = label("", "muted", True)
        chart = MetricChart()
        tbl = W.QTableWidget()
        tbl.setColumnCount(5)
        tbl.setHorizontalHeaderLabels(
            ["Run", "Metric", "Latest", "Unit / Split", "Source / Observed"]
        )
        tbl.horizontalHeader().setStretchLastSection(True)
        tbl.setMinimumHeight(160)

        current = {"points": [], "truncated": False}

        def update_cmp():
            picked = [
                lst.item(i).data(C.Qt.UserRole)
                for i in range(lst.count())
                if lst.item(i).checkState() == C.Qt.Checked
            ]
            if not picked:
                chart.set_series([], smooth.isChecked())
                tbl.setRowCount(0)
                warn.setText("Select at least one run")
                return
            series = []
            rows = []
            units = set()
            splits = set()
            all_metrics = current["points"]
            for r in picked:
                res = [m for m in all_metrics if m["run_id"] == r["id"]]
                by_name = {}
                for pt in res:
                    by_name.setdefault(
                        (pt["name"], pt["unit"], pt["split"]), []
                    ).append(pt)
                if not by_name:
                    rows.append((r["name"], "—", "", "—", "Metrics not configured"))
                    continue
                for (mname, _, _), pts in by_name.items():
                    last = pts[-1]
                    u = last.get("unit") or ""
                    sp = last.get("split") or ""
                    if u:
                        units.add((mname, u))
                    if sp:
                        splits.add((mname, sp))
                    series.append(
                        dict(
                            label=f"{r['name'][:12]}:{mname}",
                            points=[(p["step"], p["value"]) for p in pts],
                        )
                    )
                    rows.append(
                        (
                            r["name"],
                            mname,
                            f"{last['value']:.4g} @ {last['step']:g}",
                            f"{u or '—'} / {sp or '—'}",
                            f"{last.get('source', '—')} · {last.get('observed_at', '')}",
                        )
                    )
            msgs = (
                ["Partial series · display limited to 2,000 samples"]
                if current["truncated"]
                else []
            )
            configurations = {
                e["id"]: e.get("config_summary") or e.get("config") or "Unknown"
                for e in self.owned("experiments")
            }
            summaries = [
                r["name"]
                + " · "
                + str(configurations.get(r.get("experiment_id"), "Unknown"))[:500]
                for r in picked
            ]
            config.setPlainText("\n".join(summaries))
            if len({u for _, u in units}) > 1:
                msgs.append("Unit mismatch across runs — do not rank directly")
            if len({sp for _, sp in splits}) > 1:
                msgs.append("Split mismatch across runs")
            warn.setText(" · ".join(msgs))
            chart.set_series(series, smooth.isChecked())
            tbl.setRowCount(len(rows))
            for i, row in enumerate(rows):
                for j, val in enumerate(row):
                    tbl.setItem(i, j, W.QTableWidgetItem(str(val)))

        config = W.QPlainTextEdit()
        config.setReadOnly(True)
        config.setMaximumHeight(110)
        lst.itemChanged.connect(lambda *_: update_cmp())
        smooth.toggled.connect(lambda *_: update_cmp())
        self.content.addWidget(
            self.card(
                self.row(label("Compare Runs", "bold"), None, smooth),
                lst,
                warn,
                chart,
                tbl,
                label("Run configurations", "bold"),
                config,
            )
        )

        def loaded(data):
            current.update(data)
            update_cmp()

        warn.setText(self.trn("Loading …"))
        self.api("compare_metrics", dict(project_id=self.pid), loaded, False)

    def settings_page(self):
        from .preferences import settings

        settings(self)

    def records(self):
        if self.route == "Activity":
            if self.tab == "Events":
                return self.owned("events"), [
                    "name",
                    "state",
                    "entity_id",
                    "updated_at",
                ]
            rows = self.owned("executions")
            if self.tab != "All Executions":
                rows = [x for x in rows if x.get("exec_kind") == self.tab]
            for x in rows:
                x["project_label"] = (
                    self.project(x.get("project_id")).get("name", "—")
                    if x.get("project_id")
                    else "Unassigned"
                )
            return rows, [
                "name",
                "project_label",
                "exec_kind",
                "executor",
                "state",
                "progress",
                "observation",
                "updated_at",
            ]
        if self.route == "Resources":
            if self.tab == "Connections":
                return self.data.get("tunnels", []), [
                    "name",
                    "mode",
                    "bind_addr",
                    "local_port",
                    "remote_host",
                    "remote_port",
                    "state",
                ]
            if self.tab == "Storage":
                return self.data.get("storage", []), [
                    "name",
                    "storage_kind",
                    "path",
                    "state",
                    "writable",
                    "updated_at",
                ]
            rows = self.data.get("resources", [])
            if self.tab == "History":
                rows = [
                    x
                    for x in rows
                    if x.get("lifecycle") != "registered"
                    or x.get("connectivity") in ("offline", "identity_mismatch")
                ]
                return rows, [
                    "name",
                    "lifecycle",
                    "connectivity",
                    "identity_evidence",
                    "updated_at",
                ]
            return rows, [
                "name",
                "connectivity",
                "lifecycle",
                "used",
                "capacity",
                "updated_at",
            ]
        if self.route == "Environments":
            if self.tab == "Resource History":
                envs = [
                    x
                    for x in self.owned("environments")
                    if x.get("state") == "Detached"
                ]
                rels = [
                    x
                    for x in self.data.get("resources", [])
                    if x.get("lifecycle") != "registered"
                ]
                return envs + rels, ["name", "state", "workdir", "updated_at"]
            if self.tab == "AI Bindings":
                return self.owned("ai_bindings"), [
                    "name",
                    "service_name",
                    "adapter_id",
                    "mode",
                    "state",
                    "updated_at",
                ]
            return [e for e in self.owned("environments") if e["state"] == "Active"], [
                "name",
                "workdir",
                "readiness",
                "default",
                "state",
                "updated_at",
            ]
        if self.route == "AI Services":
            if self.tab == "Available adapters":
                return self.data.get("adapters", []), [
                    "name",
                    "provider",
                    "level",
                    "executable_path",
                    "version",
                    "state",
                    "updated_at",
                ]
            rows = [
                dict(
                    s,
                    usage_label=(
                        f"Manual · {(s.get('usage') or {}).get('note')}"
                        if (s.get("usage") or {}).get("state") == "manual"
                        and (s.get("usage") or {}).get("note")
                        else "Unknown"
                    ),
                )
                for s in self.data.get("services", [])
            ]
            return rows, [
                "name",
                "provider",
                "level",
                "health",
                "auth_state",
                "usage_label",
                "updated_at",
            ]
        if self.route == "Experiments" and self.tab == "Runs":
            return self.owned("runs"), [
                "name",
                "executor",
                "state",
                "progress",
                "observation",
                "updated_at",
            ]
        key = {
            "Work": self.tab.lower(),
            "Projects": "projects",
            "Experiments": "experiments",
            "Knowledge": "knowledge",
            "Assets": "assets",
        }[self.route]
        rows = self.owned(key)
        if key == "projects" and self.tab != "All":
            rows = [x for x in rows if x.get("state", "Active") == self.tab]
        if key == "assets":
            from yulong.product.assets import TYPES

            rows = [
                dict(
                    a,
                    location_count=len(a.get("locations", [])),
                    category=next(
                        (
                            cat
                            for cat in TYPES
                            if a["asset_type"].lower().rstrip("s")
                            == cat.lower().rstrip("s")
                        ),
                        "Other",
                    ),
                )
                for a in rows
            ]
            if self.tab != "All":
                rows = [a for a in rows if a["category"] == self.tab]
            return rows, [
                "name",
                "category",
                "state",
                "location_count",
                "size_bytes",
                "sha256",
                "updated_at",
            ]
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
