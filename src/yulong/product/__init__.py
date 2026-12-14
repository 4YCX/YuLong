"""Versioned, headless Desktop API. One JSON request on stdin."""

import json
from yulong.core import Error, check, dump, now, uid
from yulong.reporting.projection import read
from .store import required, clean, digest, get, exact
from . import projects, memory, view, infra, services, assets, maintenance

READ_OPS = {
    "view",
    "search",
    "compile",
    "history",
    "browse",
    "preview_file",
    "git_diff",
    "run_logs",
    "run_metrics",
    "ssh_profiles",
    "terminal_target",
    "adapters",
    "preview_handoff",
    "diagnostics",
    "compare_note",
    "compare_metrics",
    "preview_asset",
    "review_transfer",
}


def query(db, q):
    op = q["op"]
    if op == "diagnostics":
        return maintenance.diagnostics(db)
    if op == "view":
        return view.view(db, q)
    if op == "ssh_profiles":
        return infra.ssh_profiles()
    if op == "adapters":
        return services.available_adapters()
    if op == "run_logs":
        return infra.execution_logs(db, q)
    if op == "terminal_target":
        return infra.terminal_target(db, q.get("project_id"), q)
    pid = q["project_id"]
    exact(db, pid)
    if op == "compare_note":
        return memory.compare_note(db, pid, q)
    if op == "compare_metrics":
        return infra.compare_metrics(db, pid)
    if op == "preview_asset":
        return assets.preview(db, pid, q)
    if op == "review_transfer":
        return assets.review(db, pid, q["id"])
    if op == "search":
        return memory.search(db, pid, q)
    if op == "compile":
        return memory.compile_context(db, pid, q)
    if op == "preview_handoff":
        return services.preview_handoff(db, pid, q)
    if op in ("browse", "preview_file"):
        return infra.browse_files(db, pid, q)
    if op == "git_diff":
        return infra.git_diff(db, pid, q)
    if op == "run_metrics":
        return infra.run_metrics(db, pid, q)
    if op == "history":
        r = get(db, q["kind"], q["id"], pid)
        return [
            dict(
                **{k: v for k, v in row.items() if k != "snapshot"},
                snapshot=json.loads(row["snapshot"]),
            )
            for row in db.rows(
                "SELECT * FROM record_revision WHERE record_id=? ORDER BY number DESC LIMIT 50",
                r["id"],
            )
        ]
    check(False, "UNKNOWN_QUERY")


def mutate(db, q):
    op = q["op"]
    pid = q.get("project_id")
    if op == "backup":
        return maintenance.backup(db, q)
    if op in ("connect_server", "probe_resource"):
        return (
            infra.connect_server(db, q)
            if op == "connect_server"
            else infra.probe_resource(db, q)
        )
    if op == "resource_slots":
        return infra.resource_slots(db, q)
    if op == "release_resource":
        return infra.release_resource(db, q)
    if op == "storage":
        return infra.storage(db, q)
    if op == "test_storage":
        return infra.test_storage(db, q)
    if op == "unregister_storage":
        return infra.unregister_storage(db, q)
    if op == "tunnel":
        return infra.tunnel(db, q)
    if op == "cancel_execution":
        return infra.cancel_execution(db, q)
    if op == "register_service":
        return services.register_service(db, q)
    if op == "probe_service":
        return services.probe_service(db, q)
    if op == "record_usage":
        return services.record_usage(db, q)
    if op == "unregister_service":
        return services.unregister_service(db, q)
    if pid or op not in ("project", "attention", "execution"):
        exact(db, pid)
    if op == "index_asset":
        return assets.index(db, pid, q)
    if op == "verify_asset":
        return assets.verify(db, pid, q)
    if op == "plan_transfer":
        return assets.plan(db, pid, q)
    if op == "run_transfer":
        return assets.transfer(db, pid, q)
    if op == "bind_ai":
        return services.bind_ai(db, pid, q)
    if op == "confirm_delivery":
        return services.confirm_delivery(db, pid, q)
    if op == "deliver_handoff":
        return services.deliver_handoff(db, pid, q)
    if op == "launch_session":
        return services.launch_session(db, pid, q)
    if op == "note":
        return memory.note(db, pid, q)
    if op == "review":
        return memory.review(db, pid, q)
    if op == "environment":
        return infra.environment(db, pid, q)
    if op == "default_env":
        return infra.default_env(db, pid, q)
    if op == "readiness":
        return infra.readiness(db, pid, q)
    if op == "detach_env":
        return infra.detach_env(db, pid, q)
    if op == "execution":
        return infra.execution_record(db, pid, q)
    if op == "bind_execution":
        return infra.bind_execution(db, pid, q)
    if op == "experiment":
        return infra.experiment(db, pid, q)
    if op == "register_run":
        return infra.register_run(db, pid, q)
    if op == "ingest_metrics":
        return infra.ingest_metrics(db, pid, q)
    return projects.edit(db, op, pid, q)


def execute_request(db, q):
    try:
        check(isinstance(q, dict))
        op = required(q, "op")
        clean(dump(q), 262144)
        if op in READ_OPS:
            if op in (
                "browse",
                "preview_file",
                "git_diff",
                "run_logs",
                "terminal_target",
            ):
                return query(db, q)
            return read(db, query, q)
        key = required(q, "request_id")
        check(not key.startswith("intent-"), "INVALID_REQUEST_ID")
        sha = digest(q)
        external = (op == "launch_session" and q.get("launch")) or (
            op == "deliver_handoff" and q.get("delivery_mode") == "launch"
        )
        if op in (
            "connect_server",
            "probe_resource",
            "resource_slots",
            "release_resource",
            "test_storage",
            "tunnel",
            "environment",
            "readiness",
            "cancel_execution",
            "backup",
            "index_asset",
            "verify_asset",
            "plan_transfer",
            "run_transfer",
        ):
            external = True
        if external:
            # Durable intent before any process or remote side effect. Interrupted calls
            # must be reconciled explicitly, never silently repeated by the client.
            with db.tx():
                rows = db.rows("SELECT * FROM receipt WHERE request_id=?", key)
                if rows:
                    check(sha == rows[0]["digest"], "REQUEST_CONFLICT")
                    return json.loads(rows[0]["result"])
                intent = "intent-" + digest(key)
                check(
                    not db.rows("SELECT 1 FROM receipt WHERE request_id=?", intent),
                    "RECONCILE_REQUIRED",
                )
                db.conn.execute(
                    "INSERT INTO receipt VALUES(?,?,?,?)",
                    (intent, sha, dump({"op": op}), now()),
                )
            if op in ("launch_session", "deliver_handoff"):
                with db.tx():
                    r = mutate(db, q)
                    db.conn.execute(
                        "INSERT INTO receipt VALUES(?,?,?,?)",
                        (key, sha, dump(r), now()),
                    )
                return r
            r = mutate(db, q)
            with db.tx():
                db.conn.execute(
                    "INSERT INTO receipt VALUES(?,?,?,?)", (key, sha, dump(r), now())
                )
            return r
        with db.tx():
            old = db.rows("SELECT * FROM receipt WHERE request_id=?", key)
            if old:
                check(sha == old[0]["digest"], "REQUEST_CONFLICT")
                return json.loads(old[0]["result"])
            r = mutate(db, q)
            db.conn.execute(
                "INSERT INTO receipt VALUES(?,?,?,?)", (key, sha, dump(r), now())
            )
            return r
    except OSError as exc:
        raise Error("IO_UNAVAILABLE") from exc
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
        raise Error("INVALID_INPUT") from exc


def command(db, op, **kw):
    return execute_request(db, dict(op=op, request_id=uid(), **kw))
