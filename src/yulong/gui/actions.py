from .design import W, C, put, label, GLOBAL, PROJECT, PAGES
from .forms import form, confirm
from .terminal import PtySession, show_files_dialog, show_git_dialog
from .work import Work


class Actions(Work):
    def refresh(self, initial=False, after=None):
        self.epoch += 1

        def loaded(rows):
            self.data = rows
            self.ready = True
            if initial:
                self.restore()
                self.load_layout()
            self.error("")
            self.draw()
            if initial:
                s = self.layouts.get(self.pid or "global", {})
                if s.get("selected") and s.get("inspector"):
                    self.select_id(s["selected"])
            if after:
                after()

        self.request(["desk"], loaded, {"op": "view"})

    def run_action(self, name, item=None):
        if name == "Refresh":
            return self.refresh()
        if name == "Resume":
            return self.open_project(self.pid, True)
        return self.work_action(name, item or {})

    def extra_actions(self, x):
        k = x.get("kind")
        if k == "resource":
            return ["Probe", "Set slots", "Open Terminal", "New Tunnel", "Release"]
        if k == "storage":
            return ["Test storage", "Unregister"]
        if k == "tunnel":
            return ["Start tunnel", "Stop tunnel", "Tunnel status"]
        if k == "environment":
            return [
                "Check readiness",
                "Set default",
                "Open Terminal",
                "Open Files",
                "Git Diff",
                "Detach",
            ]
        if k == "execution":
            out = ["View Logs", "Cancel execution"]
            if not x.get("project_id"):
                out.append("Bind project")
            if x.get("exec_kind") == "Compute":
                out.extend(["Add Metric", "Import Metrics"])
            return out
        if k == "experiment":
            return ["Register Run", "Archive"]
        return []

    def other_action(self, name, x):
        pid = x.get("project_id") or self.pid
        oid = x.get("id")
        base = x.get("revision", 0)
        if name == "Connect Server":
            profiles = self.data.get("ssh_profiles") or []
            fields = [
                ("alias", "Display alias *"),
                (
                    "ssh_alias",
                    "SSH config alias",
                    [("— manual host —", ""), *[(p, p) for p in profiles]],
                ),
                ("host", "Host (if no SSH alias)"),
                ("port", "Port (default 22)"),
                ("user", "User"),
                ("identity_file", "Identity file path"),
                ("inspect", "Verify fingerprint & probe now", "check"),
            ]
            q = form(
                self,
                name,
                fields,
                {"inspect": True, "port": "22"},
                "Authenticate in a trusted terminal first. Unknown host keys are rejected.",
            )
            if q:
                return self.api(
                    "connect_server", q, lambda _: self.go("Resources", tab="Compute")
                )
            return
        if name == "Add Storage":
            q = form(
                self,
                name,
                [
                    ("name", "Storage name *"),
                    ("storage_kind", "Kind", ["local", "remote"]),
                    ("resource_id", "Remote resource", self.choices("resources")),
                    ("path", "Absolute path *"),
                ],
                {"storage_kind": "local"},
                "Indexes path without copying data.",
            )
            if q:
                return self.api(
                    "storage", q, lambda _: self.go("Resources", tab="Storage")
                )
            return
        if name in ("Attach Resource", "Bindings"):
            if name == "Bindings":
                return self.go("Environments", self.pid, "Environments")
            q = form(
                self,
                "Attach Resource",
                [
                    ("name", "Environment name *"),
                    (
                        "resource_id",
                        "Resource (blank = local)",
                        self.choices("resources"),
                    ),
                    ("workdir", "Absolute workdir *"),
                    ("python_path", "Python interpreter (optional)"),
                    ("config_path", "Config relative path (optional)"),
                    ("packages", "Packages comma-separated (optional)"),
                    ("role", "Role", ["workspace", "compute", "eval"]),
                ],
                {"role": "workspace"},
                "Existing sessions keep their original environment.",
            )
            if q:
                return self.api(
                    "environment",
                    dict(q, project_id=pid),
                    lambda _: self.go("Environments", pid, "Environments"),
                )
            return
        if name == "Register execution":
            q = form(
                self,
                name,
                [
                    ("name", "Execution name *"),
                    (
                        "project_id",
                        "Project (blank = Unassigned)",
                        self.choices("projects"),
                    ),
                    ("exec_kind", "Kind", ["Compute", "Agent", "Infrastructure"]),
                    ("executor", "Executor label"),
                    ("external_id", "External ID / PID"),
                    ("log_path", "Local log path (optional)"),
                    ("state", "State", ["Running", "Unknown", "Succeeded", "Failed"]),
                ],
                {
                    "project_id": self.pid or "",
                    "exec_kind": "Compute",
                    "state": "Running",
                },
            )
            if q:
                return self.api("execution", q, lambda _: self.go("Activity"))
            return
        if name == "New Experiment":
            q = form(
                self,
                name,
                [
                    ("name", "Experiment name *"),
                    ("task_id", "Task (optional)", self.choices("tasks", pid)),
                    ("hypothesis_ref", "Hypothesis", self.choices("knowledge", pid)),
                    ("tags", "Tags"),
                    ("config", "Config summary", "long"),
                ],
            )
            if q:
                return self.api(
                    "experiment",
                    dict(q, project_id=pid),
                    lambda _: self.go("Experiments", pid, "Experiments"),
                )
            return
        if name == "Register Run":
            q = form(
                self,
                name,
                [
                    ("name", "Run name *"),
                    ("experiment_id", "Experiment", self.choices("experiments", pid)),
                    (
                        "environment_id",
                        "Environment",
                        self.choices("environments", pid),
                    ),
                    ("executor", "Executor / resource"),
                    ("state", "State", ["Running", "Succeeded", "Failed", "Unknown"]),
                    ("log_path", "Local log path (optional)"),
                ],
                {"experiment_id": oid or "", "state": "Running"},
            )
            if q:
                return self.api(
                    "register_run",
                    dict(q, project_id=pid),
                    lambda _: self.go("Experiments", pid, "Runs"),
                )
            return
        if name in ("Workflows", "Managed runs", "Checkpoints"):
            return self.open_legacy_console()
        if name == "Probe":
            return self.api("probe_resource", dict(id=oid))
        if name == "Set slots":
            q = form(
                self,
                name,
                [("slots", "Managed slots (1-64) *")],
                {"slots": str(x.get("capacity", 1))},
            )
            if q:
                return self.api("resource_slots", dict(id=oid, slots=int(q["slots"])))
            return
        if name == "Release":
            if confirm(
                self,
                name,
                f"Mark {x['name']} as released locally?\nNo cloud instance or billing is touched.",
            ):
                return self.api("release_resource", dict(id=oid, confirm=True))
            return
        if name == "Test storage":
            return self.api("test_storage", dict(id=oid, base=base))
        if name == "Unregister":
            if confirm(
                self, name, f"Unregister {x['name']}? Payload files are not deleted."
            ):
                return self.api(
                    "unregister_storage", dict(id=oid, base=base, confirm=True)
                )
            return
        if name == "New Tunnel":
            q = form(
                self,
                name,
                [
                    ("name", "Tunnel name *"),
                    ("mode", "Mode", ["local", "reverse"]),
                    ("local_port", "Local port (1024-65535) *"),
                    ("remote_host", "Remote host"),
                    ("remote_port", "Remote port *"),
                ],
                {"mode": "local", "remote_host": "127.0.0.1"},
                "Binds 127.0.0.1 only. Does not alter system proxy.",
            )
            if q:
                return self.api(
                    "tunnel",
                    dict(q, action="create", resource_id=oid),
                    lambda _: self.go("Resources", tab="Connections"),
                )
            return
        if name in ("Start tunnel", "Stop tunnel", "Tunnel status"):
            act = {
                "Start tunnel": "start",
                "Stop tunnel": "stop",
                "Tunnel status": "status",
            }[name]
            if act in ("start", "stop") and not confirm(
                self,
                name,
                f"{name}: {x['bind_addr']}:{x['local_port']} <-> {x['remote_host']}:{x['remote_port']}",
            ):
                return
            return self.api("tunnel", dict(id=oid, base=base, action=act, confirm=True))
        if name == "Check readiness":
            return self.api("readiness", dict(project_id=pid, id=oid, base=base))
        if name == "Set default":
            return self.api("default_env", dict(project_id=pid, id=oid, base=base))
        if name == "Detach":
            if confirm(
                self,
                name,
                f"Detach {x['name']}? Remote directories and history are kept.",
            ):
                return self.api(
                    "detach_env", dict(project_id=pid, id=oid, base=base, confirm=True)
                )
            return
        if name == "Open Terminal":
            kw = (
                {"environment_id": oid, "project_id": pid}
                if x.get("kind") == "environment"
                else {"resource_id": oid, "project_id": pid}
            )
            return self.open_terminal(kw)
        if name == "Open Files":
            return show_files_dialog(
                self, f"Files · {x.get('name', '')}", {"environment_id": oid}
            )
        if name == "Git Diff":
            return show_git_dialog(
                self, f"Git · {x.get('name', '')}", {"environment_id": oid}
            )
        if name == "Bind project":
            q = form(
                self,
                name,
                [("project_id", "Project *", self.choices("projects", blank=False))],
            )
            if q:
                return self.api(
                    "bind_execution",
                    dict(id=oid, base=base, project_id=q["project_id"]),
                )
            return
        if name == "View Logs":
            return self.open_logs(x)
        if name == "Cancel execution":
            if confirm(
                self,
                name,
                f"Request cancellation for {x.get('name', oid)}?\nExternal runs will be rejected.",
            ):
                return self.api("cancel_execution", dict(id=oid, confirm=True))
            return
        if name == "Add Metric":
            q = form(
                self,
                name,
                [
                    ("name", "Metric name *"),
                    ("step", "Step *"),
                    ("value", "Value *"),
                    ("unit", "Unit"),
                    ("split", "Split"),
                ],
            )
            if q:
                return self.api("ingest_metrics", dict(q, project_id=pid, run_id=oid))
            return
        if name == "Import Metrics":
            path, _ = W.QFileDialog.getOpenFileName(
                self, "Select JSONL metrics", "", "JSONL (*.jsonl *.json)"
            )
            if path:
                return self.api(
                    "ingest_metrics", dict(project_id=pid, run_id=oid, path=path)
                )
            return
        if name == "Archive" and x.get("kind") == "experiment":
            if confirm(self, name, f"Archive {x['name']}? Active runs continue."):
                return self.api(
                    "experiment",
                    dict(action="archive", project_id=pid, id=oid, base=base),
                )
            return
        self.error("Not implemented · " + name)

    def open_legacy_console(self):
        from .console import Window

        win = Window(self.root)
        self.children_windows.append(win)
        win.show()
        if self.pid:
            win.projects(self.pid)

    def open_terminal(self, kw=None):
        def ready(info):
            if self.utility.isHidden():
                self.toggle_tools()
            self.tabs.setCurrentIndex(0)
            sess = PtySession(self, info["label"], info["argv"], info["cwd"])
            idx = self.term_tabs.addTab(sess, info["label"][:28])
            self.term_tabs.setCurrentIndex(idx)

        self.request(
            ["desk"],
            ready,
            dict(op="terminal_target", **(kw or {"project_id": self.pid})),
        )

    def open_logs(self, x):
        def loaded(res):
            if self.utility.isHidden():
                self.toggle_tools()
            self.tabs.setCurrentIndex(1)
            box = W.QWidget()
            v = W.QVBoxLayout(box)
            v.setContentsMargins(4, 4, 4, 4)
            txt = W.QPlainTextEdit("\n".join(res["lines"]) or "(no log lines)")
            txt.setReadOnly(True)
            pause = W.QCheckBox("Pause scroll")
            src = label(
                f"{x.get('name', x['id'])} · {res.get('source', '')}"
                + (" · truncated" if res.get("truncated") else ""),
                "muted",
            )
            put(
                v,
                self.row(
                    src,
                    None,
                    pause,
                    self.btn("Refresh", lambda: self.open_logs(x), "link"),
                ),
                txt,
            )
            idx = self.log_tabs.addTab(box, x.get("name", x["id"])[:22])
            self.log_tabs.setCurrentIndex(idx)

        self.request(["desk"], loaded, dict(op="run_logs", id=x["id"], tail=200))

    def full_detail(self, x):
        w = W.QDialog(self)
        w.resize(660, 480)
        layout = W.QVBoxLayout(w)
        v = W.QPlainTextEdit()
        v.setReadOnly(True)
        v.setPlainText("\n\n".join(f"{k}    {v}" for k, v in x.items()))
        put(layout, self.title(x["name"]), v, self.btn("Close", w.accept))
        w.exec()

    def palette(self):
        w = W.QDialog(self)
        w.setWindowTitle(self.trn("Search / commands"))
        w.resize(560, 460)
        layout = W.QVBoxLayout(w)
        q = W.QLineEdit()
        lst = W.QListWidget()
        put(layout, q, lst)
        q.setPlaceholderText(self.trn("Search / commands"))
        choices = [
            (
                self.trn(n) + "   ·   " + self.trn("Global Workspace"),
                lambda n=n: self.go(n),
            )
            for n in GLOBAL
        ]
        if self.pid:
            choices.extend(
                (
                    self.trn(n) + "   ·   " + self.project()["name"],
                    lambda n=n: self.go(n),
                )
                for n in PROJECT
            )
        choices.extend(
            (self.trn(n) + "   ·   Action", lambda n=n: self.run_action(n))
            for n in dict.fromkeys(PAGES["Home"][1] + PAGES[self.route][1])
        )
        for k in [
            "projects",
            "tasks",
            "knowledge",
            "assets",
            "resources",
            "experiments",
        ]:
            for x in self.data.get(k, []):
                choices.append(
                    (
                        x["name"]
                        + "    ·    "
                        + k
                        + "    "
                        + self.project(x.get("project_id")).get("name", ""),
                        lambda x=x: self.open_item(x),
                    )
                )

        def update(txt):
            lst.clear()
            for i, (n, fn) in enumerate(choices):
                if txt.casefold() in n.casefold():
                    it = W.QListWidgetItem(n)
                    it.setData(C.Qt.UserRole, i)
                    lst.addItem(it)
            lst.setCurrentRow(0)

        q.textChanged.connect(update)
        update("")
        lst.itemActivated.connect(w.accept)
        q.returnPressed.connect(w.accept)
        old = q.keyPressEvent

        def key(e):
            if e.key() in (C.Qt.Key_Down, C.Qt.Key_Up):
                lst.setCurrentRow(
                    max(
                        0,
                        min(
                            lst.count() - 1,
                            lst.currentRow() + (1 if e.key() == C.Qt.Key_Down else -1),
                        ),
                    )
                )
            else:
                old(e)

        q.keyPressEvent = key
        if w.exec() and lst.currentItem():
            choices[lst.currentItem().data(C.Qt.UserRole)][1]()

    def setup_tools(self):
        self.tabs = W.QTabWidget()
        term_box = W.QWidget()
        tl = W.QVBoxLayout(term_box)
        tl.setContentsMargins(0, 0, 0, 0)
        self.term_tabs = W.QTabWidget()
        self.term_tabs.setTabsClosable(True)

        def close_term(idx):
            sess = self.term_tabs.widget(idx)
            if isinstance(sess, PtySession) and sess.is_running():
                if not confirm(
                    self,
                    "Close Terminal",
                    f"{sess.title} is still running. Terminate terminal?",
                ):
                    return
            if isinstance(sess, PtySession):
                sess.terminate()
            self.term_tabs.removeTab(idx)

        self.term_tabs.tabCloseRequested.connect(close_term)
        put(
            tl,
            self.row(
                label("PTY Terminal · bound tabs keep their host & workdir", "muted"),
                None,
                self.btn("+ Terminal", lambda: self.open_terminal(), "link"),
            ),
            self.term_tabs,
        )
        self.log_tabs = W.QTabWidget()
        self.log_tabs.setTabsClosable(True)
        self.log_tabs.tabCloseRequested.connect(self.log_tabs.removeTab)
        self.output_view = W.QPlainTextEdit()
        self.output_view.setReadOnly(True)
        self.session_view = W.QPlainTextEdit("No active agent session view")
        self.session_view.setReadOnly(True)
        self.tabs.addTab(term_box, self.trn("Terminal"))
        self.tabs.addTab(self.log_tabs, self.trn("Logs"))
        self.tabs.addTab(self.output_view, self.trn("Output"))
        self.tabs.addTab(self.session_view, self.trn("Sessions"))
        self.tabs.setCornerWidget(self.btn("×", self.toggle_tools, "flat"))
        put(self.tools, self.tabs)

    def close_tools(self):
        active = [
            self.term_tabs.widget(i)
            for i in range(self.term_tabs.count())
            if isinstance(self.term_tabs.widget(i), PtySession)
            and self.term_tabs.widget(i).is_running()
        ]
        if active and not confirm(
            self,
            "Close Window",
            f"{len(active)} active terminal tab(s) running. Close window? Independent remote jobs continue.",
        ):
            return False
        for i in range(self.term_tabs.count()):
            w = self.term_tabs.widget(i)
            if isinstance(w, PtySession):
                w.terminate()
        return True
