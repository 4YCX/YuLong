"""Read-only local snapshots, and a narrower portable handoff."""

import re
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

    return dict(
        as_of=now(),
        project=p,
        resources=db.rows(
            "SELECT id,alias,lifecycle,connectivity,last_probe_at FROM resource"
        ),
        tasks=rows("SELECT id,title,status,objective FROM task WHERE project_id=?"),
        runs=rows(
            """SELECT r.id,r.task_id,r.resource_id,r.agent_label,r.status,r.progress,r.started_at,r.ended_at,r.evidence_ref FROM run r JOIN task t ON t.id=r.task_id WHERE t.project_id=?"""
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
            r, agent_label=safe(r["agent_label"]), evidence_ref=safe(r["evidence_ref"])
        )
        for r in data["runs"]
        if not task_id or r["task_id"] == task_id
    ]
    run_ids = {r["id"] for r in runs}
    artifacts = [
        {k: a[k] for k in ("id", "run_id", "size_bytes", "sha256")}
        for a in data["artifacts"]
        if not task_id or a["run_id"] in run_ids
    ]
    ids = {a["id"] for a in artifacts}
    locations = [
        {k: v for k, v in loc.items() if k != "remote_path"}
        for loc in data["locations"]
        if loc["artifact_id"] in ids
        and loc["status"] == "available"
        and loc["verification_level"] == "hash"
    ]
    return dict(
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
            "Manual run records. No training-state validation.",
        ],
    )


def table(data):
    lines = [data["project"]["name"] + "  ·  " + data["as_of"]]
    short = {
        k: " ".join(v.split())
        for k, v in dict(
            resources="alias lifecycle connectivity last_probe_at",
            tasks="id title status",
            runs="id task_id resource_id agent_label status progress",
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
