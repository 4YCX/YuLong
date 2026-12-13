from yulong.core import Error
from . import engine


def configure(groups, commands):
    c = commands(
        groups.add_parser("transfer"),
        "plan start status retry resume reconcile cancel probe",
    )
    for name, p in c.items():
        if name != "probe":
            p.add_argument("id")
        if name in ("plan", "probe"):
            p.add_argument("--from", dest="source", required=True)
            p.add_argument("--to", required=True)
            p.add_argument("--peer-config", help="trusted SSH config on source host")
        if name in ("start", "retry", "resume"):
            p.add_argument("--limit-kib", type=int)
    p = c["plan"]
    p.add_argument("--target", required=True)
    p.add_argument("--source-path")
    p.add_argument("--mode", choices=("auto", "direct", "relay"), default="auto")
    p.add_argument("--allow-relay", action="store_true")
    c["status"].add_argument("--refresh", action="store_true")


def execute(db, a):
    if a.action == "probe":
        result = engine.probe(db, a.source, a.to, a.peer_config)
        if not result["ok"]:
            raise Error("NO_DIRECT_ROUTE", reason=result["reason"])
        return result
    if a.action == "plan":
        return engine.plan(
            db,
            a.id,
            a.source,
            a.to,
            a.target,
            a.mode,
            a.allow_relay,
            a.peer_config,
            a.source_path,
        )
    if a.action == "status":
        row = db.get("transfer", a.id)
        if a.refresh and row["status"] != "completed":
            info = engine.target(db, row)
            row["observed_bytes"] = info["partial"]
            row["observed_partial_bytes"] = info["partial"]
            row["remote_busy"] = info.get("busy", False)
            with db.tx():
                db.event(
                    "transfer", row["id"], "progress", bytes_observed=info["partial"]
                )
        return dict(**row, resumable=row["mode"] == "direct")
    return engine.run(db, a.id, a.action, getattr(a, "limit_kib", None))
