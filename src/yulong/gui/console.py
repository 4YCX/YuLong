"""Project console, scoped controller and nonblocking domain-service bridge."""

import json
import sys
from pathlib import Path
from .widgets import (
    W,
    C,
    button,
    line,
    combo,
    fill,
    label,
    Grid,
    field,
    panel,
    ask,
    pretty,
    clean,
    local,
    export,
    STYLE,
)
from .graph import Diagram, Editor
from .operations import Operations

PAGES = ["项目概览", "工作流", "运行记录", "计算资源", "产物与恢复", "活动时间线"]
GUIDE = {
    "DEPENDENCY_UNMET": "先完成上游",
    "RESOURCE_CAPACITY": "等待槽位或调整预算",
    "MAX_PARALLEL": "等待并行额度",
    "MANUAL_APPROVAL": "核实证据后通过门控",
    "SEGMENT_COMPLETE": "打开产物，规划迁移",
    "COPY_APPROVAL_REQUIRED": "审核复制目标",
    "RESUME_APPROVAL_REQUIRED": "核验后批准恢复",
    "PAUSED": "继续派发",
    "APPROVAL_REQUIRED": "核对计划并批准",
    "START_REQUIRED": "启动执行",
    "PLAN_STALE": "目标已变化，重新规划",
    "HOST_IDENTITY_MISMATCH": "停止操作，重新核实身份",
    "AUTH_REQUIRED": "在可信终端完成认证",
    "CONTROLLER_BUSY": "已有控制器操作，请稍后对账",
    "RESOURCE_DENIED": "资源禁访，保留上次观测",
    "OBSERVATION_UNKNOWN": "请先恢复连接并对账",
}


def progress(r):
    if r["kind"] == "manual":
        return "手工声明" if r["progress"] is None else f"声明 {r['progress']}%"
    if r["step"] is None or not r["target_steps"]:
        return "未知"
    prefix = "上次 " if r["observation"] in ("stale", "unknown") else ""
    return f"{prefix}{r['step']} / {r['target_steps']}"


class Window(Operations, W.QMainWindow):
    def __init__(self, root, project=None):
        super().__init__()
        self.root = str(Path(root).absolute())
        self.restore_execution = None
        self.v = {}
        self.flow = {}
        self.nodes = []
        self.events = []
        self.epoch = 0
        self.actions = []
        self.pending = set()
        self.busy = False
        self.closing = False
        self.timer = C.QTimer(self)
        self.timer.setInterval(2500)
        self.timer.timeout.connect(self.tick)
        self.setWindowTitle("YuLong 玉龙   /   Personal AI Infrastructure")
        self.setStyleSheet(STYLE)
        self.setMinimumSize(1000, 650)
        self.resize(1300, 835)
        root_widget = W.QWidget()
        self.setCentralWidget(root_widget)
        layout = W.QHBoxLayout(root_widget)
        layout.setContentsMargins(0, 0, 0, 0)
        rail = W.QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(158)
        layout.addWidget(rail)
        left = W.QVBoxLayout(rail)
        left.setContentsMargins(12, 23, 12, 20)
        left.addWidget(label("  YuLong", "logo"))
        left.addWidget(label("     玉龙   /   03", "caption"))
        left.addSpacing(28)
        self.nav = W.QListWidget()
        self.nav.setObjectName("nav")
        self.nav.addItems([f"0{i}   {name}" for i, name in enumerate(PAGES, 1)])
        left.addWidget(self.nav)
        left.addWidget(label("   私有本机视图\n   v0.0.4", "caption"))
        main = W.QVBoxLayout()
        layout.addLayout(main, 1)
        main.setContentsMargins(15, 14, 21, 12)
        main.setSpacing(11)
        self.project = combo("projects")
        self.executions = combo("executions")
        self.stamp = label("本地读取中", "stamp")
        self.status = label("", "stats")
        self.notice = label("", "notice")
        self.notice.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        self.heading = label("", "heading")
        self.control = label("调度已停止", "stamp")
        self.view = W.QStackedWidget()
        main.addLayout(
            line(
                label("项目"),
                self.project,
                self.act("＋", "newProject", self.new_project, always=True),
                label("执行"),
                self.executions,
                self.stamp,
                button("本地刷新", "reload", self.projects),
            )
        )
        main.addLayout(
            line(
                self.heading,
                None,
                self.control,
                self.act("开启调度", "watch", self.watch, "primary"),
                button("停止轮询", "stop", self.stop),
            )
        )
        main.addWidget(self.status)
        main.addWidget(self.view, 1)
        main.addWidget(self.notice)
        self.build()
        self.enable()
        self.nav.currentRowChanged.connect(self.page)
        self.nav.setCurrentRow(0)
        self.project.currentIndexChanged.connect(self.changed)
        self.executions.currentIndexChanged.connect(lambda: self.changed(True))
        self.projects(project)

    def act(self, text, key, fn, role="", always=False):
        def call():
            if self.busy:
                return
            try:
                fn()
            except (KeyError, IndexError, StopIteration):
                self.note("请先选择对应的项目、执行或记录", True)

        b = button(text, key, call, role)
        self.actions.append((b, always))
        return b

    def enable(self):
        for b, always in self.actions:
            b.setEnabled(
                not self.busy and not self.pending and (always or bool(self.v))
            )

    def note(self, message, failed=False):
        self.notice.setStyleSheet("color:#ab352c" if failed else "color:#335d70")
        self.notice.setText(clean(message))

    def call(self, args, done=None, payload=None, read=False):
        if not read and self.busy:
            return
        epoch = self.epoch
        if not read:
            self.busy = True
            self.enable()
            self.note("处理中   ·   " + " ".join(args[:2]))
        job = C.QProcess(self)
        self.pending.add(job)
        self.enable()

        def finish(code):
            if job not in self.pending:
                return
            self.pending.remove(job)
            job.deleteLater()
            if not read:
                self.busy = False
            self.enable()
            if self.closing:
                if not self.pending:
                    self.close()
                return
            if epoch != self.epoch:
                if not read:
                    self.reload()
                return
            try:
                result = json.loads(
                    bytes(
                        job.readAllStandardError()
                        if code
                        else job.readAllStandardOutput()
                    )
                )
            except (ValueError, UnicodeError):
                result = {"error": "WORKER_FAILED"}
                code = 1
            if code:
                reason = result.get("error", "WORKER_FAILED")
                if not read:
                    self.stop()
                    self.reload()
                self.note(
                    reason
                    + "   ·   "
                    + GUIDE.get(
                        reason, result.get("hint", "检查输入、权限和记录后重试或对账")
                    )
                    + "   "
                    + str(
                        result.get(
                            "reason", result.get("node", result.get("nodes", ""))
                        )
                    ),
                    True,
                )
            else:
                if not read:
                    self.note("已完成   ·   " + " ".join(args[:2]))
                if done:
                    done(result)
                elif not read:
                    self.reload()

        job.finished.connect(finish)
        job.errorOccurred.connect(
            lambda e: finish(1) if e == C.QProcess.FailedToStart else None
        )
        job.start(
            sys.executable,
            ["-I", "-m", "yulong.cli", "--state-dir", self.root, *args, "--json"],
        )
        if payload is not None:
            job.write(json.dumps(payload).encode())
        job.closeWriteChannel()

    def last_selection(self):
        # Called only after the CLI has verified the state directory.
        path = Path(self.root) / "desktop-selection.json"
        try:
            if not path.is_file() or path.is_symlink():
                return {}
            with path.open("rb") as handle:
                data = json.loads(handle.read(512))
            return data if isinstance(data, dict) else {}
        except (ValueError, OSError):
            return {}

    def remember_selection(self):
        if not self.v:
            return
        writer = C.QSaveFile(str(Path(self.root) / "desktop-selection.json"))
        data = json.dumps(dict(project=self.pid, execution=self.fid)).encode()
        if writer.open(C.QIODevice.WriteOnly):
            if not writer.setPermissions(
                C.QFile.ReadOwner | C.QFile.WriteOwner
            ) or writer.write(data) != len(data):
                writer.cancelWriting()
            writer.commit()

    def projects(self, selected=None):
        self.epoch += 1

        def loaded(data):
            choice = selected or self.project.currentData()
            if not choice:
                prior = self.last_selection()
                if any(p["id"] == prior.get("project") for p in data):
                    choice = prior["project"]
                    self.restore_execution = prior.get("execution")
            fill(
                self.project,
                [(p["name"], p["id"]) for p in data],
                choice,
            )
            if not self.project.currentData():
                self.status.setText("尚无项目   ·   使用上方 ＋ 创建第一个项目")
                self.note("默认只读取本机状态。请先在可信终端验证 SSH 身份。")
                self.enable()
                return
            if selected:
                self.changed()
            else:
                self.reload()

        self.call(["project", "list"], loaded, read=True)

    def changed(self, execution=False):
        self.restore_execution = None
        self.stop()
        self.v = {}
        self.flow = {}
        self.nodes = []
        self.events = []
        self.enable()
        self.view.setEnabled(False)
        self.note("正在读取所选项目")
        if not execution:
            fill(self.executions, [])
            fill(self.revisions, [])
        self.reload()

    def reload(self, fid=None):
        pid = self.project.currentData()
        if not pid:
            return
        self.epoch += 1
        args = ["view", "project", "--project", pid]
        if fid or self.executions.currentData():
            args.extend(["--execution", fid or self.executions.currentData()])
        if self.pool.isChecked():
            args.append("--global-pool")
        self.call(args, self.render, read=True)

    def render(self, v):
        last = self.restore_execution
        self.restore_execution = None
        if (
            last
            and last != (v["flow"] or {}).get("id")
            and any(f["id"] == last for f in v["flows"])
        ):
            self.reload(last)
            return
        self.v = v
        self.flow = v["flow"] or {}
        self.nodes = self.flow.get("nodes", [])
        previous = getattr(self, "fid", None)
        self.fid = self.flow.get("id")
        if previous != self.fid:
            self.stop()
        self.pid = v["project"]["id"]
        self.view.setEnabled(True)
        self.enable()
        fill(
            self.executions,
            [
                (
                    f"{f['name']} · v{f['number']} · {f['state']} · {f['id'][:6]}",
                    f["id"],
                )
                for f in v["flows"]
            ],
            self.fid,
        )
        names = {x["id"]: x["name"] for x in v["workflows"]}
        fill(
            self.revisions,
            [
                (f"{names[r['workflow_id']]} · v{r['number']}", r["id"])
                for r in v["revisions"]
            ],
            self.flow.get("revision_id")
            if previous != self.fid
            else self.revisions.currentData(),
        )
        self.stamp.setText("快照 " + local(v["as_of"]))
        self.ids = {
            r["id"]: r
            for coll in (
                "resources",
                "tasks",
                "attempts",
                "bindings",
                "runs",
                "snapshots",
                "artifacts",
                "migrations",
                "experiments",
                "checkpoints",
            )
            for r in v[coll]
        }
        f = self.flow
        if f.get("state") != "active":
            self.stop()
        self.control_text()
        active = sum(
            r["execution_state"] in ("running", "starting")
            and r["observation"] == "observed"
            for r in v["runs"]
        )
        counts = f.get("counts", {})
        attention = sum(
            counts.get(k, 0)
            for k in [
                "blocked",
                "failed",
                "uncertain",
                "needs_recovery",
                "waiting_capacity",
            ]
        )
        self.status.setText(
            f"任务  {len(v['tasks'])}     /     达标节点  {f.get('completed', 0)} / {len(self.nodes)}     /     观测运行中  {active}     /     需处理  {attention}     /     {f.get('state', '尚无计划')}"
        )
        self.over.show_rows(
            [
                (
                    n,
                    [
                        n["key"],
                        n["state"],
                        self.alias(n["actual_resource_id"] or n["resource_id"]),
                        local(n["updated_at"]),
                        GUIDE.get(n["blocker"], n["blocker"] or "—")
                        + "  "
                        + ", ".join(n["waiting_for"]),
                    ],
                )
                for n in sorted(
                    self.nodes,
                    key=lambda n: n["state"]
                    not in ("uncertain", "blocked", "needs_recovery", "failed"),
                )
            ]
        )
        self.tasks.show_rows(
            [(t, [t["title"], t["status"], t["objective"]]) for t in v["tasks"]]
        )
        self.node_table.show_rows(
            [
                (
                    n,
                    [
                        n["key"],
                        n["state"],
                        self.alias(n["actual_resource_id"] or n["resource_id"]),
                        ", ".join(n["parents"]),
                        n["completion"],
                        n["blocker"],
                    ],
                )
                for n in self.nodes
            ]
        )
        self.draw()
        self.node_detail()
        self.show_runs()
        self.resources.show_rows(
            [
                (
                    r,
                    [
                        r["alias"],
                        r["connectivity"],
                        r["lifecycle"],
                        f"{r['used']}/{r['capacity']}",
                        r["reserved"],
                        r["run_count"],
                        r["location_count"],
                        local(r["last_probe_at"]),
                    ],
                )
                for r in v["resources"]
            ]
        )
        self.resource_detail()
        self.artifacts_view()
        if self.nav.currentRow() == 5:
            self.activity()
        if self.notice.text() in ("", "正在读取所选项目"):
            self.note("本机历史视图   ·   未自动启动调度，远端状态以最后观测为准")

    def alias(self, rid):
        return self.ids.get(rid, {}).get("alias", "—")

    def control_text(self):
        self.control.setText(
            "本窗口调度中 · 2.5 s"
            if self.timer.isActive()
            else "本窗口未调度 · 远端独立运行"
        )

    def stop(self):
        self.timer.stop()
        self.control_text()

    def watch(self):
        if self.flow.get("state") != "active":
            self.note("请先批准并启动计划，或继续已暂停的执行", True)
            return
        self.timer.start()
        self.control_text()
        self.tick()

    def tick(self):
        if (
            not self.pending
            and not W.QApplication.activeModalWidget()
            and self.timer.isActive()
        ):
            self.call(["controller", "tick", "--execution", self.fid])

    def closeEvent(self, e):
        self.stop()
        if self.pending:
            self.closing = True
            self.setEnabled(False)
            self.note("停止新派发，正在等待当前操作结束。远端继续运行。")
            e.ignore()
        else:
            self.remember_selection()
            e.accept()

    def page(self, i):
        self.view.setCurrentIndex(i)
        self.heading.setText(PAGES[i])
        if i == 5 and self.v:
            self.activity()

    def section(self):
        page = W.QWidget()
        self.view.addWidget(page)
        box = W.QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        return box

    def build(self):
        a = self.act
        box = self.section()
        box.addLayout(
            line(
                label("节点与阻塞  /  双击定位"),
                None,
                a("私有报告", "report", lambda: export(self, self.v, True)),
                a("打开资源", "toResource", self.to_resource),
                a("前往工作流", "toNode", self.to_node, "primary"),
            )
        )
        self.over = Grid(
            "overview",
            ["节点", "执行状态", "资源", "最近变化（本地）", "下一步 / 依赖"],
        )
        self.over.itemDoubleClicked.connect(self.to_node)
        box.addWidget(self.over, 3)
        box.addLayout(
            line(
                label("项目任务  /  手工状态"),
                None,
                a("新建任务", "newTask", self.new_task),
                a("更新任务", "editTask", self.edit_task),
                a("导入实验", "importExp", self.import_exp),
                a("登记外部运行", "manual", self.manual),
            )
        )
        self.tasks = Grid("tasks", ["标题", "状态", "目标"])
        self.tasks.setColumnWidth(0, 220)
        self.tasks.itemDoubleClicked.connect(self.task_runs)
        box.addWidget(self.tasks, 2)
        box = self.section()
        self.revisions = combo("revisions")
        self.revisions.currentIndexChanged.connect(self.draw)
        box.addLayout(
            line(
                self.revisions,
                a("新建图", "newGraph", self.edit_graph),
                a("编辑", "editGraph", lambda: self.edit_graph(True)),
                a("校验", "validate", self.validate),
                a("生成计划", "plan", self.plan),
                a("预览并批准", "approve", self.approve, "primary"),
            )
        )
        self.diagram = Diagram()
        self.diagram.selected.connect(self.choose_node)
        self.graph_label = label("", "stamp")
        box.addLayout(
            line(
                self.graph_label,
                None,
                button("−", "zoomOut", lambda: self.diagram.scale(0.8, 0.8)),
                button("＋", "zoomIn", lambda: self.diagram.scale(1.25, 1.25)),
                button(
                    "适配",
                    "fit",
                    lambda: self.diagram.fitInView(
                        self.diagram.sceneRect(), C.Qt.KeepAspectRatio
                    ),
                ),
            )
        )
        split = W.QSplitter(C.Qt.Vertical)
        split.addWidget(self.diagram)
        self.node_table = Grid(
            "nodes", ["执行节点", "状态", "资源", "直接上游", "完成条件", "阻塞码"]
        )
        self.node_table.setColumnWidth(1, 155)
        self.node_table.setColumnWidth(4, 166)
        self.node_table.itemSelectionChanged.connect(self.node_detail)
        self.node_info = panel()
        split.addWidget(self.node_table)
        split.addWidget(self.node_info)
        split.setSizes([210, 175, 90])
        box.addWidget(split, 1)
        box.addLayout(
            line(
                a("启动", "start", lambda: self.transition("start"), "primary"),
                a("暂停新派发", "pause", lambda: self.transition("pause")),
                a("继续", "continue", lambda: self.transition("continue")),
                a("对账", "reconcile", lambda: self.transition("reconcile")),
                None,
                a("通过门控", "gate", self.gate),
                a("重试", "retry", lambda: self.node_action("node-retry")),
                a(
                    "取消节点",
                    "cancelNode",
                    lambda: self.node_action("node-cancel"),
                    "danger",
                ),
            )
        )
        self.other_pages()

    def draw(self):
        if not self.v:
            return
        rev = self.revisions.currentData()
        same = rev and rev == self.flow.get("revision_id")
        if same:
            plan = self.flow["plan"]
            self.diagram.draw(
                plan["spec"], plan["order"], {n["key"]: n["state"] for n in self.nodes}
            )
            self.graph_label.setText(
                "当前执行   ·   箭头指向下游   /   点击节点查看证据"
            )
        else:
            r = next((r for r in self.v["revisions"] if r["id"] == rev), None)
            spec = json.loads(r["spec"]) if r else dict(nodes=[], edges=[])
            from yulong.orchestration.plans import topology

            self.diagram.draw(spec, topology(spec["nodes"], spec["edges"]), {})
            self.graph_label.setText(
                "版本预览   ·   下方操作仅针对顶部所选执行"
                if r
                else "先创建任务，再选择新建图"
            )

    def choose_node(self, key):
        if self.revisions.currentData() == self.flow.get("revision_id"):
            for n in self.nodes:
                if n["key"] == key:
                    self.node_table.choose(n["id"])

    def node_detail(self):
        n = self.node_table.selected()
        if n:
            runs = [a["run_id"] for a in self.v["attempts"] if a["item_id"] == n["id"]]
            self.node_info.setPlainText(
                pretty(
                    dict(
                        node=n,
                        attempts=[
                            a for a in self.v["attempts"] if a["item_id"] == n["id"]
                        ],
                        checkpoints=[
                            c for c in self.v["checkpoints"] if c["run_id"] in runs
                        ],
                        artifacts=[
                            x for x in self.v["artifacts"] if x["run_id"] in runs
                        ],
                        approval=[
                            x for x in self.v["approvals"] if x["item_id"] == n["id"]
                        ],
                    )
                )
            )
        else:
            self.node_info.clear()

    def to_node(self):
        self.nav.setCurrentRow(1)
        self.node_table.choose(self.over.selected().get("id"))

    def to_resource(self):
        n = self.over.selected()
        self.nav.setCurrentRow(3)
        self.resources.choose(n.get("actual_resource_id") or n.get("resource_id"))

    def edit_graph(self, existing=False):
        src = (
            next(
                (
                    json.loads(r["spec"])
                    for r in self.v["revisions"]
                    if r["id"] == self.revisions.currentData()
                ),
                None,
            )
            if existing
            else None
        )
        editor = Editor(self, src)
        if editor.exec():

            def saved(result):
                fill(self.revisions, [])
                self.reload()

            self.call(
                ["workflow", "import", "--project", self.pid, "--spec", "-"],
                saved,
                editor.spec,
            )
        editor.deleteLater()

    def validate(self):
        if self.revisions.currentData():
            self.call(
                ["workflow", "validate", self.revisions.currentData()],
                lambda x: ask(self, "校验通过 · 执行前仍需复核", data=x),
            )

    def plan(self):
        if self.revisions.currentData():
            self.call(
                ["workflow", "plan", self.revisions.currentData()],
                lambda f: self.reload(f["id"]),
            )

    def approve(self):
        if self.flow["revision_id"] != self.revisions.currentData():
            self.note("请先为该版本生成计划，或切回所选执行的版本", True)
            return
        if ask(
            self,
            "批准执行计划",
            data=dict(digest=self.flow["digest"], **self.flow["plan"]),
            hint="核对资源、命令、工作区和并行预算。调度将消耗已租用的算力，可能产生费用。",
            confirm="批准此摘要",
        ):
            self.call(
                ["workflow", "approve", self.fid, "--digest", self.flow["digest"]]
            )

    def transition(self, action):
        if self.flow:
            if action == "pause":
                self.stop()
            self.call(["workflow", action, self.fid])

    def gate(self):
        n = self.node_table.selected()
        proof = field("proof", "输入核验记录的简短引用，请勿填写敏感信息")
        if (
            ask(
                self,
                "人工门控 · " + n["key"],
                [("依据", proof)],
                data=n,
                confirm="确认已核验",
                hint="这是用户声明，不作为自动训练证明。",
            )
            and proof.text().strip()
        ):
            self.call(
                ["workflow", "gate", n["id"], "--evidence", proof.text(), "--approve"]
            )

    def node_action(self, action):
        n = self.node_table.selected()
        title = (
            "确认取消 · 活动任务将请求安全退出"
            if action == "node-cancel"
            else "确认新尝试 · 保留历史"
        )
        if ask(self, title, data=n, confirm="确认操作"):
            self.call(["workflow", action, n["id"], "--approve"])
