from .design import W, C, put, label, GLOBAL, PROJECT, PAGES
from .forms import form, confirm, export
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
        if k == "asset":
            return (
                ["Verify locations", "Preview asset", "Add location", "History"]
                if x.get("revision")
                else ["Verify locations", "Transfer"]
            )
        if k == "execution" and x.get("source") == "transfer":
            return (
                ["Start transfer"]
                if x["state"] == "planned"
                else (
                    ["Reconcile transfer", "Resume transfer", "Retry transfer"]
                    if x["state"] in ("running", "interrupted", "failed", "verifying")
                    else []
                )
            )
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
            out = ["View Logs"]
            if x.get("source") == "managed" and x.get("state") in (
                "running",
                "starting",
            ):
                out.append("Cancel execution")
            if not x.get("project_id"):
                out.append("Bind project")
            if x.get("exec_kind") == "Compute":
                out.extend(["Add Metric", "Import Metrics"])
                if x.get("project_id"):
                    out.append("Record finding")
            return out
        if k == "experiment":
            return ["Register Run", "Archive"]
        if k == "service":
            return [
                "Probe service",
                "Record usage",
                "Capability Matrix",
                "Unregister service",
            ]
        if k == "adapter":
            return ["Add Service"]
        if k == "ai_binding":
            return ["Capability Matrix", "Probe service"]
        return []

    def other_action(self, name, x):
        pid = x.get("project_id") or self.pid
        oid = x.get("id")
        base = x.get("revision", 0)
        if name in (
            "Register Asset",
            "Add location",
            "Verify locations",
            "Preview asset",
            "Transfer",
        ) or name.endswith(" transfer"):
            from .assets import action

            return action(self, name, x)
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
                if self.tab == "AI Bindings":
                    return self.run_action("Bind AI Service", x)
                return self.go("Environments", self.pid, "AI Bindings")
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
        if name in ("Workflows", "Managed runs", "Checkpoints", "Migrate"):
            return self.open_legacy_console(
                {"Workflows": 1, "Managed runs": 2}.get(name, 4)
            )
        if name == "Record finding":
            return self.work_action(
                "New Note",
                dict(
                    project_id=pid,
                    name=x["name"] + " · result",
                    category="Finding",
                    source="run",
                    refs=[dict(id=oid)],
                    evidence=oid,
                    body="Observed state · "
                    + x["state"]
                    + "\nProgress · "
                    + str(x.get("progress") or "Unknown"),
                ),
            )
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
                return self.api("resource_slots", dict(id=oid, slots=q["slots"]))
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
                    ("mode", "Mode", ["local"]),
                    ("local_port", "Local port (1024-65535) *"),
                    ("remote_host", "Remote host"),
                    ("remote_port", "Remote port *"),
                ],
                {"mode": "local", "remote_host": "127.0.0.1"},
                "Local forwarding only. Reverse forwarding is unsupported. Process status does not verify the destination.",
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
        if name == "Add Service":
            adapters = [
                (f"{a['id']} · {a['provider']} ({a['state']})", a["id"])
                for a in (self.data.get("adapters") or [])
            ]
            defaults = (
                {
                    "adapter_id": x["id"],
                    "name": x["id"],
                    "executable_path": x.get("executable_path") or "",
                }
                if x.get("kind") == "adapter"
                else {"adapter_id": "l0-external"}
            )
            q = form(
                self,
                name,
                [
                    (
                        "adapter_id",
                        "Adapter *",
                        adapters or [("l0-external", "l0-external")],
                    ),
                    ("name", "Service name *"),
                    ("executable_path", "Executable path (optional)"),
                    ("credential_ref", "Environment variable name only (optional)"),
                    (
                        "auth_state",
                        "Auth status",
                        ["Unknown", "UserManaged", "Authenticated", "Missing"],
                    ),
                ],
                defaults,
                "L0 external/CLI registration only. YuLong never reads third-party token files.",
            )
            if q:
                return self.api(
                    "register_service",
                    q,
                    lambda _: self.go("AI Services", tab="Configured"),
                )
            return
        if name == "Probe service":
            svc = (
                self.find_item(x.get("service_id"))
                if x.get("kind") == "ai_binding"
                else x
            )
            if not svc:
                return self.error("Service not found")
            return self.api(
                "probe_service",
                dict(id=svc["id"], base=svc.get("revision", 0)),
            )
        if name == "Record usage":
            q = form(
                self,
                name,
                [("note", "Manual usage / quota note *")],
                hint="Usage stays Unknown unless manually recorded or explicitly supported.",
            )
            if q:
                return self.api("record_usage", dict(q, id=oid, base=base))
            return
        if name == "Unregister service":
            if confirm(
                self,
                name,
                f"Unregister {x.get('name', oid)}? Existing project sessions remain intact.",
            ):
                return self.api(
                    "unregister_service", dict(id=oid, base=base, confirm=True)
                )
            return
        if name == "Capability Matrix":
            svc = (
                self.find_item(x.get("service_id"))
                if x.get("kind") == "ai_binding"
                else x
            )
            return self.show_capabilities(svc or x)
        if name == "Bind AI Service":
            svcs = [
                (f"{s['name']} · {s['adapter_id']}", s["id"])
                for s in self.data.get("services", [])
                if s.get("state") == "Active"
            ]
            if not svcs:
                return self.error("Register an active AI Service first.")
            q = form(
                self,
                name,
                [
                    ("service_id", "AI Service *", svcs),
                    (
                        "environment_id",
                        "Environment (optional)",
                        self.choices("environments", pid),
                    ),
                    ("mode", "Mode", ["External", "Manual"]),
                    ("name", "Binding label (optional)"),
                ],
                {"mode": "External"},
                "Bindings record explicit tool/environment associations without reading private sessions.",
            )
            if q:
                return self.api(
                    "bind_ai",
                    dict(q, project_id=pid),
                    lambda _: self.go("Environments", pid, "AI Bindings"),
                )
            return
        if name == "Open External":
            return self.open_external_flow(x, pid)
        if name == "Review package":
            pkg = self.find_item(x["handoff_ref"])
            if not pkg or pkg["project_id"] != pid:
                return self.error("Package unavailable")
            export(self, "Handoff · " + pkg["state"], pkg["package"])
            if pkg["state"] == "Prepared" and confirm(
                self,
                "Confirm delivery",
                "I have manually delivered the reviewed package to its intended recipient. YuLong does not send it.",
            ):
                self.api(
                    "confirm_delivery",
                    dict(
                        project_id=pid, id=pkg["id"], base=pkg["revision"], confirm=True
                    ),
                )
            return
        if name == "Handoff":
            return self.handoff_flow(x, pid)
        self.error("Not implemented · " + name)

    def show_capabilities(self, svc):
        from yulong.product.services import CAPABILITIES

        w = W.QDialog(self)
        w.setWindowTitle(f"{self.trn('Capability Matrix')} · {svc.get('name', '')}")
        w.resize(680, 420)
        layout = W.QVBoxLayout(w)
        caps = svc.get("capabilities") or {}
        tbl = W.QTableWidget(len(CAPABILITIES), 5)
        tbl.setObjectName("capability_matrix")
        tbl.setHorizontalHeaderLabels(
            ["Capability", "State", "Source", "Reason", "Checked"]
        )
        tbl.verticalHeader().hide()
        tbl.horizontalHeader().setStretchLastSection(True)
        for i, cap in enumerate(CAPABILITIES):
            c = caps.get(cap) or {}
            for j, val in enumerate(
                [
                    cap,
                    c.get("state", "unknown"),
                    c.get("source", "—"),
                    c.get("reason", "—"),
                    c.get("checked_at", "—"),
                ]
            ):
                tbl.setItem(i, j, W.QTableWidgetItem(str(val)))
        put(
            layout,
            label(
                f"{svc.get('name', '')} ({svc.get('adapter_id', '')} · {svc.get('level', 'L0')})",
                "bold",
            ),
            tbl,
            self.btn("Close", w.accept),
        )
        w.exec()

    def open_external_flow(self, x, pid):
        if not pid:
            return self.error("Open a project first.")
        svcs = self.choices("services")
        q = form(
            self,
            "Open External",
            [
                ("name", "Session name *"),
                ("service_id", "AI Service (blank = Manual)", svcs),
                (
                    "environment_id",
                    "Environment (optional)",
                    self.choices("environments", pid),
                ),
                ("task_id", "Task (optional)", self.choices("tasks", pid)),
                ("launch", "Launch local executable now", "check"),
                ("notes", "Notes", "long"),
            ],
            dict(
                name=(x.get("name") + " (External)")
                if x.get("name")
                else "External Session",
                service_id=x.get("service_id") or "",
                environment_id=x.get("environment_id") or "",
                task_id=x.get("task_id") or "",
                launch=False,
            ),
            "Checks explicit launch capability and asks permission before starting an external tool.",
        )
        if not q:
            return
        svc = self.find_item(q.get("service_id")) if q.get("service_id") else None
        env = (
            self.find_item(q.get("environment_id")) if q.get("environment_id") else None
        )
        cap = (
            (svc.get("capabilities") or {})
            .get("launch", {})
            .get("state", "unsupported")
            if svc
            else "unsupported"
        )
        msg = (
            f"Service: {svc['name'] if svc else 'Manual'}\n"
            f"Executable: {svc.get('executable_path') if svc else '—'}\n"
            f"Workdir: {env.get('workdir') if env else 'Local / Default'}\n"
            f"Launch capability: {cap}\n"
            "Credentials remain user-managed."
        )
        if not confirm(self, "Open External", msg):
            return
        return self.api(
            "launch_session",
            dict(q, project_id=pid, confirm=True),
            lambda r: self.session_result(pid, r),
        )

    def handoff_flow(self, x, pid, edits=None):
        if not pid:
            return self.error("Open a project first.")
        kind = x.get("kind")
        defaults = dict(
            name=("Handoff · " + x["name"]) if x.get("name") else "Handoff Package",
            task_id=(x["id"] if kind == "task" else x.get("task_id") or ""),
            target_service_id=x.get("service_id") or "",
            target_environment_id=x.get("environment_id") or "",
            delivery_mode="manual",
            objective=x.get("name") or "",
            refs=[x["id"]] if kind in ("knowledge", "task") else [],
        )
        src_sid = x["id"] if kind == "session" else ""
        q = form(
            self,
            "Handoff",
            [
                ("name", "Handoff title *"),
                ("task_id", "Task (optional)", self.choices("tasks", pid)),
                (
                    "target_service_id",
                    "Target AI Service (blank = Manual)",
                    self.choices("services"),
                ),
                (
                    "target_environment_id",
                    "Target Environment (optional)",
                    self.choices("environments", pid),
                ),
                (
                    "delivery_mode",
                    "Delivery mode",
                    [
                        ("Manual handoff package", "manual"),
                        ("Launch external session", "launch"),
                    ],
                ),
                ("objective", "Objective *"),
                ("acceptance", "Acceptance criteria", "long"),
                ("completed", "Completed work", "long"),
                ("pending", "Pending work", "long"),
                ("next_actions", "Next actions", "long"),
                ("code_refs", "Code / diff references", "long"),
                ("risks", "Known risks / constraints", "long"),
                ("refs", "Related objects", self.reference_choices(pid)),
            ],
            edits or defaults,
            "Step 1 of 2: Preview compiled context & permission scope before delivery. Source session is preserved.",
            confirm="Preview",
        )
        if not q:
            return

        def show_preview(res):
            import json as _json

            w = W.QDialog(self)
            w.setObjectName("handoff_preview")
            w.setWindowTitle(self.trn("Confirm Handoff"))
            w.resize(680, 540)
            layout = W.QVBoxLayout(w)
            perm = res.get("permission") or {}
            summary = (
                f"Target service: {perm.get('target_service', 'Manual')}\n"
                f"Environment: {perm.get('target_environment', '—')}\n"
                f"Launch capability: {perm.get('launch_capability', 'unsupported')}\n"
                f"Scope: {perm.get('scope', '')}\n"
                f"Digest: {res['digest']} · {res['bytes']} bytes\n"
                f"Executable: {perm.get('executable') or '—'}\n"
                "No context is sent. Use Review package on the new session to export and record delivery."
            )
            box = W.QPlainTextEdit(
                _json.dumps(res["package"], ensure_ascii=False, indent=2)
            )
            box.setReadOnly(True)
            approved = {"ok": False}

            def accept_delivery():
                approved["ok"] = True
                w.accept()

            put(
                layout,
                self.title("Confirm Handoff"),
                label(summary, "muted", True),
                box,
                self.row(
                    None,
                    self.btn("Cancel", w.reject),
                    self.btn("Edit", lambda: w.done(2)),
                    self.btn(
                        "Prepare package"
                        if q["delivery_mode"] == "manual"
                        else "Prepare and open",
                        accept_delivery,
                        "primary",
                    ),
                ),
            )
            choice = w.exec()
            if choice == 2:
                return self.handoff_flow(x, pid, q)
            if choice and approved["ok"]:
                self.api(
                    "deliver_handoff",
                    dict(
                        q,
                        project_id=pid,
                        source_session_id=src_sid,
                        confirm=True,
                        digest=res["digest"],
                    ),
                    lambda d: self.session_result(pid, d),
                )

        self.api(
            "preview_handoff",
            dict(q, project_id=pid, source_session_id=src_sid),
            done=show_preview,
            write=False,
        )

    def session_result(self, pid, r):
        self.go("Work", pid, "Sessions", r["session"]["id"])
        if r.get("error"):
            self.error(r["error"] + " · See Activity for this launch attempt.")

    def open_legacy_console(self, page=1):
        from .console import Window

        win = Window(self.root, self.pid)
        self.children_windows.append(win)
        win.show()
        win.nav.setCurrentRow(page)

    def open_terminal(self, kw=None):
        target = dict(op="terminal_target", **(kw or {"project_id": self.pid}))

        def ready(info):
            if self.utility.isHidden():
                self.toggle_tools()
            self.tabs.setCurrentIndex(0)
            sess = PtySession(self, info["label"], info["argv"], info["cwd"], target)
            idx = self.term_tabs.addTab(sess, info["label"][:28])
            self.term_tabs.setCurrentIndex(idx)

        self.request(
            ["desk"],
            ready,
            target,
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
        self.detached_terms = set()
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
        active.extend(t for t in self.detached_terms if t.is_running())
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
