import os
import time
import json
import pytest

pytest.importorskip("PySide6")
from driver import Driver, W, QTest
from yulong.db import DB
from yulong.core import now
from yulong import resources
from yulong.orchestration import plans
from yulong.gui.widgets import clean
from yulong.gui.console import progress


@pytest.fixture(scope="module")
def app():
    yield W.QApplication.instance() or W.QApplication(["GUI test"])


def graph(db, size=4):
    p = db.project("demo")
    with db.tx():
        nodes = [
            dict(
                key="G" + str(i),
                kind=plans.GATE,
                task_id=db.add(
                    "task",
                    project_id=p["id"],
                    title="核验" + str(i),
                    status="pending",
                    created_at=now(),
                )["id"],
                completion=dict(type="manual_approval"),
            )
            for i in range(size)
        ]
    edges = (
        [[0, 1], [0, 2], [1, 3], [2, 3]]
        if size == 4
        else [(i, i + j) for j in (1, 2, 3) for i in range(size - j)][:200]
    )
    return dict(
        schema_version=1,
        name="实验",
        max_parallel=2,
        nodes=nodes,
        edges=[["G" + str(a), "G" + str(b)] for a, b in edges],
    )


def test_graph(app, tmp_path):
    db = DB(tmp_path)
    spec = graph(db)
    d = Driver(tmp_path)
    d.w.resize(1000, 650)
    d.page(1)
    d.graph(spec, True)

    def edit(dialog):
        d.click(dialog, "removeEdge")
        d.pick(dialog, "edgeFrom", "G0")
        d.pick(dialog, "edgeTo", "G1")
        d.click(dialog, "addEdge")
        assert len(dialog.edges) == 4

    d.action("editGraph", True, edit, "saveGraph")
    assert d.w.revisions.count() == 2
    d.action("validate", True)
    d.action("plan", duplicate=True)
    d.action("approve", True)
    d.action("start")
    d.gate("G0")
    assert d.w.flow["completed"] == 1 and len(db.rows("SELECT * FROM flow")) == 1
    d.action("watch", duplicate=True)
    d.action("pause")
    d.action("continue")
    fid = d.w.fid
    d.close()
    d = Driver(tmp_path)
    assert d.w.fid == fid and not d.w.timer.isActive()
    d.page(5)
    assert d.w.events
    d.action("handoff", True, button="dismiss")
    d.close()


def test_empty_switch_manual(app, tmp_path, monkeypatch):
    db = DB(tmp_path)
    d = Driver(tmp_path)
    d.action("newProject", True, lambda x: d.enter(x, "projectName", "演示 <项目>"))
    d.action("newTask", True, lambda x: d.enter(x, "taskName", "任务" * 240))
    assert d.w.tasks.topLevelItemCount() == 1
    other = db.project("other")
    resources.register(db, "fixture", host="example.invalid", port=22, user="demo")
    wrapper = tmp_path / "ssh"
    wrapper.write_text("#!/bin/sh\nsleep 1\nexit 1\n")
    wrapper.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    d.action("reload")
    d.page(3)
    d.w.pool.setChecked(True)
    d.idle()
    d.page(0)
    d.action("manual", True)
    d.page(2)
    d.action("cancelRun")
    assert "外部" in d.w.notice.text()
    d.page(3)
    d.click(d.w, "probe")
    beats = len(d.beats)
    d.pick(d.w, "projects", other["id"])
    d.idle()
    assert d.w.pid == other["id"] and not d.w.v["runs"] and len(d.beats) > 10 + beats
    assert clean("a\x1b<b>") == "a�<b>"
    assert "上次" in progress(
        dict(kind="managed", step=30, target_steps=100, observation="unknown")
    )
    d.close()


def test_scale(app, tmp_path):
    db = DB(tmp_path)
    spec = graph(db, 100)
    f = plans.plan(db, plans.save(db, "demo", spec)["id"])
    d = Driver(tmp_path)
    d.page(1)
    assert d.w.fid == f["id"] and len(d.w.nodes) == 100 and len(spec["edges"]) == 200
    samples = []
    for _ in range(20):
        t = time.monotonic()
        d.w.reload()
        d.idle()
        samples.append(round(1000 * (time.monotonic() - t)))
    QTest.qWait(200)
    print(json.dumps(dict(**d.stats(), samples=samples, p95_ms=sorted(samples)[18])))
    d.close()


def test_restore_selected_project_and_execution(app, tmp_path):
    db = DB(tmp_path)
    db.project("first")
    spec = graph(db)
    rev = plans.save(db, "demo", spec)
    older = plans.plan(db, rev["id"])
    plans.plan(db, rev["id"])
    d = Driver(tmp_path)
    d.pick(d.w, "projects", db.get("project", "demo")["id"])
    d.idle()
    d.pick(d.w, "executions", older["id"])
    d.idle()
    assert d.w.fid == older["id"]
    d.close()
    d = Driver(tmp_path)
    try:
        assert d.w.pid == db.get("project", "demo")["id"]
        assert d.w.fid == older["id"]
        assert not d.w.timer.isActive()
    finally:
        d.close()
