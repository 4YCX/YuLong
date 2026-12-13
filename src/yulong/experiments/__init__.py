"""Versioned declarative execution contract. No implicit resume or shell."""

import json
import re
from pathlib import Path
from yulong.core import check, label, dump, now
from yulong.workspace.bindings import digest


def identifier(s):
    check(
        isinstance(s, str)
        and re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", s)
        and s not in (".", ".."),
        "INVALID_SPEC",
    )
    return s


def args(v, resume=False):
    check(
        isinstance(v, list) and 2 <= len(v) <= 64 and v[0] == "python", "INVALID_ARGV"
    )
    check(identifier(v[1]).endswith(".py") and not v[1].startswith("-"), "INVALID_ARGV")
    for a in v:
        check(
            isinstance(a, str) and 0 < len(a) <= 256 and a.isprintable(), "INVALID_ARGV"
        )
        check(
            not re.search(
                r"password|passwd|token|secret|api[_-]?key|credential|gh[pousr]_|bearer|://|[/\\]|^sk-",
                a,
                re.I,
            ),
            "UNSAFE_ARGUMENT",
        )
        check(not ("{" in a or "}" in a) or a == "{checkpoint_path}", "UNSAFE_TEMPLATE")
    check(v.count("{checkpoint_path}") == int(resume), "UNSAFE_TEMPLATE")


def add(db, task, spec):
    check(isinstance(spec, dict) and len(dump(spec).encode()) <= 16384, "INVALID_SPEC")
    check(
        spec.get("schema_version") == 1
        and not set(spec)
        - {
            "schema_version",
            "name",
            "objective",
            "snapshot",
            "argv",
            "target_steps",
            "segment_steps",
            "progress",
            "checkpoint",
            "required_inputs",
            "threads",
        },
        "INVALID_SPEC",
    )
    args(spec.get("argv"))
    name = label(spec.get("name"))
    objective = label(spec.get("objective", name))
    check(
        not re.search(
            r"password|secret|token|credential|gh[pousr]_", objective + name, re.I
        ),
        "UNSAFE_ARGUMENT",
    )
    target = spec.get("target_steps")
    segment = spec.get("segment_steps", target)
    check(
        type(target) is int
        and type(segment) is int
        and 0 < segment <= target <= 10**12,
        "INVALID_STEPS",
    )
    check(
        spec.get("threads", 1) == 1 and spec.get("progress") in (None, "jsonl"),
        "INVALID_SPEC",
    )
    contract = spec.get("checkpoint")
    if contract is not None:
        check(
            isinstance(contract, dict)
            and set(contract) <= {"format", "roles", "resume_argv", "validation"},
            "INVALID_SPEC",
        )
        check(
            contract.get("validation") in (None, "state-hashes-v1")
            and spec.get("progress") == "jsonl",
            "INVALID_SPEC",
        )
        identifier(contract.get("format"))
        roles = contract.get("roles")
        check(
            isinstance(roles, list)
            and 0 < len(roles) <= 32
            and len({identifier(x) for x in roles}) == len(roles),
            "INVALID_SPEC",
        )
        if "resume_argv" in contract:
            args(contract["resume_argv"], True)
            check(contract["resume_argv"][1] == spec["argv"][1], "INVALID_ARGV")
    t = db.get("task", task)
    check(isinstance(spec.get("snapshot"), str), "INVALID_SPEC")
    s = db.get("snapshot", spec["snapshot"])
    b = db.get("binding", s["binding_id"])
    check(t["project_id"] == b["project_id"], "PROJECT_MISMATCH")
    check(s["reproducible"], "CODE_NOT_REPRODUCIBLE")
    inputs = spec.get("required_inputs", [])
    check(
        isinstance(inputs, list)
        and len(inputs) <= 32
        and all(isinstance(i, str) for i in inputs)
        and len(set(inputs)) == len(inputs),
        "INVALID_SPEC",
    )
    for i in inputs:
        check(
            db.get("artifact", i)["project_id"] == t["project_id"], "PROJECT_MISMATCH"
        )
    sha = digest(spec)
    with db.tx():
        existing = db.rows(
            "SELECT * FROM experiment WHERE task_id=? AND spec_digest=?", task, sha
        )
        if existing:
            return existing[0]
        rev = db.one(
            "SELECT count(*)+1 n FROM experiment WHERE task_id=? AND name=?", task, name
        )["n"]
        e = db.add(
            "experiment",
            task_id=task,
            snapshot_id=s["id"],
            name=name,
            revision=rev,
            objective=objective,
            target_steps=target,
            spec=dump(spec),
            spec_digest=sha,
            created_at=now(),
        )
        for i in inputs:
            db.add("dependency", experiment_id=e["id"], artifact_id=i)
        return e


def configure(groups, commands):
    c = commands(groups.add_parser("experiment"), "add list show")
    for k in ("add", "list"):
        c[k].add_argument("--task", required=True)
    c["add"].add_argument("--spec", type=Path, required=True)
    c["show"].add_argument("id")


def execute(db, a):
    if a.action == "show":
        return db.get("experiment", a.id)
    if a.action == "list":
        return db.rows("SELECT * FROM experiment WHERE task_id=?", a.task)
    check(
        a.spec.is_file() and not a.spec.is_symlink() and a.spec.stat().st_size <= 16384,
        "INVALID_SPEC",
    )
    return add(db, a.task, json.loads(a.spec.read_bytes()))
