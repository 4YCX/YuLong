"""CLI adapters for explicit, scoped requests."""

from pathlib import Path
from . import plans


def configure(groups, commands):
    c = commands(groups.add_parser("workflow"), "import show validate plan approve")
    c["import"].add_argument("--project", required=True)
    c["import"].add_argument("--spec", type=Path, required=True)
    for k in ("show", "validate", "plan", "approve"):
        c[k].add_argument("id")
    c["plan"].add_argument("--request-id")
    c["approve"].add_argument("--digest", required=True)


def execute(db, a):
    if a.action == "import":
        return plans.save(db, a.project, plans.read_spec(a.spec))
    if a.action == "show":
        return plans.show(db, a.id)
    if a.action == "validate":
        return plans.preview(db, a.id)
    if a.action == "plan":
        return plans.plan(db, a.id, a.request_id)
    if a.action == "approve":
        return plans.approve(db, a.id, a.digest)
