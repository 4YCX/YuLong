from yulong import transport
from yulong.core import now, check, label, dump, Error
import json
import os
from pathlib import Path


def endpoint(db, rid):
    return db.one("SELECT * FROM endpoint WHERE resource_id=? AND active=1", rid)


def register(
    db,
    alias,
    ssh_alias=None,
    host=None,
    port=None,
    user=None,
    provider="unknown",
    instance=None,
    identity_file=None,
):
    transport.valid(alias)
    ep = transport.resolve(ssh_alias, host, port, user)
    if identity_file:
        key = Path(identity_file).expanduser()
        check(
            key.is_file()
            and not key.is_symlink()
            and key.stat().st_uid == os.getuid()
            and key.stat().st_mode & 0o077 == 0,
            "UNSAFE_IDENTITY_FILE",
        )
        ep["credential_ref"] = str(key.resolve())
    with db.tx():
        rows = db.rows("SELECT * FROM resource WHERE alias=?", alias)
        if rows:
            r = rows[0]
            old = endpoint(db, r["id"])
            check(
                all(old[k] == v for k, v in ep.items())
                and (not instance or r["provider_instance_id"] == instance),
                "ENDPOINT_CONFLICT",
            )
            return r
        r = db.add(
            "resource",
            alias=alias,
            provider=label(provider),
            provider_instance_id=instance,
            lifecycle="registered",
            connectivity="unknown",
        )
        db.add("endpoint", resource_id=r["id"], **ep, active=1)
        return r


def active(db, ref, verified=True):
    r = db.get("resource", ref)
    allowed = os.getenv("YULONG_ALLOWED_RESOURCES")
    check(allowed is None or r["alias"] in allowed.split(","), "RESOURCE_DENIED")
    check(r["lifecycle"] == "registered", "RESOURCE_INACTIVE")
    check(r["connectivity"] != "identity_mismatch", "HOST_IDENTITY_MISMATCH")
    if verified:
        check(r["identity_evidence"], "INSPECT_REQUIRED")
    return r, endpoint(db, r["id"])


def failure(db, rid, code):
    state = {
        "HOST_IDENTITY_MISMATCH": "identity_mismatch",
        "AUTH_REQUIRED": "auth_required",
        "HOST_KEY_UNKNOWN": "auth_required",
    }.get(code, "offline" if code.startswith(("SSH_", "DNS_")) else "unknown")
    with db.tx():
        if db.get("resource", rid)["connectivity"] != "identity_mismatch":
            db.change("resource", rid, connectivity=state, last_probe_at=now())
        db.event("resource", rid, "probe_error", "error", code=code)
        if state != "unknown":
            invalidate(db, rid)


def invalidate(db, rid):
    for row in db.rows(
        "SELECT id FROM location WHERE resource_id=? AND status='available'", rid
    ):
        db.change("location", row["id"], status="offline")


def call(db, ref, op, extra="", timeout=25, **params):
    r, ep = active(db, ref, op != "profile")
    try:
        return transport.request(
            ep, dict(op=op, expected=r["identity_evidence"], **params), extra, timeout
        )
    except Error as e:
        if e.code.startswith(("SSH_", "DNS_", "AUTH_", "HOST_")) or op == "profile":
            failure(db, r["id"], e.code)
        raise


def inspect_resource(db, ref):
    r, _ = active(db, ref, False)
    t = now()
    profile = call(db, ref, "profile")
    with db.tx():
        latest = db.get("resource", r["id"])
        check(latest["lifecycle"] == "registered", "RESOURCE_INACTIVE")
        check(
            latest["identity_evidence"] in (None, profile["identity"])
            and latest["connectivity"] != "identity_mismatch",
            "HOST_IDENTITY_MISMATCH",
        )
        return db.change(
            "resource",
            r["id"],
            connectivity="online",
            last_probe_at=t,
            first_seen_at=r["first_seen_at"] or t,
            last_seen_at=t,
            identity_evidence=profile["identity"],
            profile_summary=dump(profile),
        )


def mark(db, ref, state):
    with db.tx():
        r = db.get("resource", ref)
        invalidate(db, r["id"])
        return db.change("resource", r["id"], lifecycle=state)


def configure(groups, commands):
    c = commands(
        groups.add_parser("resource"),
        "add list show inspect refresh history mark-released retire capacity",
    )
    c["capacity"].add_argument("--slots", type=int, required=True)
    p = c["add"]
    p.add_argument("--alias", required=True)
    for k in ("ssh-alias", "host", "user", "instance", "identity-file"):
        p.add_argument("--" + k)
    p.add_argument("--provider", default="unknown")
    p.add_argument("--port", type=int)
    for name, p in c.items():
        if name not in ("add", "list"):
            p.add_argument("ref")
        if name in ("mark-released", "retire"):
            p.add_argument("--reason", required=True)


def execute(db, a):
    if a.action == "add":
        return register(
            db,
            a.alias,
            a.ssh_alias,
            a.host,
            a.port,
            a.user,
            a.provider,
            a.instance,
            a.identity_file,
        )
    if a.action == "list":
        return db.rows(
            "SELECT id,alias,provider,lifecycle,connectivity,last_probe_at FROM resource"
        )
    r = db.get("resource", a.ref)
    if a.action == "capacity":
        from yulong.orchestration.queue import capacity

        return capacity(db, r["id"], a.slots)
    if a.action == "history":
        return db.rows("SELECT * FROM event WHERE entity_id=? ORDER BY rowid", r["id"])
    if a.action in ("mark-released", "retire"):
        label(a.reason)
        return mark(db, a.ref, "released" if a.action == "mark-released" else "retired")
    if a.action in ("inspect", "refresh"):
        r = inspect_resource(db, a.ref)
    if r["profile_summary"]:
        r["profile_summary"] = json.loads(r["profile_summary"])
    return r
