"""Local-only graph and frozen execution plans. All target checks at dispatch are additional."""

import sys
import json
import re
from yulong.core import check, label, now, uid, dump, Error
from yulong.workspace.bindings import digest

GATE = "manual_gate"
JOB = "managed_experiment"
MAX_BYTES = 131072


def read_spec(path):
    def unique(pairs):
        check(len(dict(pairs)) == len(pairs), "DUPLICATE_KEY")
        return dict(pairs)

    if str(path) == "-":
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    else:
        check(not path.is_symlink() and path.is_file(), "INVALID_SPEC")
        with path.open("rb") as f:
            raw = f.read(MAX_BYTES + 1)
    check(len(raw) <= MAX_BYTES, "SPEC_TOO_LARGE")
    try:
        return json.loads(raw, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise Error("INVALID_SPEC") from None


def bounded(n, low, high):
    check(type(n) is int and low <= n <= high, "INVALID_SPEC")
    return n


def topology(nodes, edges):
    order = {n["key"]: (-n.get("priority", 0), i) for i, n in enumerate(nodes)}
    check(len(order) == len(nodes), "DUPLICATE_NODE")
    parents = {key: set() for key in order}
    for pair in edges:
        check(
            isinstance(pair, list)
            and len(pair) == 2
            and all(isinstance(k, str) and k in order for k in pair),
            "INVALID_EDGE",
        )
        a, b = pair
        check(a != b, "WORKFLOW_CYCLE", nodes=pair)
        check(a not in parents[b], "DUPLICATE_EDGE", nodes=pair)
        parents[b].add(a)
    result = []
    while parents:
        ready = [k for k, v in parents.items() if not v]
        if not ready:
            cycle = []
            k = next(iter(parents))
            while k not in cycle:
                cycle.append(k)
                k = min(parents[k])
            raise Error(
                "WORKFLOW_CYCLE", nodes=list(reversed(cycle[cycle.index(k) :] + [k]))
            )
        key = min(ready, key=order.get)
        result.append(key)
        del parents[key]
        for v in parents.values():
            v.discard(key)
    return result


def validate(db, pid, spec, draft=False):
    check(
        isinstance(spec, dict)
        and set(spec) == {"name", "schema_version", "max_parallel", "nodes", "edges"}
        and type(spec["schema_version"]) is int
        and spec["schema_version"] == 1,
        "INVALID_SPEC",
    )
    bounded(spec["max_parallel"], 1, 64)
    nodes, edges = spec["nodes"], spec["edges"]
    check(
        isinstance(nodes, list)
        and len(nodes) <= 200
        and isinstance(edges, list)
        and len(edges) <= 1000,
        "INVALID_SPEC",
    )
    check(
        len(label(spec["name"])) <= 96 and len(dump(spec).encode()) <= MAX_BYTES,
        "SPEC_TOO_LARGE",
    )
    check(draft or nodes, "EMPTY_WORKFLOW")
    assignments = {}
    for n in nodes:
        fields = {"key", "task_id", "kind", "completion", "priority"}
        check(
            isinstance(n, dict)
            and isinstance(n.get("key"), str)
            and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,47}", n["key"]),
            "INVALID_NODE",
        )
        k = n["key"]
        bounded(n.get("priority", 0), -1000, 1000)
        check(isinstance(n.get("task_id"), str) and n["task_id"], "INVALID_NODE")
        task = db.get("task", n["task_id"])
        check(task["project_id"] == pid, "CROSS_PROJECT_REFERENCE", node=k)
        if n.get("kind") == GATE:
            check(
                set(n) <= fields and n.get("completion") == {"type": "manual_approval"},
                "INVALID_GATE",
                node=k,
            )
            continue
        check(
            n.get("kind") == JOB
            and n.get("completion") == {"type": "experiment_target"}
            and set(n)
            <= fields | {"experiment_id", "binding_id", "snapshot_id", "slots"},
            "INVALID_NODE",
            node=k,
        )
        bounded(n.get("slots", 1), 1, 64)
        check(isinstance(n.get("experiment_id"), str), "INVALID_NODE")
        e = db.get("experiment", n["experiment_id"])
        check(e["task_id"] == task["id"], "EXPERIMENT_MISMATCH", node=k)
        if not ({"binding_id", "snapshot_id"} & set(n)):
            check(draft, "WAITING_ASSIGNMENT", node=k)
            continue
        check(
            all(
                isinstance(n.get(field), str) for field in ("binding_id", "snapshot_id")
            ),
            "INVALID_NODE",
        )
        b = db.get("binding", n["binding_id"])
        s = db.get("snapshot", n["snapshot_id"])
        check(b["project_id"] == pid, "CROSS_PROJECT_REFERENCE", node=k)
        check(
            b["id"] == s["binding_id"] and b["resource_id"],
            "WORKSPACE_CONFLICT",
            node=k,
        )
        src = db.get("snapshot", e["snapshot_id"])
        check(
            s["reproducible"]
            and all(
                src[f] == s[f] for f in ("git_commit", "config_hash", "config_path")
            ),
            "CODE_NOT_REPRODUCIBLE",
            node=k,
        )
        env = db.get("environment", s["environment_id"])
        check(
            env["digest"] == db.get("environment", src["environment_id"])["digest"],
            "ENV_INCOMPATIBLE",
            node=k,
        )
        r = db.get("resource", b["resource_id"])
        contract = json.loads(e["spec"])
        check(e["spec_digest"] == digest(contract), "PLAN_STALE", node=k)
        inputs = contract.get("required_inputs", [])
        if not draft:
            for aid in inputs:
                check(
                    db.rows(
                        "SELECT 1 FROM location WHERE artifact_id=? AND resource_id=? AND status='available' AND verification_level='hash'",
                        aid,
                        r["id"],
                    ),
                    "INPUT_UNAVAILABLE",
                    node=k,
                )
            check(r["lifecycle"] == "registered", "RESOURCE_INACTIVE", node=k)
            check(
                r["identity_evidence"] and r["connectivity"] != "identity_mismatch",
                "HOST_IDENTITY_MISMATCH",
                node=k,
            )
            check(
                n.get("slots", 1) <= r["max_managed_slots"], "RESOURCE_CAPACITY", node=k
            )
        assignments[k] = dict(
            resource_id=r["id"],
            identity=r["identity_evidence"],
            alias=r["alias"],
            capacity=r["max_managed_slots"],
            path=b["path"],
            commit=s["git_commit"],
            config_hash=s["config_hash"],
            environment=env["digest"],
            spec_digest=e["spec_digest"],
            argv=contract["argv"],
            inputs=inputs,
            target=e["target_steps"],
        )
    return dict(order=topology(nodes, edges), assignments=assignments)


def save(db, project, spec):
    with db.tx():
        pid = db.get("project", project)["id"]
        meta = validate(db, pid, spec, True)
        ids = db.rows(
            "SELECT id FROM workflow WHERE project_id=? AND name=?", pid, spec["name"]
        )
        wid = (
            ids[0]["id"]
            if ids
            else db.add(
                "workflow", project_id=pid, name=spec["name"], created_at=now()
            )["id"]
        )
        num = db.one("SELECT count(*)+1 n FROM revision WHERE workflow_id=?", wid)["n"]
        rev = db.add(
            "revision",
            workflow_id=wid,
            number=num,
            spec=dump(spec),
            digest=digest(spec),
            created_at=now(),
        )
        for n in spec["nodes"]:
            db.add(
                "node",
                revision_id=rev["id"],
                kind=n["kind"],
                key=n["key"],
                task_id=n["task_id"],
                experiment_id=n.get("experiment_id"),
                resource_id=meta["assignments"].get(n["key"], {}).get("resource_id"),
                binding_id=n.get("binding_id"),
                snapshot_id=n.get("snapshot_id"),
                completion=n["completion"]["type"],
                priority=n.get("priority", 0),
                slots=n.get("slots", 0 if n["kind"] == GATE else 1),
            )
        for a, b in spec["edges"]:
            db.add("edge", revision_id=rev["id"], source=a, target=b)
        return {**rev, "order": meta["order"]}


def preview(db, rid):
    rev = db.get("revision", rid)
    w = db.get("workflow", rev["workflow_id"])
    spec = json.loads(rev["spec"])
    check(digest(spec) == rev["digest"], "PLAN_STALE")
    return dict(
        revision_id=rid,
        revision=rev["number"],
        project_id=w["project_id"],
        spec=spec,
        **validate(db, w["project_id"], spec),
    )


def plan(db, rid, request=None):
    with db.tx():
        key = label(request) if request else uid()
        old = db.rows("SELECT * FROM flow WHERE request_id=?", key)
        if old:
            check(old[0]["revision_id"] == rid, "REQUEST_CONFLICT")
            return old[0]
        doc = preview(db, rid)
        flow = db.add(
            "flow",
            revision_id=rid,
            request_id=key,
            plan=dump(doc),
            digest=digest(doc),
            state="planned",
            created_at=now(),
        )
        for n in db.rows("SELECT * FROM node WHERE revision_id=?", rid):
            db.add(
                "item",
                revision_id=rid,
                flow_id=flow["id"],
                node_id=n["id"],
                state="waiting_approval",
                updated_at=now(),
                observation="pending",
                blocker="APPROVAL_REQUIRED",
            )
        return flow


def approve(db, fid, sha):
    with db.tx():
        f = db.get("flow", fid)
        check(sha == f["digest"] == digest(preview(db, f["revision_id"])), "PLAN_STALE")
        if f["approved_at"]:
            return f
        check(f["state"] == "planned", "INVALID_STATE")
        db.add(
            "approval",
            flow_id=fid,
            action="plan",
            digest=sha,
            source="user",
            created_at=now(),
        )
        return db.change("flow", fid, state="approved", approved_at=now())


def show(db, wid):
    return dict(
        **db.get("workflow", wid),
        revisions=db.rows(
            "SELECT * FROM revision WHERE workflow_id=? ORDER BY number DESC", wid
        ),
        executions=db.rows(
            "SELECT f.* FROM flow f JOIN revision r ON f.revision_id=r.id WHERE r.workflow_id=? ORDER BY f.rowid DESC",
            wid,
        ),
    )
