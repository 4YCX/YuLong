"""Read-only local snapshots, and a narrower portable handoff."""

import re
from yulong.artifacts import checkpoints
from yulong.core import now, check


def configure(groups, commands):
    for name in ("status", "report"):
        p = groups.add_parser(name)
        p.add_argument("--project", required=True)
        p.add_argument("--format", choices=("table", "json"), default="table")
    export = commands(groups.add_parser("handoff"), "export")["export"]
    export.add_argument("--project", required=True)
    export.add_argument("--task")


def summary(db, project):
    p = db.get("project", project)

    def rows(sql):
        return db.rows(sql, p["id"])

    sets = []
    for row in rows(
        "SELECT c.id FROM checkpoint c JOIN run r ON c.run_id=r.id JOIN task t ON t.id=r.task_id WHERE t.project_id=?"
    ):
        obj = checkpoints.show(db, row["id"])
        sets.append({k: v for k, v in obj.items() if k not in ("members", "format")})
    return dict(
        schema_version=2,
        bindings=rows("SELECT * FROM binding WHERE project_id=?"),
        snapshots=rows(
            "SELECT s.id,s.binding_id,s.git_commit,s.config_hash,s.reproducible,s.created_at FROM snapshot s JOIN binding b ON s.binding_id=b.id WHERE b.project_id=?"
        ),
        dependencies=rows(
            "SELECT d.experiment_id,d.artifact_id FROM dependency d JOIN experiment e ON e.id=d.experiment_id JOIN task t ON t.id=e.task_id WHERE t.project_id=?"
        ),
        experiments=rows(
            "SELECT e.* FROM experiment e JOIN task t ON e.task_id=t.id WHERE t.project_id=?"
        ),
        checkpoints=sets,
        migrations=rows(
            "SELECT m.id,m.experiment_id,m.checkpoint_id,m.snapshot_id,m.status,m.created_at,m.last_error FROM migration m JOIN experiment e ON m.experiment_id=e.id JOIN task t ON t.id=e.task_id WHERE t.project_id=?"
        ),
        steps=rows(
            "SELECT s.id,s.kind,s.status,s.migration_id,s.ordinal,s.output_id,s.transfer_id,s.attempts FROM stage s JOIN migration m ON s.migration_id=m.id JOIN experiment e ON m.experiment_id=e.id JOIN task t ON t.id=e.task_id WHERE t.project_id=?"
        ),
        as_of=now(),
        project=p,
        resources=db.rows(
            "SELECT id,alias,lifecycle,connectivity,last_probe_at FROM resource"
        ),
        tasks=rows("SELECT id,title,status,objective FROM task WHERE project_id=?"),
        runs=rows(
            """SELECT r.id,r.task_id,r.resource_id,r.kind,r.experiment_id,r.snapshot_id,r.migration_id,r.resumed_from_run_id,r.agent_label,r.status,r.execution_state,r.observation,r.last_observed_at,r.step,r.exit_code,r.error_code,r.progress,r.started_at,r.ended_at,r.evidence_ref FROM run r JOIN task t ON t.id=r.task_id WHERE t.project_id=?"""
        ),
        artifacts=rows(
            "SELECT id,name,kind,run_id,size_bytes,sha256 FROM artifact WHERE project_id=?"
        ),
        locations=rows(
            """SELECT l.id,l.artifact_id,l.resource_id,l.remote_path,l.status,l.verification_level,l.last_checked_at FROM location l JOIN artifact a ON l.artifact_id=a.id WHERE a.project_id=?"""
        ),
        transfers=rows(
            """SELECT t.id,t.artifact_id,t.target_resource_id,t.mode,t.status,t.bytes_confirmed,t.bytes_total,t.elapsed_ms,t.updated_at,t.error_code FROM transfer t JOIN artifact a ON t.artifact_id=a.id WHERE a.project_id=?"""
        ),
    )


def safe(s):
    if s is None:
        return None
    if re.search(
        r"[/\\@:=]|(?:\d{1,3}\.){3}\d|token|secret|passwd|password|密[码钥]|gh[pousr]_|[a-z0-9_-]{25,}",
        s,
        re.I,
    ):
        return "[redacted]"
    if re.search(r"\b[\w-]+(?:\.[\w-]+)+\b|\bbearer\b|\bsk-|凭据|口令", s, re.I):
        return "[redacted]"
    return s[:200] if s.isprintable() else "[redacted]"


def handoff(data, task_id):
    p = data["project"]
    tasks = [
        dict(t, title=safe(t["title"]), objective=safe(t["objective"]))
        for t in data["tasks"]
        if not task_id or t["id"] == task_id
    ]
    check(not task_id or tasks, "NOT_FOUND")
    runs = [
        dict(
            r,
            agent_label=safe(r["agent_label"]),
            evidence_ref=r["id"] if r["kind"] == "managed" else safe(r["evidence_ref"]),
        )
        for r in data["runs"]
        if not task_id or r["task_id"] == task_id
    ]
    run_ids = {r["id"] for r in runs}
    task_experiments = {
        e["id"] for e in data["experiments"] if not task_id or e["task_id"] == task_id
    }
    dependencies = [
        d for d in data["dependencies"] if d["experiment_id"] in task_experiments
    ]
    inputs = {d["artifact_id"] for d in dependencies}
    artifacts = [
        {k: a[k] for k in ("id", "run_id", "size_bytes", "sha256")}
        for a in data["artifacts"]
        if not task_id or a["run_id"] in run_ids or a["id"] in inputs
    ]
    ids = {a["id"] for a in artifacts}
    locations = [
        {k: v for k, v in loc.items() if k != "remote_path"}
        for loc in data["locations"]
        if loc["artifact_id"] in ids
        and loc["status"] == "available"
        and loc["verification_level"] == "hash"
    ]
    experiments = [
        dict(
            id=e["id"],
            task_id=e["task_id"],
            revision=e["revision"],
            objective=safe(e["objective"]),
            snapshot_id=e["snapshot_id"],
            target_steps=e["target_steps"],
            spec_digest=e["spec_digest"],
        )
        for e in data["experiments"]
        if not task_id or e["task_id"] == task_id
    ]
    eids = {e["id"] for e in experiments}
    migrations = [m for m in data["migrations"] if m["experiment_id"] in eids]
    mids = {m["id"] for m in migrations}
    steps = [
        s for s in data["steps"] if s["migration_id"] in mids and s["status"] != "done"
    ]
    blockers = [m["last_error"] for m in migrations if m["last_error"]] + [
        r["error_code"] for r in runs if r.get("error_code")
    ]
    snapshots = {e["snapshot_id"] for e in experiments} | {
        m["snapshot_id"] for m in migrations
    }
    return dict(
        schema_version=2,
        experiments=experiments,
        dependencies=dependencies,
        unverified_artifacts=sorted(ids - {loc["artifact_id"] for loc in locations}),
        checkpoints=[c for c in data["checkpoints"] if c["experiment_id"] in eids],
        migrations=migrations,
        bindings=[
            {k: b[k] for k in ("id", "resource_id", "last_observed_at", "status")}
            for b in data["bindings"]
            if b["id"]
            in {s["binding_id"] for s in data["snapshots"] if s["id"] in snapshots}
        ],
        snapshots=[s for s in data["snapshots"] if s["id"] in snapshots],
        remaining_steps=steps,
        blockers=blockers,
        next_action="inspect_blockers"
        if blockers
        else "verify_inputs"
        if any(aid not in {loc["artifact_id"] for loc in locations} for aid in inputs)
        else "review_plan"
        if steps
        else "verify_and_resume"
        if any(
            m["status"] == "ready"
            and not any(r.get("migration_id") == m["id"] for r in runs)
            for m in migrations
        )
        else "refresh_runs"
        if any(r["status"] in ("running", "planned") for r in runs)
        else "review_results",
        as_of=data["as_of"],
        project=dict(id=p["id"], name=safe(p["name"]), goal=safe(p["description"])),
        tasks=tasks,
        runs=runs,
        artifacts=artifacts,
        verified_locations=locations,
        pending=[
            t["id"] for t in tasks if t["status"] not in ("completed", "cancelled")
        ],
        limitations=[
            "Last observed only. Resolve location IDs privately with artifact show and reverify.",
            "Manual records are declarations. Managed status is the latest remote observation. Check resume_validation separately.",
        ],
    )


def table(data):
    lines = [data["project"]["name"] + "  ·  " + data["as_of"]]
    short = {
        k: " ".join(v.split())
        for k, v in dict(
            resources="alias lifecycle connectivity last_probe_at",
            tasks="id title status",
            runs="id task_id resource_id kind status observation step progress",
            bindings="id resource_id status last_observed_at",
            experiments="id task_id name revision target_steps",
            checkpoints="id run_id step byte_integrity resume_validation single_copy_risk",
            migrations="id experiment_id status last_error",
            artifacts="id name size_bytes",
            locations="artifact_id resource_id status verification_level remote_path",
            transfers="id mode status bytes_confirmed bytes_total elapsed_ms error_code",
        ).items()
    }
    alias = {r["id"]: r["alias"] for r in data["resources"]}
    for section, columns in short.items():
        keys = columns.split()
        lines.append("\n" + section.upper() + "  " + str(len(data[section])))
        if not data[section]:
            continue

        def cell(k, v):
            if v is None:
                return "-"
            if k == "resource_id":
                return alias[v]
            if k == "progress":
                return f"{v:g}%"
            if k.endswith("id"):
                return v[:8]
            return str(v)

        rows = [keys] + [[cell(k, item[k]) for k in keys] for item in data[section]]
        widths = [max(map(len, col)) for col in zip(*rows)]
        lines.extend(
            "  ".join(v.ljust(w) for v, w in zip(row, widths)).rstrip() for row in rows
        )
    return "\n".join(lines)


def execute(db, a):
    db.conn.execute("BEGIN")
    try:
        data = summary(db, a.project)
    finally:
        db.conn.rollback()
    if a.group == "handoff":
        return handoff(data, a.task)
    return data if a.json or a.format == "json" else table(data)
