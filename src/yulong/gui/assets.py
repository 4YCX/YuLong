"""Project asset actions. Keep transfer planning separate from dispatch."""

from .forms import form, confirm, export
from yulong.product.assets import TYPES


def action(ui, name, x):
    pid = x.get("project_id") or ui.pid
    args = dict(project_id=pid, id=x.get("id"), base=x.get("revision"))
    if name in ("Register Asset", "Add location"):
        roots = [("Project directory", "")]
        roots += [
            ("Environment · " + n, "env/" + v)
            for n, v in ui.choices("environments", pid, False)
        ]
        roots += [
            ("Storage · " + n, "store/" + v)
            for n, v in ui.choices("storage", None, False)
        ]
        q = form(
            ui,
            name,
            [
                ("root", "Authorized root", roots),
                ("rel", "Relative file path *"),
                ("ref", "Local Git ref (optional)"),
                ("asset_type", "Category", list(TYPES)),
            ],
            {"asset_type": x.get("asset_type", "Other")},
            "Index metadata only. A Git reference is pinned to the resolved commit. SSH registration reads the file hash on the host.",
        )
        if q:
            root = q.pop("root")
            if root:
                q["environment_id" if root.startswith("env/") else "storage_id"] = (
                    root.split("/", 1)[1]
                )
            return ui.api(
                "index_asset",
                dict(q, **args),
                lambda r: ui.go("Assets", pid, "All", r["id"]),
            )
    elif name in ("Verify locations", "Preview asset"):
        local = bool(x.get("revision"))
        if not local or name == "Preview asset":
            choices = [
                (
                    loc.get("remote_path")
                    or loc.get("rel") + " · " + (loc.get("ref") or "working tree"),
                    i if local else loc["id"],
                )
                for i, loc in enumerate(x["locations"])
            ]
            if not choices:
                return ui.error("No locations")
            opt = form(ui, name, [("location", "Location", choices)])
            if not opt:
                return
            args["index" if local else "location_id"] = opt["location"]
        if name == "Preview asset":
            return ui.api(
                "preview_asset",
                args,
                lambda r: export(ui, x["name"], r["content"]),
                False,
            )
        return ui.api("verify_asset", args)
    elif name == "Transfer":
        sources = [
            (a["name"] + " · " + loc["alias"] + " · " + loc["remote_path"], loc["id"])
            for a in ui.owned("assets")
            if not a.get("revision") and (not x or x["id"] == a["id"])
            for loc in a["locations"]
            if loc["status"] == "available"
        ]
        targets = [
            (e["name"] + " · " + e["workdir"], e["id"])
            for e in ui.owned("environments")
            if e.get("resource_id") and e["state"] == "Active"
        ]
        if not sources or not targets:
            return ui.error(
                "Direct transfer requires a verified SSH asset and an attached SSH environment. Local and Git indexes are reference only."
            )
        q = form(
            ui,
            name,
            [
                ("location_id", "SSH source *", sources),
                ("target_environment_id", "Destination environment *", targets),
                ("rel", "Destination relative path *"),
                ("config", "Approved source-side SSH config path (optional)"),
            ],
            hint="Checks identity, free space, hash and route. Existing files are never overwritten. No relay fallback.",
            confirm="Check route",
        )
        if q:
            return ui.api(
                "plan_transfer",
                dict(q, project_id=pid, confirm=True),
                lambda plan: dispatch(ui, pid, plan, "start"),
            )
    else:
        return ui.api(
            "review_transfer",
            args,
            lambda plan: dispatch(ui, pid, plan, name.split()[0].lower()),
            False,
        )


def dispatch(ui, pid, plan, action):
    body = "\n".join(f"{k} · {v}" for k, v in plan.items())
    if confirm(ui, action.capitalize() + " transfer", body):
        ui.api(
            "run_transfer",
            dict(
                project_id=pid,
                id=plan["id"],
                digest=plan["digest"],
                action=action,
                confirm=True,
            ),
            lambda _: ui.go("Activity", tab="Infrastructure"),
        )
