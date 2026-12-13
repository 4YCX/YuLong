import json
import os
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from uuid import uuid4


class Error(Exception):
    def __init__(self, code, **info):
        self.code = code
        self.info = info
        super().__init__(code)


def uid():
    return str(uuid4())


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def check(ok, code="INVALID_INPUT", **info):
    if not ok:
        raise Error(code, **info)


def label(s):
    check(isinstance(s, str) and 0 < len(s.strip()) <= 512 and s.isprintable())
    return s


def remote_path(s):
    check(
        isinstance(s, str)
        and s.startswith("/")
        and not s.startswith("//")
        and s != "/"
        and s.isprintable()
        and ".." not in PurePosixPath(s).parts
        and str(PurePosixPath(s)) == s,
        "INVALID_PATH",
    )
    return s


def settings():
    return Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "yulong"


def state_dir():
    return (
        os.getenv("YULONG_STATE_DIR")
        or Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "yulong"
    )
