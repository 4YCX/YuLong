"""User operations, real run lanes and migration evidence."""

from .widgets import (
    W,
    C,
    Grid,
    label,
    field,
    number,
    line,
    ask,
    combo,
    pretty,
    panel,
    local,
    export,
)
from yulong.workspace import TASK, RUN


class Operations:
    def other_pages(self):
        a = self.act
        box = self.section()
        self.search = field("findRun", "筛选名称、资源、状态或 ID")
        self.search.textChanged.connect(self.show_runs)
        box.addLayout(
            line(
                self.search,
                a("观测", "observeRun", self.observe),
                a("日志尾部", "logs", self.logs),
                a("查看产物", "toArtifact", self.to_artifact),
                a("更新声明", "editManual", self.edit_manual),
                a("取消运行", "cancelRun", self.cancel_run, "danger"),
            )
        )
        self.runs = Grid(
            "runs",
            ["资源 / 任务", "步骤 / 目标", "状态", "来源", "观测", "最近观测（本地）"],
        )
        self.runs.setColumnWidth(0, 157)
        self.runs.setColumnWidth(1, 127)
        self.runs.itemSelectionChanged.connect(self.run_detail)
        self.run_info = panel()
        self.run_info.setObjectName("runInfo")
        self.split(box, self.runs, self.run_info)
        box = self.section()
        self.pool = W.QCheckBox("全局池")
        self.pool.setObjectName("globalPool")
        self.pool.toggled.connect(lambda: self.reload())
        box.addLayout(
            line(
                self.pool,
                None,
                a("注册资源", "newResource", self.register),
                a("检查", "inspect", lambda: self.resource_action("inspect")),
                a("刷新连接", "probe", lambda: self.resource_action("refresh")),
                a("槽位预算", "capacity", self.capacity),
                a("历史", "history", self.history),
                a("标记释放", "release", self.release, "danger"),
            )
        )
        self.resources = Grid(
            "resources",
            [
                "别名",
                "上次连接",
                "生命周期",
                "使用 / 容量",
                "保留",
                "运行",
                "位置",
                "最后探测",
            ],
        )
        self.resources.itemSelectionChanged.connect(self.resource_detail)
        self.resource_info = panel()
        self.split(box, self.resources, self.resource_info)
        box.addLayout(
            line(
                label("槽位仅代表声明预算，未登记的外部运行不计入。", "stamp"),
                None,
                a("绑定工作区", "bind", self.bind),
                a("采集快照", "snapshot", self.snapshot),
            )
        )
        box = self.section()
        box.addLayout(
            line(
                label("检查点与副本"),
                None,
                a("登记产物", "registerArtifact", self.add_artifact),
                a("验证副本", "verify", self.verify),
                a("规划迁移", "migrate", self.migrate, "primary"),
            )
        )
        self.artifacts = Grid(
            "artifacts",
            ["产物", "大小 B", "来源", "步骤", "完整性", "恢复验证", "风险 / 位置"],
        )
        self.artifacts.itemSelectionChanged.connect(self.artifact_detail)
        self.transfers = Grid(
            "transfers",
            ["阶段", "状态", "确认 B", "观测 B", "偏移 B", "已发 B", "耗时 ms", "错误"],
        )
        self.transfers.itemSelectionChanged.connect(self.stage_detail)
        self.art_info = panel()
        self.split(box, self.artifacts, self.transfers, self.art_info)
        box.addLayout(
            line(
                a("批准复制 / 重试", "copy", lambda: self.migration_action("copy")),
                a("迁移对账", "syncCopy", lambda: self.migration_action("sync-copy")),
                a(
                    "批准恢复",
                    "resume",
                    lambda: self.migration_action("resume-run"),
                    "primary",
                ),
                None,
                a("核查传输", "checkTransfer", lambda: self.transfer("status")),
                a("直传续传", "resumeTransfer", lambda: self.transfer("resume")),
            )
        )
        box = self.section()
        self.filter = field("findEvent", "筛选对象、审批、状态、ID 或错误码")
        self.filter.textChanged.connect(self.show_events)
        box.addLayout(
            line(
                self.filter,
                a("最新", "latest", self.activity),
                a("更早", "older", self.older),
                a("定位对象", "jump", self.jump),
                a("任务交接", "taskExport", self.task_export),
                a(
                    "执行交接",
                    "handoff",
                    lambda: self.call(
                        ["workflow", "handoff", self.flow["id"]],
                        lambda d: export(self, d, False),
                    ),
                    "primary",
                ),
            )
        )
        self.timeline = Grid("events", ["本地时间", "对象", "事件", "级别", "逻辑 ID"])
        self.timeline.setColumnWidth(0, 148)
        self.timeline.setColumnWidth(2, 150)
        self.timeline.itemDoubleClicked.connect(self.jump)
        self.event_info = panel()
        self.timeline.itemSelectionChanged.connect(
            lambda: self.event_info.setPlainText(pretty(self.timeline.selected()))
        )
        self.split(box, self.timeline, self.event_info)

    def split(self, layout, *panels):
        split = W.QSplitter(C.Qt.Vertical)
        for p in panels:
            split.addWidget(p)
        split.setSizes([260, 190, 170][: len(panels)])
        layout.addWidget(split, 1)

    def snapshots(self):
        return [
            (
                f"{self.alias(self.ids[s['binding_id']]['resource_id'])}  ·  {self.ids[s['binding_id']]['path']}  ·  {s['id'][:8]}",
                s["id"],
            )
            for s in reversed(self.v["snapshots"])
            if self.ids[s["binding_id"]]["resource_id"]
        ]

    def pool_box(self):
        return combo(
            "resourceChoice", [(r["alias"], r["id"]) for r in self.v["resources"]]
        )

    def new_project(self):
        name = field("projectName")
        if ask(self, "新建项目", [("项目名", name)]) and name.text():
            self.call(
                ["project", "add", "--name", name.text()],
                lambda p: self.projects(p["id"]),
            )

    def new_task(self):
        title = field("taskName")
        goal = field("goal")
        if ask(self, "新建任务", [("标题", title), ("目标", goal)]):
            self.call(
                [
                    "task",
                    "add",
                    "--project",
                    self.pid,
                    "--title",
                    title.text(),
                    "--objective",
                    goal.text(),
                ]
            )

    def edit_task(self):
        tid = self.tasks.selected()["id"]
        w = combo("taskState", [(x, x) for x in TASK])
        if ask(
            self, "更新手工任务状态", [("状态", w)], hint="手工记录不解锁工作流依赖。"
        ):
            self.call(["task", "update", tid, "--status", w.currentData()])

    def import_exp(self):
        tid = self.tasks.selected()["id"]
        path, _ = W.QFileDialog.getOpenFileName(
            self, "选择实验定义", "", "JSON (*.json)"
        )
        if path:
            self.call(["experiment", "add", "--task", tid, "--spec", path])

    def manual(self):
        t = self.tasks.selected()
        pool = self.pool_box()
        slots = number("manualSlots", 0, 0)
        agent = field("agentLabel", "外部工具名称")
        if (
            ask(
                self,
                "登记外部运行 · " + t["title"],
                [("资源", pool), ("占用槽位", slots), ("来源", agent)],
                hint="仅记录用户声明。资源为空时请先在计算资源页勾选全局池。",
            )
            and pool.currentData()
        ):
            self.call(
                [
                    "run",
                    "add",
                    "--task",
                    t["id"],
                    "--resource",
                    pool.currentData(),
                    "--slots",
                    str(slots.value()),
                    "--agent",
                    agent.text() or "manual",
                ]
            )

    def edit_manual(self):
        r = self.runs.selected()
        status = combo("manualState", [(x, x) for x in RUN])
        status.setCurrentText(r["status"])
        proof = field("manualProof", "核验引用")
        pct = field("manualProgress", "选填百分比")
        if r["kind"] != "manual":
            return self.note("受管任务只能通过实际观测更新", True)
        if ask(self, "手工声明", [("状态", status), ("进度", pct), ("依据", proof)]):
            args = ["run", "update", r["id"], "--status", status.currentData()]
            if pct.text():
                args += ["--progress", pct.text()]
            if proof.text():
                args += ["--evidence", proof.text()]
            self.call(args)

    def task_runs(self):
        self.nav.setCurrentRow(2)
        self.search.setText(self.tasks.selected()["id"])

    def show_runs(self):
        if not self.v:
            return
        from .console import progress

        rows = []
        for r in sorted(
            self.v["runs"], key=lambda r: r["started_at"] or "", reverse=True
        ):
            status = r["execution_state"] if r["kind"] == "managed" else r["status"]
            values = [
                self.ids[r["task_id"]]["title"],
                progress(r),
                status,
                "manual 声明"
                if r["kind"] == "manual"
                else "恢复"
                if r["migration_id"]
                else "managed",
                r["observation"],
                local(r["last_observed_at"]),
            ]
            if (
                self.search.text().casefold()
                in str(
                    [
                        values,
                        r["id"],
                        r["task_id"],
                        self.alias(r["resource_id"]),
                        r["error_code"],
                    ]
                ).casefold()
            ):
                rows.append((r, values))
        self.runs.show_rows(rows, lambda r: self.alias(r["resource_id"]))
        self.run_detail()

    def run_detail(self):
        r = self.runs.selected()
        if not r:
            self.run_info.clear()
            return
        attempt = next((a for a in self.v["attempts"] if a["run_id"] == r["id"]), None)
        self.run_info.setPlainText(
            pretty(
                dict(
                    resource=self.alias(r["resource_id"]),
                    dispatched=local(r["started_at"]),
                    process_started=local(r["process_started_at"]),
                    ended=local(r["ended_at"]),
                    run=r,
                    attempt=attempt,
                    experiment=self.ids.get(r["experiment_id"]),
                    checkpoint=[
                        c for c in self.v["checkpoints"] if c["run_id"] == r["id"]
                    ],
                    migration=self.ids.get(r["migration_id"]),
                    events="活动时间线按 Run ID 筛选",
                )
            )
        )

    def observe(self):
        r = self.runs.selected()
        if r["kind"] != "managed":
            return self.note("外部运行由用户声明，不主动探测", True)
        a = next(
            (
                a
                for a in self.v["attempts"]
                if a["run_id"] == r["id"] and not a["finished_at"]
            ),
            None,
        )
        self.call(
            ["workflow", "reconcile", a["flow_id"]]
            if a
            else ["run", "refresh", r["id"]]
        )

    def logs(self):
        r = self.runs.selected()

        def show(d):
            text = (
                "已截断 · " if d.get("truncated") else ""
            ) + "私有尾部 · 上限 32 KiB / 200 行"
            ask(self, text, data="\n".join(d["lines"]) or "暂无输出")

        self.call(["run", "logs", r["id"], "--tail", "200"], show)

    def cancel_run(self):
        r = self.runs.selected()
        if r["kind"] != "managed":
            return self.note("无法取消外部进程", True)
        att = next((a for a in self.v["attempts"] if a["run_id"] == r["id"]), None)
        if att and att["finished_at"]:
            return self.note("该尝试已经结束", True)
        if ask(self, "请求受管运行安全退出", data=r, confirm="确认取消"):
            self.call(
                ["workflow", "node-cancel", att["item_id"], "--approve"]
                if att
                else ["run", "cancel", r["id"]]
            )

    def to_artifact(self):
        r = self.runs.selected()
        self.nav.setCurrentRow(4)
        for a in self.v["artifacts"]:
            if a["run_id"] in (r["id"], r["resumed_from_run_id"]) and a["run_id"]:
                self.artifacts.choose(a["id"])
                return

    def register(self):
        name = field("resourceName")
        alias = field("sshAlias")
        if ask(
            self,
            "注册已信任的 SSH 配置",
            [("显示别名", name), ("SSH alias", alias)],
            hint="首次登录及指纹确认请在可信终端进行。这里不接收密码。",
        ):
            self.pool.setChecked(True)
            self.call(
                ["resource", "add", "--alias", name.text(), "--ssh-alias", alias.text()]
            )

    def resource_detail(self):
        r = self.resources.selected()
        if not r:
            self.resource_info.setPlainText(
                "暂无关联资源。勾选全局池，可选择资源并绑定工作区。"
            )
            return
        bindings = [b for b in self.v["bindings"] if b["resource_id"] == r["id"]]
        self.resource_info.setPlainText(
            pretty(
                dict(
                    resource=r,
                    bindings=bindings,
                    snapshots=[
                        s
                        for s in self.v["snapshots"]
                        if s["binding_id"] in {b["id"] for b in bindings}
                    ],
                    tasks=[
                        self.ids[x["task_id"]]["title"]
                        for x in self.v["runs"]
                        if x["resource_id"] == r["id"]
                    ],
                )
            )
        )

    def resource_action(self, action):
        self.call(["resource", action, self.resources.selected()["id"]])

    def history(self):
        self.call(
            ["resource", "history", self.resources.selected()["id"]],
            lambda d: ask(self, "资源历史 · 本机记录", data=d),
        )

    def capacity(self):
        r = self.resources.selected()
        w = number("capacityValue", r["capacity"])
        if ask(
            self,
            "配置声明预算 · " + r["alias"],
            [("槽位", w)],
            hint="预算变化可能导致原计划失效，请重新核验。",
        ):
            self.call(["resource", "capacity", r["id"], "--slots", str(w.value())])

    def release(self):
        r = self.resources.selected()
        if ask(
            self,
            "标记为已释放 · " + r["alias"],
            data=r,
            confirm="确认仅修改本机记录",
            hint="不会释放云实例或终止计费。",
        ):
            self.call(
                ["resource", "mark-released", r["id"], "--reason", "user-confirmed"]
            )

    def bind(self):
        r = self.resources.selected()
        path = field("bindPath", "已授权的远端绝对路径")
        if ask(self, "绑定工作区 · " + r["alias"], [("目录", path)]):
            self.call(
                [
                    "workspace",
                    "bind",
                    "--project",
                    self.pid,
                    "--resource",
                    r["id"],
                    "--path",
                    path.text(),
                ]
            )

    def snapshot(self):
        rid = self.resources.selected()["id"]
        b = combo(
            "bindings",
            [
                (x["path"], x["id"])
                for x in self.v["bindings"]
                if x["resource_id"] == rid
            ],
        )
        exe = field("pythonPath", "远端解释器绝对路径")
        config = field("config", "相对路径，可选")
        package = field("package", "例 torch，可选")
        if (
            ask(
                self,
                "采集已部署环境",
                [
                    ("工作区", b),
                    ("Python", exe),
                    ("配置文件", config),
                    ("包名", package),
                ],
            )
            and b.currentData()
        ):
            args = ["workspace", "snapshot", b.currentData(), "--python", exe.text()]
            if config.text():
                args += ["--config", config.text()]
            if package.text():
                args += ["--package", package.text()]
            self.call(args)

    def add_artifact(self):
        pool = self.pool_box()
        path = field("artifactPath", "已授权远端绝对路径")
        run = combo(
            "artifactRun",
            [("不关联", None)]
            + [
                (self.ids[r["task_id"]]["title"] + " · " + r["id"][:8], r["id"])
                for r in self.v["runs"]
            ],
        )
        if (
            ask(
                self,
                "登记产物并核验摘要",
                [("资源", pool), ("路径", path), ("关联运行", run)],
                hint="计算远端 SHA-256，实体保留在远端。",
            )
            and pool.currentData()
        ):
            self.call(
                [
                    "artifact",
                    "register",
                    "--project",
                    self.pid,
                    "--resource",
                    pool.currentData(),
                    "--path",
                    path.text(),
                    "--hash",
                ]
                + (["--run", run.currentData()] if run.currentData() else [])
            )

    def artifacts_view(self):
        self.by_art = {
            m["artifact_id"]: c for c in self.v["checkpoints"] for m in c["members"]
        }
        rows = []
        for a in self.v["artifacts"]:
            ck = self.by_art.get(a["id"], {})
            locs = self.locations(a)
            risk = (
                "无有效副本"
                if not any(
                    x["status"] == "available" and x["verification_level"] == "hash"
                    for x in locs
                )
                else "单副本风险"
                if ck.get("single_copy_risk") or len(locs) == 1
                else "已记录副本"
            )
            rows.append(
                (
                    a,
                    [
                        a["name"],
                        a["size_bytes"],
                        self.alias(self.ids.get(a["run_id"], {}).get("resource_id")),
                        ck.get("step"),
                        ck.get("byte_integrity"),
                        ck.get("resume_validation"),
                        risk
                        + " · "
                        + ", ".join(self.alias(x["resource_id"]) for x in locs),
                    ],
                )
            )
        self.artifacts.show_rows(rows)
        self.artifact_detail()

    def locations(self, a):
        return [x for x in self.v["locations"] if x["artifact_id"] == a["id"]]

    def source_node(self, c):
        return next(
            n
            for n in self.nodes
            if any(
                a["item_id"] == n["id"] and a["run_id"] == c["run_id"]
                for a in self.v["attempts"]
            )
        )

    def artifact_detail(self):
        a = self.artifacts.selected()
        if not a:
            self.art_info.setPlainText("还没有产物。登记已有产物或等待训练封存检查点。")
            self.transfers.show_rows([])
            return
        c = self.by_art.get(a["id"], {})
        migrations = [
            m for m in self.v["migrations"] if m["checkpoint_id"] == c.get("id")
        ]
        rows = []
        for m in reversed(migrations):
            for s in self.v["steps"]:
                if s["migration_id"] == m["id"]:
                    tr = next(
                        (t for t in self.v["transfers"] if t["id"] == s["transfer_id"]),
                        {},
                    )
                    rows.append(
                        (
                            dict(**s, transfer=tr),
                            [
                                s["kind"],
                                s["status"],
                                tr.get("bytes_confirmed"),
                                tr.get("observed_bytes"),
                                tr.get("verified_prefix_bytes"),
                                tr.get("bytes_sent_this_attempt"),
                                tr.get("elapsed_ms"),
                                tr.get("error_code") or m["last_error"],
                            ],
                        )
                    )
        for t in self.v["transfers"]:
            if t["artifact_id"] == a["id"] and not any(
                x["transfer_id"] == t["id"] for x, _ in rows
            ):
                rows.append(
                    (
                        dict(id=t["id"], transfer=t, transfer_id=t["id"]),
                        [
                            t["mode"],
                            t["status"],
                            t["bytes_confirmed"],
                            t["observed_bytes"],
                            t["verified_prefix_bytes"],
                            t["bytes_sent_this_attempt"],
                            t["elapsed_ms"],
                            t["error_code"],
                        ],
                    )
                )
        self.transfers.show_rows(rows)
        self.art_info.setPlainText(
            pretty(
                dict(
                    checkpoint=c,
                    locations=self.locations(a),
                    artifact=a,
                    migrations=migrations,
                )
            )
        )

    def stage_detail(self):
        s = self.transfers.selected()
        self.art_info.setPlainText(
            pretty(dict(stage=s, migration=self.ids.get(s.get("migration_id"))))
        )

    def verify(self):
        a = self.artifacts.selected()
        c = self.by_art.get(a["id"])
        loc = combo(
            "verifyAt",
            [
                (self.alias(x["resource_id"]) + " · " + x["status"], x["resource_id"])
                for x in self.locations(a)
            ],
        )
        if ask(self, "重新验证副本", [("资源", loc)]) and loc.currentData():
            self.call(
                [
                    "checkpoint" if c else "artifact",
                    "verify",
                    (c or a)["id"],
                    "--resource",
                    loc.currentData(),
                ]
            )

    def migrate(self):
        a = self.artifacts.selected()
        c = self.by_art[a["id"]]
        n = self.source_node(c)
        target = combo(
            "targetWorkspace",
            [
                (self.alias(b["resource_id"]) + " · " + b["path"], b["id"])
                for b in self.v["bindings"]
                if b["resource_id"]
                and b["resource_id"] != self.ids[c["run_id"]]["resource_id"]
            ],
        )
        mode = combo(
            "mode", [("直传 · direct", "direct"), ("显式本机中转 · relay", "relay")]
        )
        config = field("peerConfig", "可选，源机已授权的 SSH 配置路径")
        if (
            ask(
                self,
                "规划迁移 · " + n["key"],
                [("目标工作区", target), ("传输", mode), ("源端配置", config)],
                data=dict(checkpoint=c, locations=self.locations(a)),
                confirm="检查依赖并生成计划",
                hint="仅检查。中转占用本机带宽，不支持偏移续传。",
            )
            and target.currentData()
        ):
            self.call(
                [
                    "workflow",
                    "migrate",
                    n["id"],
                    "--to-workspace",
                    target.currentData(),
                    "--mode",
                    mode.currentData(),
                ]
                + (["--peer-config", config.text()] if config.text() else [])
            )

    def migration_action(self, action):
        c = self.by_art[self.artifacts.selected()["id"]]
        n = self.source_node(c)
        m = self.ids[n["migration_id"]]
        args = [
            "workflow",
            action,
            n["id"],
            "--migration",
            m["id"],
            "--digest",
            m["plan_digest"],
        ]
        if action != "sync-copy":
            title = "批准复制依赖" if action == "copy" else "批准恢复训练"
            detail = dict(
                target=self.alias(m["details"]["resource_id"]),
                workspace=self.ids[m["details"]["workspace"]],
                snapshot=m["snapshot_id"],
                checkpoint=c,
                migration=m,
            )
            hint = (
                "传输将使用网络。relay 经过本机，direct 在远端之间传输。"
                if action == "copy"
                else "保留目标槽位，下一轮调度启动新运行，可能产生费用。"
            )
            if not ask(self, title, data=detail, hint=hint, confirm=title):
                return
            args.append("--approve")
        self.call(args)

    def transfer(self, action):
        t = self.transfers.selected()["transfer"]
        if action == "status":
            self.call(
                ["transfer", "status", t["id"], "--refresh"],
                lambda result: ask(self, "传输观测", data=result),
            )
        elif self.transfers.selected().get("migration_id"):
            self.migration_action("copy")
        elif t["mode"] == "direct" and ask(self, "确认直传续传", data=t):
            self.call(["transfer", "resume", t["id"]])
        else:
            self.note("仅 direct 支持续传")

    def activity(self, before=None):
        args = ["view", "activity", "--project", self.pid]
        if before:
            args += ["--before", str(before)]

        def loaded(data):
            self.events = data["events"]
            self.show_events()

        self.call(args, loaded, read=True)

    def older(self):
        if self.events:
            self.activity(self.events[-1]["seq"])

    def show_events(self):
        term = self.filter.text().casefold()
        self.timeline.show_rows(
            [
                (
                    e,
                    [
                        local(e["timestamp"]),
                        e["entity_type"],
                        e["event_type"],
                        e["severity"],
                        e["entity_id"],
                    ],
                )
                for e in self.events
                if term in str(e).casefold()
            ]
        )
        self.event_info.setPlainText(pretty(self.timeline.selected()))

    def jump(self):
        e = self.timeline.selected()
        if not e:
            return
        self.search.clear()
        for page, table in [
            (0, self.tasks),
            (1, self.node_table),
            (2, self.runs),
            (3, self.resources),
            (4, self.artifacts),
            (4, self.transfers),
        ]:
            if table.choose(e["entity_id"]):
                self.nav.setCurrentRow(page)
                return
        ask(self, "事件详情", data=dict(event=e, object=self.ids.get(e["entity_id"])))

    def task_export(self):
        t = combo("taskExportChoice", [(x["title"], x["id"]) for x in self.v["tasks"]])
        if ask(self, "选择交接范围", [("任务", t)]) and t.currentData():
            self.call(
                ["handoff", "export", "--project", self.pid, "--task", t.currentData()],
                lambda d: export(self, d, False),
            )
