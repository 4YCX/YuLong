"""Settings backed by the current state directory. No global system writes."""

import json
from pathlib import Path
from .design import W, C, G, label
from .forms import confirm, export, form

OPTIONS = {
    "startup": ("Home", "Restore"),
    "language": ("English", "中文"),
    "theme": ("System", "Light", "Dark"),
    "density": ("Comfortable", "Compact"),
    "scale": (1.0, 1.15, 1.25, 1.5),
    "poll": (0, 30, 60, 300),
    "close_notice": (False, True),
}
SHORTCUTS = {"search": "Ctrl+K", "nav": "Ctrl+B", "utility": "Ctrl+J"}


def validated(prefs):
    if not isinstance(prefs, dict):
        raise ValueError
    out = {}
    for k, v in prefs.items():
        if (
            k in OPTIONS
            and v in OPTIONS[k]
            and (isinstance(v, bool) == isinstance(OPTIONS[k][0], bool))
        ):
            out[k] = v
        elif k in SHORTCUTS and isinstance(v, str) and len(v) < 25:
            seq = G.QKeySequence(v)
            if (
                seq.count() != 1
                or not seq.toString()
                or not seq.toString().startswith(("Ctrl+", "Alt+"))
            ):
                raise ValueError
            out[k] = seq.toString()
        elif k in ("grid", "board") and isinstance(v, bool):
            out[k] = v
        else:
            raise ValueError
    if (
        len(
            set(
                {
                    **SHORTCUTS,
                    **{k: v for k, v in out.items() if k in SHORTCUTS},
                }.values()
            )
        )
        != 3
    ):
        raise ValueError
    return out


def apply(ui, values):
    try:
        ui.prefs = validated({**ui.prefs, **values})
    except (ValueError, TypeError):
        return ui.error("Unknown preference or conflicting shortcut")
    ui.theme()
    ui.persist()
    ui.draw()
    schedule(ui)


def schedule(ui):
    if not hasattr(ui, "local_poll"):
        ui.local_poll = C.QTimer(ui)

        def tick():
            if (
                not ui.pending
                and not ui.selection
                and not W.QApplication.activeModalWidget()
                and ui.route in ("Home", "Overview")
            ):
                ui.refresh()

        ui.local_poll.timeout.connect(tick)
    ui.local_poll.stop()
    if ui.prefs.get("poll"):
        ui.local_poll.start(ui.prefs["poll"] * 1000)


def import_prefs(ui):
    name, _ = W.QFileDialog.getOpenFileName(
        ui, "Import preferences", "", "JSON (*.json)"
    )
    if not name:
        return
    p = Path(name)
    try:
        if p.is_symlink() or not p.is_file() or p.stat().st_size > 16384:
            raise ValueError
        doc = json.loads(p.read_text())
        if not isinstance(doc, dict) or doc.get("schema") != 1:
            raise ValueError
        values = validated(doc["preferences"])
        validated({**ui.prefs, **values})
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        return ui.error("Incompatible settings file or conflicting shortcuts")
    diffs = [
        f"{k}    {ui.prefs.get(k, 'Default')} → {v}"
        for k, v in values.items()
        if v != ui.prefs.get(k)
    ]
    if diffs and confirm(ui, "Review changes", "\n".join(diffs)):
        apply(ui, values)


def settings(ui):
    def section(title, subtitle, *widgets):
        ui.content.addWidget(
            ui.card(ui.title(title), label(ui.trn(subtitle), "muted", True), *widgets)
        )

    def button(name, fn):
        return ui.btn(name, fn, "link")

    def choice(key, title, labels=None):
        pick = W.QComboBox()
        pick.setObjectName("setting_" + key)
        pick.setMinimumWidth(156)
        for i, v in enumerate(OPTIONS[key]):
            pick.addItem(ui.trn(labels[i] if labels else str(v)), v)
        pick.setCurrentIndex(OPTIONS[key].index(ui.prefs.get(key, OPTIONS[key][0])))
        pick.activated.connect(lambda i: apply(ui, {key: OPTIONS[key][i]}))
        return ui.row(label(ui.trn(title), "bold"), None, pick)

    def reset():
        if confirm(
            ui,
            "Reset layout",
            "Clear saved panel sizes and navigation history for all projects? Records and drafts are kept.",
        ):
            ui.layouts.clear()
            ui.compact = False
            ui.inspector.hide()
            ui.utility.hide()
            ui.pin = False
            ui.persist()
            ui.draw()

    def shortcuts():
        values = form(
            ui,
            "Shortcuts",
            [(k, k.title() + " *") for k in SHORTCUTS],
            {k: ui.prefs.get(k, v) for k, v in SHORTCUTS.items()},
            "Use distinct Ctrl or Alt combinations.",
        )
        if values:
            apply(ui, values)

    def backup():
        if confirm(
            ui,
            "Back up metadata",
            "Save a private SQLite snapshot including local paths, notes and resource references. File contents and terminal history are excluded.",
        ):
            ui.api(
                "backup",
                dict(confirm=True),
                lambda r: W.QMessageBox.information(
                    ui, "Backup", r["file"] + " · " + str(r["bytes"]) + " B"
                ),
            )

    def health():
        ui.api("diagnostics", {}, lambda r: export(ui, "Diagnostics", r), False)

    if ui.tab == "General":
        section(
            "General",
            "Preferences apply to this workspace.",
            choice("startup", "On startup"),
            choice("language", "Language"),
        )
        section(
            "Shortcuts",
            "    ·    ".join(
                ui.trn(k.title()) + "   " + ui.prefs.get(k, v)
                for k, v in SHORTCUTS.items()
            ),
            ui.row(button("Edit shortcuts", shortcuts), None),
        )
    elif ui.tab == "Appearance":
        section(
            "Appearance",
            "Changes apply immediately.",
            choice("theme", "Theme"),
            choice("scale", "Text size", ["100%", "115%", "125%", "150%"]),
            choice("density", "Density"),
        )
        section(
            "Panels",
            "Reset panel sizes and project navigation. Drafts stay in the database.",
            ui.row(button("Reset layout", reset), None),
        )
    elif ui.tab == "Workspace & Data":
        section(
            "Local database",
            str(ui.root) + "    ·    " + str(ui.data.get("db_bytes", 0)) + " B",
            label(
                "SQLite · metadata only. Keep snapshots private. To switch roots, restart with --state-dir. No automatic deletion.",
                "muted",
                True,
            ),
            ui.row(button("Back up metadata", backup), None),
        )
        section(
            "Preferences",
            "Review differences before importing. Database files are never overwritten.",
            ui.row(
                button(
                    "Export preferences",
                    lambda: export(
                        ui, "Preferences", dict(schema=1, preferences=ui.prefs)
                    ),
                ),
                button("Import preferences", lambda: import_prefs(ui)),
                None,
            ),
        )
    elif ui.tab == "Permissions":
        grants = []
        for key, action in [
            ("storage", "Unregister"),
            ("environments", "Detach"),
            ("services", "Unregister service"),
            ("resources", "Release"),
        ]:
            for x in ui.data.get(key, []):
                if x.get("state") in (
                    "Archived",
                    "Unregistered",
                    "Detached",
                    "released",
                    "retired",
                ):
                    continue
                desc = (
                    x.get("path")
                    or x.get("workdir")
                    or x.get("executable_path")
                    or x.get("alias")
                    or "Manual"
                )
                grants.append(
                    ui.row(
                        label(x["name"] + "  ·  " + key, "bold", True),
                        label(desc, "muted", True),
                        None,
                        button(action, lambda x=x, a=action: ui.run_action(a, x)),
                    )
                )
        section(
            "Permissions",
            "User registrations · until revoked. Revocation blocks future use of this registration. Existing jobs continue. Release only marks a host in this database. OS permissions and SSH grants are separate.",
            *(grants or [label(ui.trn("No matching records"), "muted")]),
        )
    elif ui.tab == "Background Services":
        section(
            "Background Services",
            "Core runs per request. No startup service, automatic SSH reconnect or system notifications. Workflow dispatch runs only in its own control window.",
            choice(
                "poll",
                "Home / Overview local refresh",
                ["Off", "30 s", "60 s", "5 min"],
            ),
            choice("close_notice", "Warn about independent jobs", ["Off", "On"]),
        )
    elif ui.tab == "Network":
        section(
            "SSH profiles",
            "OpenSSH · strict host key checking. No automatic network probes or system proxy changes.",
            label(
                ", ".join(ui.data.get("ssh_profiles", [])) or ui.trn("Not configured"),
                "bold",
                True,
            ),
            ui.row(
                button("Connections", lambda: ui.go("Resources", tab="Connections")),
                None,
            ),
        )
    elif ui.tab == "Integrations":
        section(
            "External tools",
            "Executable discovery does not start applications or read credentials.",
            *[
                ui.row(
                    label(x["provider"], "bold"),
                    None,
                    label(x["executable_path"] or "Manual", "muted", True),
                )
                for x in ui.data.get("adapters", [])
            ],
            ui.row(button("AI Services", lambda: ui.go("AI Services")), None),
        )
    else:
        section(
            "Diagnostics",
            "YuLong 0.0.4    ·    SQLite v4    ·    "
            + str(ui.data.get("as_of", "Offline")),
            label(
                "Check database integrity and review a restricted error summary before saving.",
                "muted",
                True,
            ),
            ui.row(
                button("Check and export", health), button("Reset layout", reset), None
            ),
        )
