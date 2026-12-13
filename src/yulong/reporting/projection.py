"""Consistent local views. No probing, file IO or reconciliation on read paths."""

from collections import Counter, defaultdict
from datetime import datetime, UTC
import json
from yulong import reporting
from yulong.orchestration import queue
from yulong.core import check, now


def read(db, query, *args):
    db.conn.execute("BEGIN")
    try:
        return query(db, *args)
    finally:
        db.conn.rollback()


def pick(row, keys):
    return {k: row[k] for k in keys.split()}


def freshness(row):
    if row["kind"] == "manual":
        return "declared"
    if (
        row["execution_state"] in ("starting", "running")
        and row["observation"] == "observed"
        and row["last_observed_at"]
        and (
            datetime.now(UTC) - datetime.fromisoformat(row["last_observed_at"])
        ).total_seconds()
        > 30
    ):
        return "stale"
    return row["observation"]


def project(db, ref, execution=None, all_resources=False):
    data = reporting.summary(db, ref)
    pid = data["project"]["id"]

    def rows(sql):
        return db.rows(sql, pid)

    data.update(
        view_version=1,
        workflows=rows("SELECT * FROM workflow WHERE project_id=? ORDER BY rowid DESC"),
        revisions=rows(
            "SELECT v.* FROM revision v JOIN workflow w ON w.id=v.workflow_id WHERE w.project_id=? ORDER BY v.rowid DESC"
        ),
        flows=rows(
            """SELECT f.id,f.revision_id,f.state,f.created_at,f.approved_at,f.started_at,f.finished_at,f.digest,w.name,r.number FROM flow f JOIN revision r ON r.id=f.revision_id JOIN workflow w ON w.id=r.workflow_id WHERE w.project_id=? ORDER BY f.rowid DESC"""
        ),
    )
    if execution:
        check(
            any(f["id"] == execution for f in data["flows"]), "CROSS_PROJECT_REFERENCE"
        )
    elif data["flows"]:
        execution = data["flows"][0]["id"]
    flow = queue.snapshot(db, execution) if execution else None
    data["flow"] = flow
    data["controllers"] = rows(
        """SELECT c.flow_id,c.state,c.generation,c.heartbeat FROM controller c JOIN flow f ON f.id=c.flow_id JOIN revision r ON r.id=f.revision_id JOIN workflow w ON w.id=r.workflow_id WHERE w.project_id=?"""
    )
    data["attempts"] = rows(
        """SELECT a.id,a.item_id,a.number,a.state,a.run_id,a.migration_id,a.error_code,a.created_at,a.finished_at,i.flow_id,n.key FROM attempt a JOIN item i ON a.item_id=i.id JOIN node n ON i.node_id=n.id JOIN task t ON t.id=n.task_id WHERE t.project_id=? ORDER BY a.rowid"""
    )
    data["approvals"] = rows(
        """SELECT a.* FROM approval a JOIN flow f ON a.flow_id=f.id JOIN revision r ON r.id=f.revision_id JOIN workflow w ON w.id=r.workflow_id WHERE w.project_id=?"""
    )
    for coll, sql, key in [
        (
            "runs",
            "SELECT r.id,r.metrics,r.declared_slots,r.cwd FROM run r JOIN task t ON r.task_id=t.id WHERE t.project_id=?",
            "id",
        ),
        (
            "snapshots",
            "SELECT s.id,e.manifest,e.python_path FROM snapshot s JOIN binding b ON b.id=s.binding_id JOIN environment e ON e.id=s.environment_id WHERE b.project_id=?",
            "id",
        ),
        (
            "transfers",
            "SELECT t.id,t.observed_bytes,t.verified_prefix_bytes,t.bytes_sent_this_attempt,t.attempt_number FROM transfer t JOIN artifact a ON a.id=t.artifact_id WHERE a.project_id=?",
            "id",
        ),
        (
            "migrations",
            "SELECT m.id,m.details,m.plan_digest FROM migration m JOIN experiment e ON e.id=m.experiment_id JOIN task t ON t.id=e.task_id WHERE t.project_id=?",
            "id",
        ),
    ]:
        more = {row[key]: row for row in rows(sql)}
        for item in data[coll]:
            item.update(more[item[key]])
    for c in data["checkpoints"]:
        c["members"] = db.rows("SELECT * FROM member WHERE checkpoint_id=?", c["id"])
    for m in data["migrations"]:
        m["details"] = json.loads(m["details"])
    exps = {e["id"]: e for e in data["experiments"]}
    for r in data["runs"]:
        e = exps.get(r["experiment_id"])
        r["target_steps"] = (
            e["target_steps"] if e and json.loads(e["spec"]).get("progress") else None
        )
        r["process_started_at"] = None
        if r["kind"] == "managed" and r["evidence_ref"]:
            r["process_started_at"] = json.loads(r["evidence_ref"]).get(
                "process_started_at"
            )
        r["observation"] = freshness(r)
        r["metrics"] = json.loads(r["metrics"] or "{}")
    data["task_counts"] = dict(Counter(t["status"] for t in data["tasks"]))
    if flow:
        flow["counts"] = dict(Counter(n["state"] for n in flow["nodes"]))
        by_run = {r["id"]: r for r in data["runs"]}
        for n in flow["nodes"]:
            if n["run_id"] and by_run[n["run_id"]]["observation"] in (
                "stale",
                "unknown",
            ):
                n["observation"] = by_run[n["run_id"]]["observation"]
    related = {
        x["resource_id"] for key in ("runs", "bindings", "locations") for x in data[key]
    }
    related.update(t["target_resource_id"] for t in data["transfers"])
    data["resources"] = [
        r for r in data["resources"] if all_resources or r["id"] in related
    ]
    for r in data["resources"]:
        rid = r["id"]
        r.update(
            queue.budget(db, rid),
            related=rid in related,
            run_count=sum(x["resource_id"] == rid for x in data["runs"]),
            location_count=sum(x["resource_id"] == rid for x in data["locations"]),
        )
    return data


def activity(db, ref, limit=100, before=None):
    check(1 <= limit <= 500, "INVALID_LIMIT")
    pid = db.get("project", ref)["id"]
    # Scope by relationships, including events for all historical executions.
    sql = """WITH
    tasks AS (SELECT id FROM task WHERE project_id=:pid),
    runs AS (SELECT id FROM run WHERE task_id IN tasks),
    art AS (SELECT id FROM artifact WHERE project_id=:pid),
    ck AS (SELECT id FROM checkpoint WHERE run_id IN runs),
    exp AS (SELECT id FROM experiment WHERE task_id IN tasks),
    plans AS (SELECT id FROM migration WHERE experiment_id IN exp),
    rev AS (SELECT id FROM revision WHERE workflow_id IN (SELECT id FROM workflow WHERE project_id=:pid)),
    flows AS (SELECT id FROM flow WHERE revision_id IN rev),
    nodes AS (SELECT id FROM item WHERE flow_id IN flows),
    tries AS (SELECT id FROM attempt WHERE item_id IN nodes),
    roots AS (SELECT id FROM binding WHERE project_id=:pid),
    ids AS (SELECT :pid UNION SELECT id FROM tasks UNION SELECT id FROM runs UNION SELECT id FROM art
      UNION SELECT id FROM location WHERE artifact_id IN art UNION SELECT id FROM transfer WHERE artifact_id IN art
      UNION SELECT id FROM ck UNION SELECT id FROM member WHERE checkpoint_id IN ck UNION SELECT id FROM exp
      UNION SELECT id FROM plans UNION SELECT id FROM stage WHERE migration_id IN plans
      UNION SELECT id FROM workflow WHERE project_id=:pid UNION SELECT id FROM rev UNION SELECT id FROM flows
      UNION SELECT id FROM nodes UNION SELECT id FROM node WHERE revision_id IN rev UNION SELECT id FROM tries
      UNION SELECT id FROM reservation WHERE attempt_id IN tries UNION SELECT id FROM approval WHERE flow_id IN flows
      UNION SELECT id FROM roots UNION SELECT id FROM snapshot WHERE binding_id IN roots
      UNION SELECT resource_id FROM binding WHERE id IN roots UNION SELECT resource_id FROM run WHERE id IN runs
      UNION SELECT resource_id FROM location WHERE artifact_id IN art)
    SELECT rowid seq,* FROM event WHERE entity_id IN ids AND rowid<:before ORDER BY rowid DESC LIMIT :lim"""
    result = db.conn.execute(
        sql,
        dict(pid=pid, before=before if before is not None else 2**63 - 1, lim=limit),
    )
    return dict(view_version=1, as_of=now(), events=[dict(r) for r in result])


def handoff(db, fid):
    v = queue.snapshot(db, fid)
    edges = defaultdict(list)
    bykey = {n["key"]: n["id"] for n in v["nodes"]}
    for a, b in v["plan"]["spec"]["edges"]:
        edges[b].append(bykey[a])
    nodes = []
    for n in v["nodes"]:
        h = pick(
            n,
            "id node_id task_id kind completion state experiment_id resource_id actual_resource_id snapshot_id run_id migration_id step target_steps observation observed_at evidence blocker updated_at",
        )
        h["parents"] = edges[n["key"]]
        h["source"] = "user_declaration" if n["kind"] == "manual_gate" else "managed"
        h["attempts"] = db.rows(
            "SELECT id,number,run_id,migration_id,state,error_code FROM attempt WHERE item_id=? ORDER BY number",
            n["id"],
        )
        h["checkpoints"] = db.rows(
            "SELECT c.id,c.step,c.run_id,c.resume_validation FROM checkpoint c JOIN attempt a ON c.run_id=a.run_id WHERE a.item_id=?",
            n["id"],
        )
        for c in h["checkpoints"]:
            detail = reporting.checkpoints.show(db, c["id"])
            c["byte_integrity"] = detail["byte_integrity"]
            c["artifact_ids"] = [x["artifact_id"] for x in detail["members"]]
        if n["run_id"]:
            h["observation"] = freshness(db.get("run", n["run_id"]))
        nodes.append(h)
    return dict(
        schema_version=1,
        as_of=now(),
        project_id=v["plan"]["project_id"],
        workflow_id=db.get("revision", v["revision_id"])["workflow_id"],
        revision_id=v["revision_id"],
        execution_id=fid,
        state=v["state"],
        nodes=nodes,
        remaining=[n["id"] for n in nodes if n["state"] != "succeeded"],
        limitations=[
            "Last observations only. Reverify locations. Manual gates are user declarations."
        ],
    )


def configure(groups, commands):
    parsers = commands(groups.add_parser("view"), "project activity")
    for p in parsers.values():
        p.add_argument("--project", required=True)
    parsers["project"].add_argument("--execution")
    parsers["project"].add_argument("--global-pool", action="store_true")
    parsers["activity"].add_argument("--limit", type=int, default=100)
    parsers["activity"].add_argument("--before", type=int)


def execute(db, a):
    if a.action == "handoff":
        return read(db, handoff, a.id)
    if a.action == "project":
        return read(db, project, a.project, a.execution, a.global_pool)
    return read(db, activity, a.project, a.limit, a.before)
