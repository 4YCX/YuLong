import os
import pytest
from yulong import artifacts, execution, experiments, recovery
from yulong.core import Error, now
from yulong.product import command
from yulong.workspace import bindings
from test_workspace_v2 import repository


def test_resource_connect_probe_release_and_attention(lab, tmp_path, monkeypatch):
    cfg = tmp_path / "ssh_config"
    cfg.write_text("Host alpha\n  HostName 127.0.0.1\nHost *\n  User nobody\n")
    monkeypatch.setenv("YULONG_SSH_CONFIG", str(cfg))
    assert command(lab, "ssh_profiles") == ["alpha"]

    res = command(
        lab,
        "connect_server",
        alias="compute-a",
        ssh_alias="a",
        inspect=False,
    )
    assert res["alias"] == "compute-a" and res["lifecycle"] == "registered"
    # Force an unreachable failure on a dummy host without touching 'a'
    bad = command(
        lab,
        "connect_server",
        alias="offline-node",
        host="127.0.0.1",
        port=1,
        user="nobody",
        inspect=False,
    )
    monkeypatch.setenv("YULONG_ALLOWED_RESOURCES", "a,b,compute-a")
    with pytest.raises(Error):
        command(lab, "probe_resource", id=bad["id"])
    monkeypatch.delenv("YULONG_ALLOWED_RESOURCES")
    v = command(lab, "view")
    assert any(
        a["entity_id"] == bad["id"] and a["issue"] == "Resource unreachable"
        for a in v["attention"]
    )
    assert any(
        r["id"] == bad["id"] and r["lifecycle"] == "registered" for r in v["resources"]
    )

    probed = command(lab, "probe_resource", id=lab.get("resource", "a")["id"])
    assert probed["connectivity"] == "online" and probed["profile"]["cpu_count"] >= 1
    assert command(lab, "resource_slots", id=probed["id"], slots=2)["capacity"] == 2
    rel = command(lab, "release_resource", id=bad["id"], confirm=True)
    assert rel["lifecycle"] == "released"


def test_storage_environment_readiness_and_default_isolation(lab, tmp_path):
    pid = command(lab, "project", name="LocalWork")["id"]
    local_dir = tmp_path / "workdir"
    local_dir.mkdir()
    st = command(
        lab, "storage", name="local-store", storage_kind="local", path=str(local_dir)
    )
    checked = command(lab, "test_storage", id=st["id"], base=1)
    assert checked["state"] == "Available" and checked["writable"] is True

    remote_dir = tmp_path / "remote_store"
    remote_dir.mkdir()
    rst = command(
        lab,
        "storage",
        name="rem-store",
        storage_kind="remote",
        resource_id=lab.get("resource", "a")["id"],
        path=str(remote_dir),
    )
    rchecked = command(lab, "test_storage", id=rst["id"], base=1)
    assert rchecked["state"] == "Available" and rchecked["free_bytes"] > 0

    e1 = command(
        lab, "environment", project_id=pid, name="env-local", workdir=str(local_dir)
    )
    assert e1["default"] is True
    sess = command(
        lab, "session", project_id=pid, name="pinned-session", environment_id=e1["id"]
    )
    assert sess["environment_id"] == e1["id"]

    rem_wd = tmp_path / "rem_wd"
    rem_wd.mkdir()
    e2 = command(
        lab,
        "environment",
        project_id=pid,
        name="env-remote",
        resource_id=lab.get("resource", "a")["id"],
        workdir=str(rem_wd),
    )
    e2 = command(lab, "default_env", project_id=pid, id=e2["id"], base=1)
    assert e2["default"] is True
    # Existing session keeps its original environment_id
    assert (
        command(lab, "view", project_id=pid)["sessions"][0]["environment_id"]
        == e1["id"]
    )

    ready = command(lab, "readiness", project_id=pid, id=e1["id"], base=2)
    assert ready["readiness"] == "ready"
    rready = command(lab, "readiness", project_id=pid, id=e2["id"], base=2)
    assert rready["readiness"] == "ready"

    det = command(lab, "detach_env", project_id=pid, id=e2["id"], base=3, confirm=True)
    assert det["state"] == "Detached" and rem_wd.is_dir()


def test_executions_metrics_files_git_and_no_double_count(lab, tmp_path):
    pid = command(lab, "project", name="General", root=str(tmp_path), index_only=True)[
        "id"
    ]
    ext = command(
        lab, "execution", name="ExternalJob", exec_kind="Compute", executor="custom"
    )
    assert ext["project_id"] is None
    bound = command(lab, "bind_execution", project_id=pid, id=ext["id"], base=1)
    assert bound["project_id"] == pid
    with pytest.raises(Error, match="UNCONTROLLABLE_EXECUTION"):
        command(lab, "cancel_execution", id=ext["id"], confirm=True)

    exp = command(lab, "experiment", project_id=pid, name="NoPyTorchExp", tags="cpu")
    run = command(
        lab, "register_run", project_id=pid, experiment_id=exp["id"], name="run-01"
    )
    command(
        lab,
        "ingest_metrics",
        project_id=pid,
        run_id=run["id"],
        name="loss",
        step=1,
        value=0.5,
        unit="nll",
        split="val",
    )
    jl = tmp_path / "metrics.jsonl"
    jl.write_text('{"step":2,"loss":0.25,"unit":"nll","split":"val"}\n')
    command(lab, "ingest_metrics", project_id=pid, run_id=run["id"], path=str(jl))
    pts = command(lab, "run_metrics", project_id=pid, run_id=run["id"])["points"]
    assert [p["value"] for p in pts] == [0.5, 0.25]

    bad_jl = tmp_path / "bad.jsonl"
    bad_jl.write_text('{"step":3,"loss":NaN}\n')
    with pytest.raises(Error):
        command(
            lab, "ingest_metrics", project_id=pid, run_id=run["id"], path=str(bad_jl)
        )

    # File browser & escape protection + Git diff graceful fallback
    (tmp_path / "notes.md").write_text("# Hello")
    outside = tmp_path.parent / "secret.txt"
    outside.write_text("nope")
    listing = command(lab, "browse", project_id=pid)
    assert any(x["name"] == "notes.md" for x in listing["entries"])
    assert (
        command(lab, "preview_file", project_id=pid, rel="notes.md")["content"]
        == "# Hello"
    )
    with pytest.raises(Error, match="PATH_ESCAPE"):
        command(lab, "preview_file", project_id=pid, rel="../secret.txt")
    assert command(lab, "git_diff", project_id=pid)["git"] is False

    repo = tmp_path / "gitproj"
    repository(repo, "print(1)")
    (repo / "train.py").write_text("print(2)\n")
    pid2 = command(lab, "project", name="GitProj", root=str(repo), index_only=True)[
        "id"
    ]
    gd = command(lab, "git_diff", project_id=pid2)
    assert gd["git"] is True and "print(2)" in gd["diff"]

    term = command(lab, "terminal_target", project_id=pid)
    assert term["mode"] == "local" and "General · local" in term["label"]


def test_migration_children_not_double_counted_in_activity(lab, tmp_path):
    # Ensure legacy migration with a child transfer counts once as Infrastructure migration, not twice
    pid = lab.project("demo")["id"]
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    repository(
        src,
        "import os,json,pathlib;d=pathlib.Path(os.environ['YULONG_RUN_DIR']);(d/'progress.jsonl').write_text('{\"step\":1}')",
    )
    b1 = bindings.bind(lab, pid, "a", str(src))
    s1 = bindings.snapshot(lab, b1["id"], os.sys.executable)
    b2 = bindings.bind(lab, pid, "b", str(dst))
    bindings.invoke(lab, b2, "checkout", source=str(src), commit=s1["git_commit"])
    bindings.snapshot(lab, b2["id"], os.sys.executable)
    with lab.tx():
        tid = lab.add(
            "task", project_id=pid, title="t", status="pending", created_at=now()
        )["id"]
    e = experiments.add(
        lab,
        tid,
        dict(
            name="m",
            snapshot=s1["id"],
            schema_version=1,
            argv=["python", "train.py"],
            target_steps=2,
            segment_steps=1,
            progress="jsonl",
            checkpoint=dict(
                format="fixture",
                roles=["model"],
                resume_argv=["python", "train.py", "{checkpoint_path}"],
            ),
        ),
    )
    f = tmp_path / "ckpt.pt"
    f.write_bytes(b"abc")
    r = execution.start(lab, e["id"], b1["id"])
    with lab.tx():
        lab.change(
            "run", r["id"], execution_state="succeeded", status="succeeded", step=1
        )
    art = artifacts.register(
        lab, pid, "a", str(f), kind="checkpoint", full=True, run=r["id"]
    )
    with lab.tx():
        ck = lab.add(
            "checkpoint",
            run_id=r["id"],
            experiment_id=e["id"],
            step=1,
            format="fixture",
            digest="d",
            sealed_at=now(),
            byte_integrity="verified",
        )
        lab.add(
            "member",
            checkpoint_id=ck["id"],
            artifact_id=art["id"],
            roles='["model"]',
            entry=1,
        )
    mig = recovery.plan(lab, e["id"], ck["id"], b2["id"], mode="relay")
    recovery.apply(lab, mig["id"], approve=True)
    v = command(lab, "view", project_id=pid)
    infra_items = [x for x in v["executions"] if x.get("exec_kind") == "Infrastructure"]
    assert len(infra_items) == 1 and infra_items[0]["source"] == "migration"
