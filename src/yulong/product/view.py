from datetime import datetime
import json
from yulong.core import now, check
from yulong.orchestration import queue
from yulong.reporting.projection import freshness
from .store import unpack, get
from . import infra


def _legacy_runs(db, pid):
    cond = "WHERE t.project_id=?" if pid else ""
    args = [pid] if pid else []
    rows = db.rows(
        f"""SELECT r.*,t.project_id,t.title task_title,res.alias resource_alias,e.name exp_name,e.target_steps,e.spec exp_spec
        FROM run r JOIN task t ON t.id=r.task_id JOIN resource res ON res.id=r.resource_id
        LEFT JOIN experiment e ON e.id=r.experiment_id {cond} ORDER BY r.started_at DESC,r.rowid DESC LIMIT 100""",
        *args,
    )
    out = []
    for r in rows:
        spec = json.loads(r["exp_spec"]) if r["exp_spec"] else {}
        target = r["target_steps"] if spec.get("progress") else None
        prog = (
            f"{r['step']}/{target}"
            if r["kind"] == "managed" and r["step"] is not None and target
            else (f"{r['progress']}%" if r["progress"] is not None else "Unknown")
        )
        obs = freshness(r)
        st = r["execution_state"] if r["kind"] == "managed" else r["status"]
        out.append(
            dict(
                id=r["id"],
                kind="execution",
                exec_kind="Compute",
                project_id=r["project_id"],
                task_id=r["task_id"],
                experiment_id=r["experiment_id"],
                resource_id=r["resource_id"],
                run_id=r["id"],
                name=r["exp_name"] or r["task_title"],
                executor=r["resource_alias"],
                state=st,
                observation=obs,
                progress=prog,
                step=r["step"],
                target_steps=target,
                exit_code=r["exit_code"],
                source=r["kind"],
                metrics=json.loads(r["metrics"] or "{}"),
                started_at=r["started_at"],
                ended_at=r["ended_at"],
                updated_at=r["last_observed_at"] or r["started_at"] or "",
                last_observed_at=r["last_observed_at"],
                resumed_from_run_id=r["resumed_from_run_id"],
                migration_id=r["migration_id"],
                cwd=r["cwd"],
                error_code=r["error_code"],
            )
        )
    return out


def _legacy_infra(db, pid):
    cond = "WHERE t.project_id=?" if pid else ""
    args = [pid] if pid else []
    migs = db.rows(
        f"""SELECT m.*,e.name exp_name,t.project_id FROM migration m JOIN experiment e ON e.id=m.experiment_id
        JOIN task t ON t.id=e.task_id {cond} ORDER BY m.created_at DESC,m.rowid DESC LIMIT 50""",
        *args,
    )
    tcond = "AND a.project_id=?" if pid else ""
    tr = db.rows(
        f"""SELECT x.*,a.name asset_name,a.project_id,res.alias target_alias FROM transfer x JOIN artifact a ON a.id=x.artifact_id
        JOIN resource res ON res.id=x.target_resource_id WHERE x.stage_id IS NULL {tcond} ORDER BY coalesce(x.updated_at,x.started_at) DESC,x.rowid DESC LIMIT 50""",
        *args,
    )
    out = [
        dict(
            id=m["id"],
            kind="execution",
            exec_kind="Infrastructure",
            project_id=m["project_id"],
            experiment_id=m["experiment_id"],
            name="Migrate · " + m["exp_name"],
            executor=json.loads(m["details"]).get("mode", "direct"),
            state=m["status"],
            observation="local",
            progress="—",
            source="migration",
            updated_at=m["approved_at"] or m["created_at"],
            started_at=m["created_at"],
        )
        for m in migs
    ]
    out.extend(
        dict(
            id=x["id"],
            kind="execution",
            exec_kind="Infrastructure",
            project_id=x["project_id"],
            name="Transfer · " + x["asset_name"],
            executor=x["mode"] + " → " + x["target_alias"],
            state=x["status"],
            observation="local",
            progress=f"{x['bytes_confirmed'] or 0}/{x['bytes_total']} B",
            source="transfer",
            updated_at=x["updated_at"] or x["started_at"] or "",
            started_at=x["started_at"] or "",
        )
        for x in tr
    )
    return out


def _legacy_experiments(db, pid):
    cond = "WHERE t.project_id=?" if pid else ""
    args = [pid] if pid else []
    return [
        dict(
            id=e["id"],
            kind="experiment",
            project_id=e["project_id"],
            task_id=e["task_id"],
            name=f"{e['name']} · v{e['revision']}",
            state="Active",
            revision=e["revision"],
            target_steps=e["target_steps"],
            source="managed",
            updated_at=e["created_at"],
        )
        for e in db.rows(
            f"SELECT e.*,t.project_id FROM experiment e JOIN task t ON t.id=e.task_id {cond} ORDER BY e.created_at DESC LIMIT 100",
            *args,
        )
    ]


def _legacy_assets(db, pid):
    cond = "WHERE a.project_id=?" if pid else ""
    args = [pid] if pid else []
    rows = db.rows(
        f"SELECT a.* FROM artifact a {cond} ORDER BY a.created_at DESC LIMIT 100", *args
    )
    out = []
    for a in rows:
        locs = db.rows(
            "SELECT l.*,r.alias FROM location l JOIN resource r ON r.id=l.resource_id WHERE l.artifact_id=?",
            a["id"],
        )
        avail = (
            "Available"
            if any(
                x["status"] == "available" and x["verification_level"] == "hash"
                for x in locs
            )
            else "Missing"
            if locs and all(x["status"] == "missing" for x in locs)
            else "Unknown"
        )
        out.append(
            dict(
                id=a["id"],
                kind="asset",
                asset_type=a["kind"],
                project_id=a["project_id"],
                run_id=a["run_id"],
                name=a["name"],
                state=avail,
                size_bytes=a["size_bytes"],
                sha256=a["sha256"],
                locations=[dict(x) for x in locs],
                updated_at=a["created_at"],
            )
        )
    return out


def view(db, q):
    d = dict(
        version=1,
        db_bytes=db.one("PRAGMA page_count")["page_count"]
        * db.one("PRAGMA page_size")["page_size"],
        as_of=now(),
        time=datetime.now().strftime("%H:%M:%S"),
        observation="local",
        partial=[],
        projects=[],
        tasks=[],
        sessions=[],
        knowledge=[],
        assets=[],
        events=[],
        executions=[],
        attention=[],
        services=[],
        environments=[],
        experiments=[],
        resources=[],
        runs=[],
        tunnels=[],
        ssh_profiles=infra.ssh_profiles(),
    )
    limit = int(q.get("limit", 100))
    offset = int(q.get("offset", 0))
    check(1 <= limit <= 100 and offset >= 0, "INVALID_PAGE")
    pid = q.get("project_id")
    for k in [
        "project",
        "task",
        "knowledge",
        "session",
        "service",
        "environment",
        "experiment",
        "execution",
        "asset",
        "storage",
        "tunnel",
        "ai_binding",
        "package",
        "permission",
        "plan",
    ]:
        key = k + "s" if k not in ("knowledge", "storage") else k
        source = "record"
        cond = "kind=?"
        args = [k]
        order = "updated_at DESC,rowid DESC"
        if k in ("project", "task"):
            source = k
            cond = "1"
            args = []
        if pid and k not in ("project", "service", "storage", "tunnel", "permission"):
            cond += " AND project_id=?"
            args.append(pid)
        rows = db.rows(
            f"SELECT * FROM {source} WHERE {cond} ORDER BY {order} LIMIT ? OFFSET ?",
            *args,
            limit + 1,
            offset,
        )
        if len(rows) > limit:
            d["partial"].append(key)
        result = []
        for row in rows[:limit]:
            if k in ("task", "project"):
                r = get(db, k, row["id"], row.get("project_id") or row["id"])
                if k == "project":
                    r["updated_at"] = row["updated_at"]
            else:
                r = unpack(row)
            result.append(r)
        d[key] = result
    d["projects"].sort(key=lambda x: not x.get("pinned"))
    gpu_count = 0
    gpu_probed = False
    for r in db.rows("SELECT * FROM resource ORDER BY rowid DESC LIMIT 100"):
        prof = json.loads(r["profile_summary"]) if r["profile_summary"] else {}
        bud = queue.budget(db, r["id"])
        gpu = prof.get("gpu") or {}
        if (
            r["lifecycle"] == "registered"
            and r["connectivity"] == "online"
            and gpu.get("status") == "ok"
        ):
            gpu_probed = True
            gpu_count += len(gpu.get("snapshot") or [])
        d["resources"].append(
            dict(
                **r,
                **bud,
                kind="resource",
                name=r["alias"],
                state=r["lifecycle"],
                profile=prof,
                updated_at=r["last_probe_at"] or r["last_seen_at"] or "",
            )
        )
    d["gpu"] = f"{gpu_count} probed" if gpu_probed else "Unknown"
    legacy_runs = _legacy_runs(db, pid)
    d["runs"] = legacy_runs + [
        x for x in d["executions"] if x.get("exec_kind") == "Compute"
    ]
    d["metrics"] = (
        db.rows(
            "SELECT run_id,name,step,value,unit,split,source,observed_at FROM metric WHERE project_id=? ORDER BY name,step LIMIT 2000",
            pid,
        )
        if pid
        else []
    )
    d["executions"] = d["executions"] + legacy_runs + _legacy_infra(db, pid)
    d["executions"].sort(key=lambda x: x.get("updated_at") or "", reverse=True)
    d["experiments"] = d["experiments"] + _legacy_experiments(db, pid)
    d["assets"] = d["assets"] + _legacy_assets(db, pid)
    d["notifications"] = db.rows(
        "SELECT a.*,a.issue name,'attention' kind,(SELECT count(*) FROM reminder_event e WHERE a.id=e.reminder_id) occurrences FROM reminder a ORDER BY updated_at DESC LIMIT 100"
    )
    for a in d["notifications"]:
        if a["state"] == "Snoozed" and a["until"] <= now():
            a["state"] = "Open"
        if a["state"] == "Open":
            d["attention"].append(a)
    d["events"] = db.rows(
        """SELECT e.rowid cursor,e.id,e.timestamp updated_at,'event' kind,e.entity_type||' · '||e.event_type name,e.severity state,e.entity_id,coalesce(r.project_id,t.project_id,p.id,json_extract(e.sanitized_details,'$.project_id')) project_id
 FROM event e LEFT JOIN record r ON r.id=e.entity_id LEFT JOIN task t ON t.id=e.entity_id LEFT JOIN project p ON p.id=e.entity_id WHERE e.rowid>? ORDER BY e.rowid DESC LIMIT ?""",
        int(q.get("after", 0)),
        limit,
    )
    d["drafts"] = db.rows("SELECT * FROM draft ORDER BY updated_at DESC LIMIT 100")
    for draft in d["drafts"]:
        draft["data"] = json.loads(draft.pop("body"))
    for p in d["projects"]:
        p["active_tasks"] = db.one(
            "SELECT COUNT(*) n FROM task t LEFT JOIN record r ON r.id=t.id WHERE t.project_id=? AND coalesce(r.state,t.status) NOT IN ('Done','Canceled','completed','cancelled')",
            p["id"],
        )["n"]
    if pid:
        for k in ("events", "drafts", "notifications", "attention", "projects"):
            d[k] = [r for r in d[k] if r.get("project_id") == pid]
    from . import services

    d["adapters"] = services.available_adapters()
    return d
