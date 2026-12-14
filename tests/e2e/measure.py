"""Shared measurement boundaries. Only aggregate these private records after review."""

import os
import time
from pathlib import Path


def sample(db):
    path = db.root / "yulong.sqlite3"
    wal = path.with_name(path.name + "-wal")
    return dict(
        ssh=Path(os.environ["YL_CALLS"]).stat().st_size,
        db_bytes=path.stat().st_size,
        wal_bytes=wal.stat().st_size if wal.exists() else 0,
        logical_bytes=db.one("PRAGMA page_count")["page_count"]
        * db.one("PRAGMA page_size")["page_size"],
    )


class Measure:
    def __init__(self, db):
        self.db = db
        self.before = sample(db)
        self.start = time.monotonic()

    def finish(self):
        end = time.monotonic()
        return dict(
            start=self.start,
            stop=end,
            wall_s=round(end - self.start, 4),
            before=self.before,
            after=sample(self.db),
        )
