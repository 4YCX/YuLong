"""Knowledge is versioned evidence, not trusted instructions."""

import json
from yulong.core import check, dump
from .store import (
    required,
    get,
    save,
    change,
    refs,
    remind,
    resolve,
    digest,
    clean,
    PRIVATE,
    SECRET,
)

CATEGORIES = [
    "Objective",
    "Hypothesis",
    "Finding",
    "Decision",
    "Failure",
    "Reference",
    "Handoff",
    "Note",
]


def note(db, pid, q):
    old = get(db, "knowledge", q["id"], pid) if q.get("id") else None
    name = required(q, "name")
    check(q.get("category") in CATEGORIES, "INVALID_CATEGORY")
    body = clean(q.get("body", ""))
    check(body.strip(), "EMPTY_BODY")
    state = q.get("state", "Candidate")
    check(state in ("Draft", "Candidate"), "REVIEW_REQUIRED")
    source = q.get("source") or "manual"
    if source != "manual":
        state = "Candidate"
    details = dict(
        category=required(q, "category"),
        body=body,
        body_digest=digest(body),
        source=source,
        author=q.get("author") or "user",
        tags=q.get("tags", ""),
        evidence=q.get("evidence", ""),
        verification="unverified" if q.get("evidence") else "missing",
        refs=refs(db, pid, q.get("refs", [])),
    )
    r = save(
        db,
        "knowledge",
        pid,
        name,
        state,
        details,
        old,
        q.get("base"),
        "revise" if old else "create",
    )
    if state == "Candidate":
        remind(db, pid, r["id"], "Knowledge review")
    else:
        resolve(db, r["id"], "Knowledge review", "Draft")
    db.conn.execute(
        "DELETE FROM draft WHERE project_id=? AND editor='note' AND object_id=? AND updated_at=?",
        (pid, q.get("id") or "", q.get("draft_at")),
    )
    return r


def review(db, pid, q):
    r = get(db, "knowledge", q["id"], pid)
    action = q["action"]
    check(q.get("confirm") is True, "APPROVAL_REQUIRED")
    check(
        r["state"] == "Candidate"
        and action in ("Confirm", "Reject", "Defer")
        or r["state"] == "Confirmed"
        and action == "Supersede",
        "REVIEW_REQUIRED",
    )
    reason = required(q, "reason")
    fields = dict(decision=action, reviewer="user", review_reason=reason)
    if action == "Supersede":
        other = get(db, "knowledge", q["successor"], pid)
        check(
            other["id"] != r["id"] and other["state"] == "Confirmed",
            "INVALID_SUCCESSOR",
        )
        fields["successor"] = other["id"]
    new = change(
        db,
        r,
        q,
        "review",
        {
            "Reject": "Draft",
            "Confirm": "Confirmed",
            "Defer": "Candidate",
            "Supersede": "Superseded",
        }[action],
        **fields,
    )
    if action != "Defer":
        resolve(db, r["id"], "Knowledge review", action)
    return new


def search(db, pid, q):
    query = clean(q.get("query", ""), 1024)
    limit = int(q.get("limit", 50))
    offset = int(q.get("offset", 0))
    check(0 < limit <= 100 and offset >= 0, "INVALID_PAGE")
    terms = ["r.kind='knowledge'", "r.project_id=?"]
    args = [pid]
    for k in ("category", "state", "source", "author", "tags"):
        if q.get(k):
            terms.append(f"instr(lower(json_extract(h.snapshot,'$.{k}')),lower(?))")
            args.append(q[k])
    if not q.get("history"):
        terms.append("r.revision=h.number")
    terms.append(
        "("
        + " OR ".join(
            f"instr(lower(json_extract(h.snapshot,'$.{k}')),lower(?))"
            for k in ("name", "tags", "body", "evidence", "refs")
        )
        + ")"
    )
    args.extend([query] * 5)
    return [
        json.loads(x["snapshot"])
        for x in db.rows(
            "SELECT h.snapshot FROM record_revision h JOIN record r ON r.id=h.record_id WHERE "
            + " AND ".join(terms)
            + " ORDER BY h.created_at DESC,h.rowid DESC LIMIT ? OFFSET ?",
            *args,
            limit,
            offset,
        )
    ]


def compile_context(db, pid, q):
    task = get(db, "task", q["task_id"], pid) if q.get("task_id") else {}
    project = get(db, "project", pid, pid)
    doc = dict(
        schema_version=1,
        project_id=pid,
        task_id=task.get("id"),
        objective=q.get("objective", task.get("name", project.get("objective", ""))),
        acceptance=q.get("acceptance", task.get("acceptance", "")),
        knowledge_refs=[],
        candidates=[],
        evidence_refs=[],
        execution_refs=[],
        asset_refs=[],
        code_refs=[],
        risks=[],
        unknowns=[],
        excluded=[],
        completed=[],
        pending=[],
        next_actions=[],
    )
    for key in ("completed", "pending", "next_actions", "risks", "code_refs"):
        if q.get(key):
            doc[key] = clean(q[key]).splitlines()
    for ref in refs(db, pid, q.get("refs", [])):
        k = ref["kind"]
        oid = ref["id"]
        if k == "knowledge":
            r = get(db, k, oid, pid)
            if r["state"] not in ("Candidate", "Confirmed"):
                doc["excluded"].append([oid, r["state"]])
                continue
            ref.update(
                {
                    x: r[x]
                    for x in (
                        "body",
                        "source",
                        "state",
                        "updated_at",
                        "author",
                        "verification",
                        "evidence",
                    )
                }
            )
            ref["evidence_issues"] = evidence_status(db, pid, r)
            if not r.get("evidence") or ref["evidence_issues"]:
                doc["unknowns"].append(oid)
            section = "knowledge_refs" if r["state"] == "Confirmed" else "candidates"
        elif k == "asset":
            section = "asset_refs"
        elif k in ("run", "execution", "experiment"):
            section = "execution_refs"
        else:
            section = "evidence_refs"
        if (
            PRIVATE.search(dump(ref))
            or SECRET.search(dump(ref))
            or len(dump(doc).encode()) + len(dump(ref).encode()) > 63500
        ):
            doc["excluded"].append([oid, "sensitive or size limit"])
            continue
        doc[section].append(ref)
    check(not PRIVATE.search(dump(doc)), "SENSITIVE_INPUT")
    check(len(dump(doc).encode()) <= 65536, "PACKAGE_TOO_LARGE")
    return dict(
        package=doc, digest=digest(doc), bytes=len(dump(doc).encode()), method="UTF-8"
    )


def evidence_status(db, pid, r):
    from .store import reference
    from yulong.core import Error

    issues = []
    for prior in r.get("refs", []):
        try:
            latest = reference(db, pid, prior["id"])
        except Error:
            issues.append([prior["id"], "unavailable"])
            continue
        if latest["revision"] != prior.get("revision"):
            issues.append([prior["id"], "revision changed"])
        if latest["kind"] == "asset":
            locations = db.rows(
                "SELECT status FROM location WHERE artifact_id=?", latest["id"]
            )
            if locations and not any(x["status"] == "available" for x in locations):
                issues.append([prior["id"], "location unavailable"])
    return issues


def compare_note(db, pid, q):
    from difflib import unified_diff

    row = get(db, "knowledge", q["id"], pid)
    n = int(q.get("revision", row["revision"] - 1))
    check(0 <= n < row["revision"], "INVALID_REVISION")
    previous = (
        json.loads(
            db.one(
                "SELECT snapshot FROM record_revision WHERE record_id=? AND number=?",
                row["id"],
                n,
            )["snapshot"]
        )
        if n
        else {}
    )

    def lines(r):
        if not r:
            return []
        return [
            r["name"],
            r["category"] + " · " + r["state"],
            "Evidence · " + r.get("evidence", ""),
            "Tags · " + r.get("tags", ""),
            *r["body"].splitlines(),
        ]

    changes = unified_diff(
        lines(previous),
        lines(row),
        fromfile=f"v{n}",
        tofile=f"v{row['revision']}",
        lineterm="",
    )
    return dict(
        before=n,
        after=row["revision"],
        changes="\n".join(changes),
        evidence_issues=evidence_status(db, pid, row),
        verification=row.get("verification"),
    )
