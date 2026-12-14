from .design import W, put
from .forms import form, confirm, export, read_note
from yulong.product.memory import CATEGORIES
from yulong.product.projects import TRANSITIONS
from yulong.core import uid


class Work:
    def api(self, op, args, done=None, write=True):
        if self.working:
            return
        payload = dict(args, op=op, request_id=uid())

        def received(result):
            if write:
                if hasattr(self, "output_view"):
                    self.output_view.appendPlainText(
                        f"[{op}] {result.get('id', '')} -> {result.get('state', 'ok')}"
                    )
                self.pin = False
                self.inspector.hide()
                self.selection = None
                self.refresh(after=lambda: done(result) if done else None)
            elif done:
                done(result)

        self.request(["desk"], received, payload, write)

    def choices(self, key, pid=None, blank=True):
        return ([("—", "")] if blank else []) + [
            (x["name"] + "  ·  " + x["id"][:6], x["id"])
            for x in self.data.get(key, [])
            if (not pid or x.get("project_id") == pid)
            and x.get("state")
            not in ("Archived", "Unregistered", "Detached", "released", "retired")
        ]

    def reference_choices(self, pid):
        return tuple(
            (k + " · " + n, v)
            for k in ("knowledge", "tasks", "experiments", "assets", "executions")
            for n, v in self.choices(k, pid, False)
        )

    def find_item(self, oid):
        for k in [
            "projects",
            "tasks",
            "sessions",
            "knowledge",
            "executions",
            "assets",
            "experiments",
            "resources",
            "services",
            "environments",
            "packages",
        ]:
            for x in self.data.get(k, []):
                if x["id"] == oid:
                    return x

    def open_item(self, x):
        k = x["kind"]
        pid = x.get("project_id")
        if k == "project":
            return self.open_project(x["id"])
        if k in ("attention", "event"):
            other = self.find_item(x.get("entity_id"))
            if other:
                return self.open_item(other)
            return self.full_detail(x)
        dest = {
            "task": ("Work", "Tasks"),
            "session": ("Work", "Sessions"),
            "knowledge": ("Knowledge", "All"),
            "asset": ("Assets", "All"),
            "execution": ("Activity", "All Executions"),
            "experiment": ("Experiments", "Experiments"),
            "resource": ("Resources", "Compute"),
            "environment": ("Environments", "Environments"),
            "service": ("AI Services", "Configured"),
        }
        if k in dest:
            self.pin = False
            r, t = dest[k]
            self.go(r, pid, t, x["id"])
        else:
            self.full_detail(x)

    def inbox(self):
        w = W.QDialog(self)
        w.setWindowTitle(self.trn("Inbox"))
        w.resize(540, 420)
        layout = W.QVBoxLayout(w)
        tabs = W.QTabWidget()
        put(layout, tabs)
        for title, rows in [
            ("Unread", [r for r in self.data["notifications"] if not r["seen"]]),
            ("All", self.data["notifications"]),
            ("Needs Attention", self.data["attention"]),
        ]:
            lst = W.QListWidget()
            tabs.addTab(lst, self.trn(title))
            for r in rows:
                lst.addItem(
                    r["name"]
                    + "  ·  "
                    + self.project(r.get("project_id")).get("name", "Global")
                    + "  ·  "
                    + r["state"]
                )

            def pick(_, lst=lst, rows=rows):
                if rows and lst.currentRow() >= 0:
                    w.accept()
                    self.pin = False
                    self.inspect(rows[lst.currentRow()])

            lst.itemActivated.connect(pick)
            lst.itemClicked.connect(pick)
            if not rows:
                lst.setPlaceholderText(self.trn("No open attention items")) if hasattr(
                    lst, "setPlaceholderText"
                ) else lst.addItem(self.trn("No open attention items"))
        put(layout, self.btn("Close", w.close))
        w.exec()

    def item_actions(self, layout, x):
        k = x.get("kind")
        names = {
            "project": [
                "Open project",
                "Edit objective",
                "Pin",
                "Restore" if x.get("state") != "Active" else "Archive",
                "Unregister",
                "Export",
            ],
            "task": ["Review", "New Session", "Handoff", "History"],
            "session": ["Link task", "Open External", "Handoff"],
            "knowledge": [
                "Edit note",
                "Compare changes",
                "History",
                "Export",
                "Handoff",
            ],
            "attention": ["Open", "Read", "Snoozed", "Dismissed", "Resolved"],
            "event": ["Open"],
        }.get(k, [])
        if k == "knowledge":
            if x["state"] == "Candidate":
                names += ["Confirm", "Reject", "Defer"]
            if x["state"] == "Confirmed":
                names += ["Supersede"]
        if k == "session" and x.get("handoff_ref"):
            names.append("Review package")
        names += self.extra_actions(x)
        for n in names:
            put(layout, self.action(n, item=x))

    def work_action(self, n, x):
        pid = x.get("project_id", self.pid)
        oid = x.get("id")
        base = x.get("revision", 0)
        common = dict(project_id=pid, id=oid, base=base)
        if n in ("Open project", "Open"):
            return self.open_item(x)
        if n == "Export":
            return export(self, "Private metadata", x)
        if n == "Compare changes":

            def show(diff):
                changes = diff["changes"] or "No content changes"
                for ref, issue in diff["evidence_issues"]:
                    changes += "\n⚠ " + ref + " · " + issue
                export(self, self.trn("Compare changes"), changes)

            return self.api("compare_note", common, show, False)
        if n == "History":
            return self.api(
                "history",
                dict(common, kind=x["kind"]),
                lambda rows: export(self, "Revision history", rows),
                False,
            )
        if n == "Attention Inbox":
            return self.inbox()
        if n in ("Read", "Snoozed", "Dismissed", "Resolved"):
            if n == "Resolved" and not confirm(
                self,
                n,
                "I verified resolution. This will not change the underlying record.",
            ):
                return
            return self.api(
                "attention",
                dict(
                    common,
                    action=n,
                    confirm=True,
                    reason="user verified" if n == "Resolved" else "",
                ),
            )
        if x.get("kind") == "project" and n in (
            "Archive",
            "Restore",
            "Pin",
            "Unregister",
        ):
            if n == "Pin" or confirm(
                self,
                n,
                f"{x['name']}  ·  {sum(r.get('project_id') == pid for r in self.active())} active executions. No files will be deleted. Executions continue.",
            ):
                return self.api(
                    n.lower(),
                    dict(common, confirm=True),
                    lambda _: self.go("Projects", tab="All"),
                )
            return
        if n in ("New Project", "Import Project", "Edit objective"):
            old = x or self.project() if n == "Edit objective" else {}
            q = form(
                self,
                n,
                [
                    ("name", "Project name *"),
                    ("type", "Type", ["General", "AI Research", "Software", "Custom"]),
                    ("objective", "Objective"),
                    ("stage", "Stage"),
                    ("acceptance", "Acceptance"),
                    ("description", "Description", "long"),
                    ("tags", "Tags"),
                    ("next_step", "Next steps"),
                    (
                        "root",
                        "Existing directory or HTTPS repository"
                        + (" *" if n == "Import Project" else ""),
                    ),
                    ("resource_id", "Remote directory on", self.choices("resources")),
                    ("share", "Allow shared directory", "check"),
                ],
                old,
                "Only metadata is indexed. No clone or transfer.",
            )
            if q is None:
                return
            if q["root"] and not confirm(
                self, n, q["root"] + "\nIndex this reference without copying?"
            ):
                return
            return self.api(
                "project",
                dict(
                    q,
                    project_id=old.get("id"),
                    base=old.get("revision"),
                    index_only=True,
                ),
                lambda r: self.go("Overview", r["id"]),
            )
        if n == "New Task":
            if not pid:
                choices = self.choices("projects", blank=False)
                if not choices:
                    return self.work_action("New Project", {})
                pick = form(self, n, [("project", "Project *", choices)])
                if not pick:
                    return
                pid = pick["project"]
            q = form(
                self,
                n,
                [
                    ("name", "Task objective *"),
                    ("state", "State", ["Todo", "Draft"]),
                    ("mode", "Execution mode", ["Manual", "Agent", "External"]),
                    ("acceptance", "Acceptance"),
                    ("owner", "Owner"),
                    ("priority", "Priority"),
                    ("description", "Description", "long"),
                    ("refs", "Related records", self.reference_choices(pid)),
                ],
                hint="Create the task first. Starting a session is a separate action.",
            )
            if q:
                return self.api(
                    "task",
                    dict(q, project_id=pid),
                    lambda r: self.go("Work", pid, "Tasks", r["id"]),
                )
            return
        if n == "Review":
            options = list(
                TRANSITIONS.get(
                    x["state"], ["Todo", "InProgress", "Blocked", "Review", "Canceled"]
                )
            )
            if (
                x.get("mode") == "Manual"
                and not x.get("acceptance")
                and x["state"] in ("Todo", "InProgress")
            ):
                options += ["Done"]
            q = form(
                self,
                n,
                [
                    ("state", "Next state", options),
                    ("reason", "Review or blocker reason"),
                    ("result", "Result", "long"),
                    ("refs", "Evidence", self.reference_choices(pid)),
                ],
                hint="Done creates a candidate from a result. Canceling a task leaves running jobs active.",
            )
            if q:
                return self.api("transition", dict(q, **common, confirm=True))
            return
        if n in ("New Session", "Link task"):
            fields = [("task_id", "Task", self.choices("tasks", pid))]
            if n == "New Session":
                fields = [
                    ("name", "Session name *"),
                    *fields,
                    ("service_id", "External service", self.choices("services")),
                    (
                        "environment_id",
                        "Environment",
                        self.choices("environments", pid),
                    ),
                    ("native_id", "Native session reference"),
                    ("notes", "Manual notes", "long"),
                ]
            q = form(
                self,
                n,
                fields,
                dict(
                    task_id=oid,
                    environment_id=next(
                        (
                            r["id"]
                            for r in self.data["environments"]
                            if r.get("default") and r["project_id"] == pid
                        ),
                        None,
                    ),
                ),
                hint="Record only. No automatic delivery or login.",
            )
            if q:
                return self.api(
                    "link" if n == "Link task" else "session",
                    dict(q, **common),
                    lambda r: self.go("Work", pid, "Sessions", r["id"]),
                )
            return
        if n in ("New Note", "Edit note", "Import note"):
            draft = next(
                (
                    d
                    for d in self.data["drafts"]
                    if d["project_id"] == pid
                    and d["object_id"] == (oid or "")
                    and d["editor"] == "note"
                ),
                {},
            )
            old = (
                read_note(self)
                if n == "Import note"
                else dict(x, refs=[r["id"] for r in x.get("refs", [])])
            )
            if old is None:
                return
            if draft:
                if not confirm(
                    self,
                    n,
                    "Restore private draft? Current revision "
                    + str(base)
                    + " · draft base "
                    + str(draft["base"]),
                ):
                    return
                old = draft["data"]
                common["base"] = draft["base"]
            q = form(
                self,
                n,
                [
                    ("name", "Title *"),
                    ("category", "Type", CATEGORIES),
                    ("state", "Review status", ["Candidate", "Draft"]),
                    ("body", "Markdown *", "body"),
                    ("source", "Source"),
                    ("author", "Author"),
                    ("tags", "Tags"),
                    ("evidence", "Evidence / source version"),
                    ("refs", "Related objects", self.reference_choices(pid)),
                ],
                old,
                "No automatic verification. Confirmed records retain their revision history.",
                protect=True,
            )
            if q and q.pop("_draft", False):
                return self.api(
                    "draft",
                    dict(
                        common, data=q, editor="note", previous=draft.get("updated_at")
                    ),
                )
            if q:
                return self.api(
                    "note",
                    dict(q, **common, draft_at=draft.get("updated_at")),
                    lambda r: self.go("Knowledge", pid, "All", r["id"]),
                )
            return
        if n in ("Confirm", "Reject", "Defer", "Supersede"):
            fields = [("reason", "Review reason *")]
            if n == "Supersede":
                fields.append(
                    (
                        "successor",
                        "Confirmed successor *",
                        self.choices("knowledge", pid),
                    )
                )
            q = form(
                self,
                n,
                fields,
                hint="A review records your assessment, not a scientific proof.",
                confirm=n,
            )
            if q:
                return self.api("review", dict(q, **common, action=n, confirm=True))
            return
        return self.other_action(n, x)

    def note_conflict(self, attempt):
        pid = attempt["project_id"]
        oid = attempt["id"]

        def loaded(rows):
            from difflib import unified_diff

            latest = rows[0]["snapshot"]
            view = W.QDialog(self)
            view.setWindowTitle(self.trn("Edit conflict"))
            view.setObjectName("note_conflict")
            view.resize(680, 490)
            layout = W.QVBoxLayout(view)
            diff = unified_diff(
                latest["body"].splitlines(),
                attempt["body"].splitlines(),
                fromfile="Current · " + latest["name"],
                tofile="My edit · " + attempt["name"],
                lineterm="",
            )
            box = W.QPlainTextEdit("\n".join(diff) or attempt["body"])
            box.setReadOnly(True)
            put(
                layout,
                self.title("Keep both versions"),
                self.title(self.project(pid).get("name", "Project")),
                box,
                self.row(
                    None,
                    self.btn("Cancel", view.reject),
                    self.btn("Save as candidate", view.accept, "primary"),
                ),
            )
            if view.exec():
                q = {
                    k: v
                    for k, v in attempt.items()
                    if k not in ("op", "request_id", "base", "id", "draft_at")
                }
                q.update(
                    source="conflict",
                    state="Candidate",
                    refs=list(dict.fromkeys([oid, *q.get("refs", [])])),
                )
                self.api(
                    "note",
                    q,
                    lambda r: self.go("Knowledge", pid, "Inbox", r["id"])
                    if self.pid == pid
                    else None,
                )
            else:
                self.refresh()

        self.api(
            "history", dict(project_id=pid, id=oid, kind="knowledge"), loaded, False
        )
