"""Additive, project-scoped records with immutable history. Never rebuild v1–v3."""

from contextlib import closing
import sqlite3
from yulong.core import uid, check

DDL = """
CREATE TABLE record(id TEXT PRIMARY KEY,kind TEXT NOT NULL,project_id TEXT REFERENCES project,
 name TEXT NOT NULL,state TEXT NOT NULL,revision INTEGER NOT NULL,details TEXT NOT NULL CHECK(json_valid(details)),
 created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE INDEX record_scope ON record(project_id,kind,state,updated_at);
CREATE TABLE record_revision(record_id TEXT NOT NULL REFERENCES record,number INTEGER NOT NULL,parent INTEGER,
 snapshot TEXT NOT NULL,digest TEXT NOT NULL,author TEXT NOT NULL,reason TEXT NOT NULL,created_at TEXT NOT NULL,
 PRIMARY KEY(record_id,number));
CREATE TABLE receipt(request_id TEXT PRIMARY KEY,digest TEXT NOT NULL,result TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE reminder(id TEXT PRIMARY KEY,project_id TEXT REFERENCES project,entity_id TEXT NOT NULL,
 issue TEXT NOT NULL,state TEXT NOT NULL,seen INTEGER NOT NULL,until TEXT,resolution TEXT,updated_at TEXT NOT NULL);
CREATE UNIQUE INDEX reminder_issue ON reminder(ifnull(project_id,''),entity_id,issue);
CREATE TABLE reminder_event(reminder_id TEXT REFERENCES reminder,event_id TEXT UNIQUE REFERENCES event);
CREATE TABLE draft(project_id TEXT NOT NULL REFERENCES project,editor TEXT NOT NULL,object_id TEXT NOT NULL,base INTEGER NOT NULL,
 body TEXT NOT NULL,updated_at TEXT NOT NULL,PRIMARY KEY(project_id,editor,object_id));
CREATE TABLE metric(project_id TEXT NOT NULL REFERENCES project,run_id TEXT NOT NULL,name TEXT NOT NULL,step REAL NOT NULL,value REAL NOT NULL,unit TEXT,split TEXT,source TEXT,observed_at TEXT);
CREATE INDEX series ON metric(run_id,name,step);
"""


def migrate(c, path, backup):
    if backup:
        dest = path.with_name("before-v4-" + uid() + ".sqlite3")
        dest.touch(mode=0o600, exist_ok=False)
        with (
            closing(sqlite3.connect(path)) as src,
            closing(sqlite3.connect(dest)) as out,
        ):
            src.backup(out)
            check(
                out.execute("PRAGMA user_version").fetchone()[0] == 3
                and out.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                and not out.execute("PRAGMA foreign_key_check").fetchall(),
                "BACKUP_FAILED",
            )
    for sql in DDL.split(";"):
        if sql.strip():
            c.execute(sql)
    for name in ("record_revision", "reminder_event", "receipt"):
        for action in ("UPDATE", "DELETE"):
            c.execute(
                f"CREATE TRIGGER guard_{name}_{action} BEFORE {action} ON {name} BEGIN SELECT RAISE(ABORT,'immutable'); END"
            )
    check(
        not c.execute("PRAGMA foreign_key_check").fetchall()
        and c.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
        "INVALID_RELATIONS",
    )
    c.execute("PRAGMA user_version=4")
