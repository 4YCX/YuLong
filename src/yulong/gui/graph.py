"""Layered DAG and immutable revision editor."""

from collections import defaultdict
from yulong.orchestration.plans import GATE, JOB, topology
from yulong.core import Error
from .widgets import (
    W,
    C,
    G,
    Grid,
    field,
    button,
    line,
    combo,
    number,
    fill,
    label,
    clean,
    ask,
)


class Diagram(W.QGraphicsView):
    selected = C.Signal(str)

    def __init__(self):
        super().__init__()
        self.setScene(W.QGraphicsScene(self))
        self.setRenderHint(G.QPainter.Antialiasing)
        self.setMinimumHeight(96)
        self.setDragMode(W.QGraphicsView.ScrollHandDrag)
        self.setAccessibleName("有向依赖图，完整文本见下方列表")

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if item and item.data(0):
            self.selected.emit(item.data(0))
        super().mousePressEvent(event)

    def draw(self, spec, order, status):
        scene = self.scene()
        scene.clear()
        parents = defaultdict(list)
        for a, b in spec["edges"]:
            parents[b].append(a)
        level = {}
        layers = defaultdict(list)
        for key in order:
            depth = 1 + max((level[a] for a in parents[key]), default=-1)
            level[key] = depth
            layers[depth].append(key)
        height = max(map(len, layers.values()), default=0)
        positions = {
            k: (i * 244, ((height - len(layer)) / 2 + j) * 83)
            for i, layer in layers.items()
            for j, k in enumerate(layer)
        }
        ink = G.QColor("#6a91a1")
        for a, b in spec["edges"]:
            x, y = positions[a]
            x += 178
            y += 30
            xx, yy = positions[b]
            yy += 30
            path = G.QPainterPath(C.QPointF(x, y))
            path.cubicTo(x + 37, y, xx - 37, yy, xx - 7, yy)
            scene.addPath(path, G.QPen(ink, 1.5))
            scene.addPolygon(
                G.QPolygonF(
                    [
                        C.QPointF(xx - 8, yy - 4),
                        C.QPointF(xx, yy),
                        C.QPointF(xx - 8, yy + 4),
                    ]
                ),
                G.QPen(ink),
                G.QBrush(ink),
            )
        for k, (x, y) in positions.items():
            text = status.get(k, "草稿")
            accent = G.QColor(
                {
                    "running": "#1267ba",
                    "succeeded": "#07846e",
                    "needs_recovery": "#a75a00",
                    "failed": "#bb3939",
                    "uncertain": "#bb3939",
                    "ready": "#3265a5",
                }.get(text, "#546b80")
            )
            path = G.QPainterPath()
            path.addRoundedRect(x, y, 178, 60, 8, 8)
            box = scene.addPath(
                path, G.QPen(accent, 1.4), G.QBrush(G.QColor("#f8fbfe"))
            )
            box.setData(0, k)
            for offset, s in [(6, k), (30, text)]:
                obj = scene.addSimpleText(
                    self.fontMetrics().elidedText(clean(s), C.Qt.ElideRight, 150)
                )
                obj.setPos(x + 12, y + offset)
                obj.setData(0, k)
                obj.setBrush(accent)
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-15, -10, 15, 10))


class Editor(W.QDialog):
    def __init__(self, parent, source=None):
        super().__init__(parent)
        self.setWindowTitle("工作流 · 保存为新版本")
        self.resize(890, 565)
        self.v = parent.v
        self.spec = source or dict(
            schema_version=1, nodes=[], edges=[], max_parallel=2, name=""
        )
        self.nodes = self.spec["nodes"]
        self.edges = self.spec["edges"]
        self.name = field("graphName", "工作流名称")
        self.name.setText(self.spec["name"])
        self.limit = number("parallel", self.spec["max_parallel"])
        self.key = field("nodeKey", "英文、数字或下划线")
        self.task = combo(
            "taskChoice", [(t["title"], t["id"]) for t in self.v["tasks"]]
        )
        self.exp = combo("expChoice")
        self.target = combo("snapshotChoice", [("稍后分配", None)] + parent.snapshots())
        self.priority = number("priority", 0, -1000, 1000)
        self.slots = number("slots")
        self.start = combo("edgeFrom")
        self.end = combo("edgeTo")
        self.rows = Grid(
            "editNodes", ["节点", "任务", "完成条件", "目标", "优先级", "槽位"]
        )
        self.links = Grid("editEdges", ["上游", "下游"])
        self.warning = label("双击节点可更改分配。保存不影响已批准的计划。")
        box = W.QVBoxLayout(self)
        box.addLayout(line(label("名称"), self.name, label("最大并行"), self.limit))
        box.addLayout(
            line(
                label("节点键"),
                self.key,
                label("任务"),
                self.task,
                label("执行契约"),
                self.exp,
            )
        )
        box.addLayout(
            line(
                label("目标工作区 / 快照"),
                self.target,
                button("分配详情", "targetDetail", self.details),
                label("优先级"),
                self.priority,
                label("槽位"),
                self.slots,
                button("添加 / 更新", "saveNode", self.save_node, "primary"),
                button("删除节点", "removeNode", self.remove_node),
            )
        )
        box.addWidget(self.rows, 3)
        box.addLayout(
            line(
                label("依赖"),
                self.start,
                label("→"),
                self.end,
                button("添加边", "addEdge", self.add_edge),
                button("删除边", "removeEdge", self.remove_edge),
            )
        )
        box.addWidget(self.links, 2)
        box.addLayout(
            line(
                self.warning,
                None,
                button("返回", "dismiss", self.reject),
                button("保存新版本", "saveGraph", self.save, "primary"),
            )
        )
        self.rows.itemDoubleClicked.connect(self.edit)
        self.task.currentIndexChanged.connect(self.experiments)
        self.exp.currentIndexChanged.connect(self.preselect)
        self.experiments()
        self.sync()

    def details(self):
        if not self.target.currentData():
            self.warning.setText("请先选择实验和目标工作区")
            return
        w = self.parent()
        snapshot = w.ids[self.target.currentData()]
        binding = w.ids[snapshot["binding_id"]]
        r = w.ids[binding["resource_id"]]
        inputs = [
            d["artifact_id"]
            for d in self.v["dependencies"]
            if d["experiment_id"] == self.exp.currentData()
        ]
        ask(
            self,
            "分配预检 · 最后观测",
            data=dict(
                resource=r,
                workspace=binding,
                snapshot=snapshot,
                experiment=w.ids[self.exp.currentData()],
                required_inputs=inputs,
                locations=[
                    x for x in self.v["locations"] if x["artifact_id"] in inputs
                ],
            ),
            hint="请核对生命周期、连接时间、输入和配置。启动时会重新验证。",
        )

    def experiments(self):
        fill(
            self.exp,
            [("人工门控", None)]
            + [
                (e["name"] + " · v" + str(e["revision"]), e["id"])
                for e in self.v["experiments"]
                if e["task_id"] == self.task.currentData()
            ],
        )
        self.preselect()

    def preselect(self):
        exp = next(
            (e for e in self.v["experiments"] if e["id"] == self.exp.currentData()),
            None,
        )
        self.target.setEnabled(bool(exp))
        self.slots.setEnabled(bool(exp))
        self.target.setCurrentIndex(
            self.target.findData(exp["snapshot_id"]) if exp else 0
        )

    def edit(self):
        n = self.rows.selected()
        self.key.setText(n["key"])
        for box, k in [
            (self.task, "task_id"),
            (self.exp, "experiment_id"),
            (self.target, "snapshot_id"),
        ]:
            box.setCurrentIndex(max(0, box.findData(n.get(k))))
        self.priority.setValue(n.get("priority", 0))
        self.slots.setValue(n.get("slots", 1))

    def sync(self):
        tasks = {t["id"]: t["title"] for t in self.v["tasks"]}
        self.rows.show_rows(
            [
                (
                    n,
                    [
                        n["key"],
                        tasks[n["task_id"]],
                        n["completion"]["type"],
                        self.target.itemText(self.target.findData(n.get("snapshot_id")))
                        if n["kind"] == JOB
                        else "人工",
                        n.get("priority", 0),
                        n.get("slots", 0),
                    ],
                )
                for n in self.nodes
            ]
        )
        keys = [(n["key"], n["key"]) for n in self.nodes]
        for w in [self.start, self.end]:
            fill(w, keys, w.currentData())
        self.links.show_rows([(dict(edge=e), e) for e in self.edges])

    def remove_node(self):
        key = self.rows.selected().get("key")
        self.nodes[:] = [n for n in self.nodes if n["key"] != key]
        self.edges[:] = [e for e in self.edges if key not in e]
        self.sync()

    def save_node(self):
        k = self.key.text().strip()
        if not k or not self.task.currentData():
            self.warning.setText("请先填写节点键并选择任务")
            return
        n = dict(
            key=k,
            task_id=self.task.currentData(),
            kind=GATE,
            priority=self.priority.value(),
            completion=dict(type="manual_approval"),
        )
        if self.exp.currentData():
            n.update(
                kind=JOB,
                experiment_id=self.exp.currentData(),
                slots=self.slots.value(),
                completion=dict(type="experiment_target"),
            )
            if self.target.currentData():
                s = next(
                    s
                    for s in self.v["snapshots"]
                    if s["id"] == self.target.currentData()
                )
                n.update(binding_id=s["binding_id"], snapshot_id=s["id"])
        for i, old in enumerate(self.nodes):
            if old["key"] == k:
                self.nodes[i] = n
                break
        else:
            self.nodes.append(n)
        self.key.clear()
        self.sync()

    def add_edge(self):
        edge = [self.start.currentData(), self.end.currentData()]
        try:
            topology(self.nodes, self.edges + [edge])
        except Error as e:
            self.warning.setText(e.code + " · 请检查方向和重复边")
            return
        self.edges.append(edge)
        self.warning.setText("有向无环图 · 已检查依赖")
        self.sync()

    def remove_edge(self):
        edge = self.links.selected().get("edge")
        if edge in self.edges:
            self.edges.remove(edge)
            self.sync()

    def save(self):
        if not self.name.text().strip():
            self.warning.setText("请填写工作流名称")
            return
        self.spec.update(name=self.name.text().strip(), max_parallel=self.limit.value())
        self.accept()
