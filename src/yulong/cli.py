import argparse
import sys
import os
import sqlite3
import shutil
import platform
from contextlib import closing
from yulong.core import Error, dump, state_dir
from yulong.db import DB
from yulong import resources
from yulong import artifacts
from yulong import transfers
from yulong import workspace, reporting
from yulong import experiments
from yulong import recovery, orchestration
from yulong.artifacts import checkpoints
from yulong.workspace import bindings


class Parser(argparse.ArgumentParser):
    def error(self, message):
        if "--json" in sys.argv[1:]:
            self.exit(
                2,
                dump({"error": "INVALID_ARGUMENTS", "help": self.prog + " --help"})
                + "\n",
            )
        super().error(message)


HINTS = {
    "AUTH_REQUIRED": "Authenticate in a trusted terminal, then retry resource inspect.",
    "HOST_KEY_UNKNOWN": "Verify the server fingerprint with its owner before trusting it.",
    "HOST_IDENTITY_MISMATCH": "Stop. Recheck host identity and preserve the original resource history.",
    "NO_DIRECT_ROUTE": "Check peer SSH trust or explicitly select --mode relay.",
    "SOURCE_CHANGED": "Verify a stable snapshot and register a new version if needed.",
    "REMOTE_BUSY": "Wait for the remote writer, then reconcile.",
    "PRIVATE_DIRECTORY_REQUIRED": "Use a dedicated state directory owned by you with mode 0700.",
    "TARGET_CONFLICT": "Select another target. Existing data was not overwritten.",
    "INSPECT_REQUIRED": "Run resource inspect for the resource first.",
    "RESOURCE_CAPACITY": "Declared slot budget is full; wait for active runs or adjust with 'yulong resource capacity'.",
}


def commands(parser, names):
    sub = parser.add_subparsers(required=True, dest="action")
    return {name: sub.add_parser(name) for name in names.split()}


def parser():
    p = Parser(prog="yulong", description="YuLong · Personal AI Infrastructure")
    p.add_argument("--version", action="version", version="0.0.4")
    p.add_argument("--state-dir", default=state_dir())
    p.add_argument(
        "--json",
        action="store_true",
        help="machine output (also accepted after subcommand)",
    )
    groups = p.add_subparsers(dest="group", required=True)
    groups.add_parser("gui", help="Open the optional local desktop console")
    groups.add_parser("desk", help="Structured desktop request via JSON stdin")
    for name in ("init", "doctor"):
        groups.add_parser(name)
    add = commands(groups.add_parser("project"), "add list")["add"]
    add.add_argument("--name", required=True)
    add.add_argument("--description", default="")
    resources.configure(groups, commands)
    artifacts.configure(groups, commands)
    transfers.configure(groups, commands)
    workspace.configure(groups, commands)
    bindings.configure(groups, commands)
    experiments.configure(groups, commands)
    recovery.configure(groups, commands)
    checkpoints.configure(groups, commands)
    orchestration.configure(groups, commands)
    reporting.configure(groups, commands)
    return p


def execute(db, a):
    if a.group == "desk":
        from yulong.product import execute_request
        import json

        raw = sys.stdin.buffer.read(262145)
        if len(raw) > 262144:
            raise Error("INPUT_TOO_LARGE")
        return execute_request(db, json.loads(raw))
    if a.group in ("workflow", "controller", "view"):
        return orchestration.execute(db, a)
    if a.group == "migration":
        return recovery.execute(db, a)
    if a.group == "checkpoint":
        return checkpoints.execute(db, a)
    if a.group == "experiment":
        return experiments.execute(db, a)
    if a.group == "workspace":
        return bindings.execute(db, a)
    if a.group in ("task", "run"):
        return workspace.execute(db, a)
    if a.group in ("status", "report", "handoff"):
        return reporting.execute(db, a)
    if a.group == "transfer":
        return transfers.execute(db, a)
    if a.group == "artifact":
        return artifacts.execute(db, a)
    if a.group == "resource":
        return resources.execute(db, a)
    if a.group == "init":
        return {"schema": 1, "database_version": 4, "version": "0.0.4"}
    if a.group == "doctor":
        return {
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            **{k: bool(shutil.which(k)) for k in ("ssh", "ssh-keygen", "rsync", "git")},
        }
    if a.group == "project":
        if a.action == "list":
            return db.rows("SELECT * FROM project")
        return db.project(a.name, a.description)


def main():
    os.umask(0o077)
    argv = sys.argv[1:]
    if "--json" in argv:
        argv.remove("--json")
        argv.insert(0, "--json")
    a = parser().parse_args(argv)
    try:
        if a.group == "gui":
            from yulong.gui import launch

            return launch(a.state_dir)
        db = DB(a.state_dir)
        with closing(db.conn):
            result = execute(db, a)
        print(result if isinstance(result, str) else dump(result))
    except (
        Error,
        sqlite3.Error,
        OSError,
        ValueError,
        RecursionError,
        KeyboardInterrupt,
    ) as e:
        error = (
            e
            if isinstance(e, Error)
            else Error(
                "INTERRUPTED"
                if isinstance(e, KeyboardInterrupt)
                else "CONSTRAINT"
                if isinstance(e, sqlite3.IntegrityError)
                else "LOCAL_ERROR"
            )
        )
        if error.code in HINTS:
            error.info.setdefault("hint", HINTS[error.code])
        print(dump({"error": error.code, **error.info}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
