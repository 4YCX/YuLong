"""Local database health and private, non-overwriting snapshots."""

from contextlib import closing
import sqlite3
import platform
from yulong.core import now, uid, check
from .services import available_adapters


def diagnostics(db):
    return dict(
        version="0.0.4",
        schema=db.one("PRAGMA user_version")["user_version"],
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
        integrity=db.one("PRAGMA quick_check")["quick_check"],
        foreign_key_issues=len(db.rows("PRAGMA foreign_key_check")),
        bytes=db.one("PRAGMA page_count")["page_count"]
        * db.one("PRAGMA page_size")["page_size"],
        checked_at=now(),
        adapters=[
            dict(id=r["id"], level=r["level"], detected=r["detected"])
            for r in available_adapters()
        ],
        errors=db.rows(
            "SELECT timestamp,entity_type,event_type FROM event WHERE severity='error' ORDER BY rowid DESC LIMIT 15"
        ),
    )


def backup(db, q):
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    dest = db.root / ("backup-" + uid() + ".sqlite3")
    dest.touch(mode=0o600, exist_ok=False)
    try:
        with closing(sqlite3.connect(dest)) as out:
            db.conn.backup(out)
            check(
                out.execute("PRAGMA quick_check").fetchone() == ("ok",)
                and not out.execute("PRAGMA foreign_key_check").fetchall(),
                "BACKUP_FAILED",
            )
        return dict(
            file=dest.name, bytes=dest.stat().st_size, created_at=now(), schema=4
        )
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
