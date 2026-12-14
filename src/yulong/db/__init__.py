"""SQLite repository. Only internal, constant identifiers are interpolated."""

import sqlite3
from . import v2, v3, v4
import os
from pathlib import Path
from contextlib import contextmanager
from yulong.core import uid, now, check, label, dump

SCHEMA = """
CREATE TABLE project(id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, description TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE resource(id TEXT PRIMARY KEY, alias TEXT UNIQUE NOT NULL, provider TEXT, provider_instance_id TEXT,
 lifecycle TEXT NOT NULL CHECK(lifecycle IN ('registered','retired','released')),
 connectivity TEXT NOT NULL CHECK(connectivity IN ('unknown','online','offline','auth_required','identity_mismatch')),
 first_seen_at TEXT, last_seen_at TEXT, last_probe_at TEXT, identity_evidence TEXT, profile_summary TEXT);
CREATE TABLE endpoint(id TEXT PRIMARY KEY, resource_id TEXT NOT NULL REFERENCES resource, host TEXT NOT NULL,
 port INTEGER NOT NULL CHECK(port BETWEEN 1 AND 65535), username TEXT NOT NULL, ssh_alias TEXT,
 host_key_fingerprint TEXT, credential_ref TEXT, active INTEGER NOT NULL CHECK(active IN (0,1)));
CREATE UNIQUE INDEX active_endpoint ON endpoint(resource_id) WHERE active;
CREATE TABLE task(id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES project, title TEXT NOT NULL,
 objective TEXT, status TEXT NOT NULL CHECK(status IN ('pending','running','blocked','completed','failed','cancelled')), created_at TEXT, updated_at TEXT);
CREATE TABLE run(id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES task, resource_id TEXT NOT NULL REFERENCES resource,
 agent_label TEXT, status TEXT NOT NULL CHECK(status IN ('planned','running','succeeded','failed','interrupted','unknown')),
 command_summary TEXT, cwd TEXT, started_at TEXT, ended_at TEXT, resumed_from_run_id TEXT REFERENCES run,
 progress REAL CHECK(progress BETWEEN 0 AND 100), evidence_ref TEXT);
CREATE TABLE artifact(id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES project, run_id TEXT REFERENCES run,
 kind TEXT NOT NULL, name TEXT NOT NULL, description TEXT, size_bytes INTEGER CHECK(size_bytes>=0),
 sha256 TEXT CHECK(length(sha256)=64), content_metadata TEXT, provenance TEXT, created_at TEXT);
CREATE TABLE location(id TEXT PRIMARY KEY, artifact_id TEXT NOT NULL REFERENCES artifact, resource_id TEXT NOT NULL REFERENCES resource,
 remote_path TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('unknown','available','offline','missing','corrupt')),
 observed_size_bytes INTEGER, observed_sha256 TEXT, mtime_ns INTEGER, last_checked_at TEXT,
 verification_level TEXT NOT NULL CHECK(verification_level IN ('unknown','stat','hash')),
 UNIQUE(artifact_id,resource_id,remote_path), UNIQUE(id,artifact_id));
CREATE TABLE transfer(id TEXT PRIMARY KEY,artifact_id TEXT NOT NULL REFERENCES artifact, source_location_id TEXT NOT NULL,
 target_resource_id TEXT NOT NULL REFERENCES resource, target_path TEXT NOT NULL, mode TEXT NOT NULL CHECK(mode IN ('direct','relay','reuse')),
 status TEXT NOT NULL CHECK(status IN ('planned','running','verifying','completed','interrupted','failed','cancelled')),
 bytes_total INTEGER NOT NULL, bytes_confirmed INTEGER CHECK(bytes_confirmed BETWEEN 0 AND bytes_total),
 started_at TEXT, updated_at TEXT, error_code TEXT, target_location_id TEXT, peer_config TEXT, elapsed_ms INTEGER, attempt TEXT,
 FOREIGN KEY(source_location_id,artifact_id) REFERENCES location(id,artifact_id),
 FOREIGN KEY(target_location_id,artifact_id) REFERENCES location(id,artifact_id),
 CHECK(status!='completed' OR (target_location_id IS NOT NULL AND bytes_confirmed=bytes_total)));
CREATE UNIQUE INDEX busy_target ON transfer(target_resource_id,target_path) WHERE status IN ('planned','running','verifying','interrupted');
CREATE TABLE event(id TEXT PRIMARY KEY,timestamp TEXT NOT NULL,entity_type TEXT NOT NULL,entity_id TEXT NOT NULL,
 event_type TEXT NOT NULL,severity TEXT NOT NULL,sanitized_details TEXT NOT NULL);
CREATE INDEX events ON event(entity_id,timestamp);
CREATE INDEX lookup_path ON location(resource_id,remote_path);
"""
TABLES = (
    "project",
    "resource",
    "endpoint",
    "task",
    "run",
    "artifact",
    "location",
    "transfer",
    *v2.TABLES,
    *v3.TABLES,
)


class DB:
    def __init__(self, directory):
        root = Path(directory).expanduser()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        check(
            not root.is_symlink()
            and root.stat().st_uid == os.getuid()
            and not root.stat().st_mode & 0o077,
            "PRIVATE_DIRECTORY_REQUIRED",
        )
        self.root = root
        path = root / "yulong.sqlite3"
        check(not path.is_symlink(), "UNSAFE_DATABASE")
        self.conn = sqlite3.connect(path, timeout=10, isolation_level=None)
        path.chmod(0o600)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA busy_timeout=10000")
        self.conn.execute("PRAGMA journal_mode=WAL")
        with self.tx():
            version = self.conn.execute("PRAGMA user_version").fetchone()[0]
            check(version <= 4, "SCHEMA_TOO_NEW")
            if version == 0:
                for sql in SCHEMA.split(";"):
                    if sql.strip():
                        self.conn.execute(sql)
                self.conn.execute("PRAGMA user_version=1")
            if version < 2:
                v2.migrate(self.conn, path, version == 1)
            if version < 3:
                v3.migrate(self.conn, path, version == 2)
            if version < 4:
                v4.migrate(self.conn, path, version == 3)

    @contextmanager
    def tx(self):
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise

    def rows(self, sql, *args):
        return [dict(r) for r in self.conn.execute(sql, args)]

    def one(self, sql, *args):
        rows = self.rows(sql, *args)
        check(rows, "NOT_FOUND")
        check(len(rows) == 1, "AMBIGUOUS")
        return rows[0]

    def get(self, table, ref):
        assert table in TABLES
        suffix = {"resource": " OR alias=?", "project": " OR name=?"}.get(table, "")
        return self.one(
            f"SELECT * FROM {table} WHERE id=?" + suffix,
            ref,
            *((ref,) if suffix else ()),
        )

    def event(self, table, id, kind, severity="info", **details):
        self.conn.execute(
            "INSERT INTO event VALUES(?,?,?,?,?,?,?)",
            (uid(), now(), table, id, kind, severity, dump(details)),
        )

    def add(self, table, **fields):
        assert table in TABLES and self.conn.in_transaction
        id = uid()
        self.conn.execute(
            f"INSERT INTO {table}(id,{','.join(fields)}) VALUES(?{',?' * len(fields)})",
            (id, *fields.values()),
        )
        self.event(table, id, "created", **audit(fields))
        return self.get(table, id)

    def change(self, table, id, **fields):
        assert table in TABLES and self.conn.in_transaction
        self.conn.execute(
            f"UPDATE {table} SET " + ",".join(k + "=?" for k in fields) + " WHERE id=?",
            (*fields.values(), id),
        )
        self.event(table, id, "updated", **audit(fields))
        return self.get(table, id)

    def project(self, name, description=""):
        with self.tx():
            if self.rows("SELECT id FROM project WHERE name=?", label(name)):
                return self.get("project", name)
            return self.add(
                "project",
                name=name,
                description=description,
                created_at=now(),
                updated_at=now(),
            )


def audit(fields):
    keys = (
        "state",
        "blocker",
        "action",
        "slots",
        "lifecycle",
        "connectivity",
        "status",
        "verification_level",
        "error_code",
        "bytes_confirmed",
        "mode",
        "progress",
        "active",
        "step",
        "execution_state",
        "observation",
        "byte_integrity",
        "resume_validation",
        "verified_prefix_bytes",
        "bytes_sent_this_attempt",
    )
    return {k: fields[k] for k in keys if k in fields}
