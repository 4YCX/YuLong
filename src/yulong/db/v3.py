"""Workflow storage. Upgrade under the repository's BEGIN IMMEDIATE lock."""

from contextlib import closing
import sqlite3
from yulong.core import check, uid

DDL = """
ALTER TABLE resource ADD COLUMN max_managed_slots INTEGER NOT NULL DEFAULT 1 CHECK(max_managed_slots BETWEEN 1 AND 64);
ALTER TABLE run ADD COLUMN declared_slots INTEGER NOT NULL DEFAULT 0 CHECK(declared_slots BETWEEN 0 AND 64);
CREATE TABLE workflow(id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES project,name TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(project_id,name));
CREATE TABLE revision(id TEXT PRIMARY KEY,workflow_id TEXT NOT NULL REFERENCES workflow,number INTEGER NOT NULL,spec TEXT NOT NULL,digest TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(workflow_id,number));
CREATE TABLE node(id TEXT PRIMARY KEY,revision_id TEXT NOT NULL REFERENCES revision,key TEXT NOT NULL,task_id TEXT NOT NULL REFERENCES task,experiment_id TEXT REFERENCES experiment,
 resource_id TEXT REFERENCES resource,binding_id TEXT REFERENCES binding,snapshot_id TEXT REFERENCES snapshot,kind TEXT NOT NULL,completion TEXT NOT NULL,slots INTEGER NOT NULL,priority INTEGER NOT NULL,
 UNIQUE(revision_id,key),UNIQUE(revision_id,id));
CREATE TABLE edge(id TEXT PRIMARY KEY,revision_id TEXT NOT NULL REFERENCES revision,source TEXT NOT NULL,target TEXT NOT NULL,CHECK(source!=target),
 FOREIGN KEY(revision_id,source) REFERENCES node(revision_id,key),FOREIGN KEY(revision_id,target) REFERENCES node(revision_id,key),UNIQUE(revision_id,source,target));
CREATE TABLE flow(id TEXT PRIMARY KEY,revision_id TEXT NOT NULL REFERENCES revision,request_id TEXT NOT NULL UNIQUE,plan TEXT NOT NULL,digest TEXT NOT NULL,state TEXT NOT NULL,
 created_at TEXT NOT NULL,approved_at TEXT,started_at TEXT,finished_at TEXT,UNIQUE(revision_id,id));
CREATE TABLE item(id TEXT PRIMARY KEY,revision_id TEXT NOT NULL,flow_id TEXT NOT NULL,node_id TEXT NOT NULL,state TEXT NOT NULL,observation TEXT,observed_at TEXT,blocker TEXT,evidence TEXT,
 migration_id TEXT UNIQUE REFERENCES migration,updated_at TEXT NOT NULL,UNIQUE(flow_id,node_id),
 FOREIGN KEY(revision_id,flow_id) REFERENCES flow(revision_id,id),FOREIGN KEY(revision_id,node_id) REFERENCES node(revision_id,id));
CREATE TABLE attempt(id TEXT PRIMARY KEY,item_id TEXT NOT NULL REFERENCES item,number INTEGER NOT NULL,request_id TEXT NOT NULL UNIQUE,state TEXT NOT NULL,
 run_id TEXT UNIQUE REFERENCES run,migration_id TEXT REFERENCES migration,error_code TEXT,created_at TEXT NOT NULL,finished_at TEXT,UNIQUE(item_id,number));
CREATE UNIQUE INDEX active_attempt ON attempt(item_id) WHERE finished_at IS NULL;
CREATE TABLE reservation(id TEXT PRIMARY KEY,attempt_id TEXT NOT NULL UNIQUE REFERENCES attempt,resource_id TEXT NOT NULL REFERENCES resource,slots INTEGER NOT NULL CHECK(slots>0),acquired_at TEXT NOT NULL,released_at TEXT);
CREATE INDEX active_capacity ON reservation(resource_id) WHERE released_at IS NULL;
CREATE TABLE approval(id TEXT PRIMARY KEY,flow_id TEXT NOT NULL REFERENCES flow,item_id TEXT REFERENCES item,action TEXT NOT NULL,digest TEXT NOT NULL,created_at TEXT NOT NULL,source TEXT NOT NULL,evidence TEXT);
CREATE TABLE controller(id TEXT PRIMARY KEY,flow_id TEXT NOT NULL UNIQUE REFERENCES flow,owner TEXT NOT NULL,generation INTEGER NOT NULL,heartbeat TEXT NOT NULL,state TEXT NOT NULL);
CREATE INDEX flow_revision ON flow(revision_id);
CREATE INDEX flow_approval ON approval(flow_id);
CREATE INDEX active_run_by_resource ON run(resource_id,execution_state);
"""
TABLES = tuple(
    s.split()[2].split("(")[0]
    for s in DDL.split(";")
    if s.strip().startswith("CREATE TABLE")
)


def migrate(conn, path, backup):
    if backup:
        dest = path.with_name("before-v3-" + uid() + ".sqlite3")
        dest.touch(mode=0o600, exist_ok=False)
        with (
            closing(sqlite3.connect(path)) as src,
            closing(sqlite3.connect(dest)) as out,
        ):
            src.backup(out)
            check(
                out.execute("PRAGMA user_version").fetchone()[0] == 2
                and out.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                and not out.execute("PRAGMA foreign_key_check").fetchall(),
                "BACKUP_FAILED",
            )
    for sql in DDL.split(";"):
        if sql.strip():
            conn.execute(sql)
    for table, fields in dict(
        workflow="",
        revision="",
        node="",
        edge="",
        approval="",
        flow="revision_id,plan,digest,request_id",
        item="revision_id,flow_id,node_id",
        attempt="item_id,number,request_id,migration_id",
        reservation="attempt_id,resource_id,slots",
    ).items():
        scope = " OF " + fields if fields else ""
        for action in ("UPDATE" + scope, "DELETE"):
            conn.execute(
                f"CREATE TRIGGER guard_{table}_{action[0]} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable'); END"
            )
    check(not conn.execute("PRAGMA foreign_key_check").fetchall(), "INVALID_RELATIONS")
    conn.execute("PRAGMA user_version=3")
