"""Additive v1 → v2 DDL. Called only inside the migration transaction."""

import sqlite3
from contextlib import closing
from yulong.core import check, uid

DDL = """
CREATE TABLE binding(id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES project, resource_id TEXT REFERENCES resource,
 path TEXT NOT NULL, purpose TEXT NOT NULL, created_at TEXT NOT NULL, last_observed_at TEXT,status TEXT NOT NULL);
CREATE UNIQUE INDEX bound_root ON binding(project_id,ifnull(resource_id,''),path);
CREATE TABLE environment(id TEXT PRIMARY KEY, python_path TEXT NOT NULL, manifest TEXT NOT NULL, digest TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE snapshot(id TEXT PRIMARY KEY,binding_id TEXT NOT NULL REFERENCES binding, environment_id TEXT NOT NULL REFERENCES environment,
 git_commit TEXT,dirty INTEGER,reproducible INTEGER NOT NULL,config_path TEXT,config_hash TEXT, evidence TEXT NOT NULL,created_at TEXT NOT NULL,manifest_version INTEGER DEFAULT 1);
CREATE TABLE experiment(id TEXT PRIMARY KEY,task_id TEXT NOT NULL REFERENCES task,snapshot_id TEXT NOT NULL REFERENCES snapshot,
 name TEXT NOT NULL,revision INTEGER NOT NULL,objective TEXT NOT NULL,target_steps INTEGER NOT NULL CHECK(target_steps>0),
 spec TEXT NOT NULL,spec_digest TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(task_id,name,revision), UNIQUE(task_id,spec_digest));
CREATE TABLE dependency(id TEXT PRIMARY KEY,experiment_id TEXT NOT NULL REFERENCES experiment,artifact_id TEXT NOT NULL REFERENCES artifact,UNIQUE(experiment_id,artifact_id));
CREATE TABLE checkpoint(id TEXT PRIMARY KEY,experiment_id TEXT NOT NULL REFERENCES experiment,run_id TEXT NOT NULL REFERENCES run,
 step INTEGER NOT NULL,format TEXT NOT NULL,digest TEXT NOT NULL,sealed_at TEXT NOT NULL,byte_integrity TEXT NOT NULL,
 resume_validation TEXT NOT NULL DEFAULT 'not_run',UNIQUE(run_id,step));
CREATE TABLE member(id TEXT PRIMARY KEY,checkpoint_id TEXT NOT NULL REFERENCES checkpoint,artifact_id TEXT NOT NULL REFERENCES artifact,
 roles TEXT NOT NULL,entry INTEGER NOT NULL,UNIQUE(checkpoint_id,artifact_id));
CREATE TABLE migration(id TEXT PRIMARY KEY,experiment_id TEXT NOT NULL REFERENCES experiment,checkpoint_id TEXT NOT NULL REFERENCES checkpoint,
 snapshot_id TEXT NOT NULL REFERENCES snapshot,plan_digest TEXT NOT NULL,details TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,approved_at TEXT,last_error TEXT);
CREATE TABLE stage(id TEXT PRIMARY KEY,migration_id TEXT NOT NULL REFERENCES migration,ordinal INTEGER NOT NULL,kind TEXT NOT NULL,artifact_id TEXT REFERENCES artifact,
 source_id TEXT REFERENCES location,target_path TEXT,transfer_id TEXT REFERENCES transfer,output_id TEXT REFERENCES location,status TEXT NOT NULL,attempts INTEGER DEFAULT 0,
 evidence TEXT,updated_at TEXT NOT NULL,UNIQUE(migration_id,ordinal));
ALTER TABLE run ADD COLUMN kind TEXT NOT NULL DEFAULT 'manual' CHECK(kind IN ('manual','managed'));
ALTER TABLE run ADD COLUMN experiment_id TEXT REFERENCES experiment;
ALTER TABLE run ADD COLUMN snapshot_id TEXT REFERENCES snapshot;
ALTER TABLE run ADD COLUMN migration_id TEXT REFERENCES migration;
ALTER TABLE run ADD COLUMN execution_state TEXT;
ALTER TABLE run ADD COLUMN observation TEXT;
ALTER TABLE run ADD COLUMN last_observed_at TEXT;
ALTER TABLE run ADD COLUMN exit_code INTEGER;
ALTER TABLE run ADD COLUMN runner TEXT;
ALTER TABLE run ADD COLUMN step INTEGER;
ALTER TABLE run ADD COLUMN metrics TEXT;
ALTER TABLE run ADD COLUMN request_id TEXT;
ALTER TABLE run ADD COLUMN error_code TEXT;
CREATE UNIQUE INDEX run_request ON run(request_id);
CREATE UNIQUE INDEX migration_run ON run(migration_id);
ALTER TABLE transfer ADD COLUMN verified_prefix_bytes INTEGER;
ALTER TABLE transfer ADD COLUMN bytes_sent_this_attempt INTEGER;
ALTER TABLE transfer ADD COLUMN observed_bytes INTEGER;
ALTER TABLE transfer ADD COLUMN attempt_number INTEGER NOT NULL DEFAULT 0;
ALTER TABLE transfer ADD COLUMN stage_id TEXT REFERENCES stage;
CREATE UNIQUE INDEX one_stage_transfer ON transfer(stage_id);
"""
TABLES = (
    "binding",
    "environment",
    "snapshot",
    "experiment",
    "dependency",
    "checkpoint",
    "member",
    "migration",
    "stage",
)


def migrate(conn, path, backup):
    if backup:
        target = path.with_name("before-v2-" + uid() + ".sqlite3")
        target.touch(mode=0o600, exist_ok=False)
        with (
            closing(sqlite3.connect(path)) as source,
            closing(sqlite3.connect(target)) as dest,
        ):
            source.backup(dest)
            check(
                dest.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "BACKUP_FAILED",
            )
    for sql in DDL.split(";"):
        if sql.strip():
            conn.execute(sql)
    for table in ("snapshot", "environment", "experiment", "dependency", "member"):
        conn.execute(
            f"CREATE TRIGGER immutable_{table} BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT,'immutable'); END"
        )
    check(not conn.execute("PRAGMA foreign_key_check").fetchall(), "INVALID_RELATIONS")
    conn.execute("PRAGMA user_version=2")
