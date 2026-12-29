"""CLI adapters for references, settings, roster and the design library."""
from __future__ import annotations

from pathlib import Path

from . import library, packs, ref_inputs, roster, settings, shared, sheets, ui_requests
from .gallery import refresh_quiet
from .util import DrafterError, dumps, file_lock
from .workspace import Workspace


def _ws(args):
    from pathlib import Path
    return Workspace.load(Path(args.workspace).expanduser() if args.workspace else None)


def config_command(args):
    ws = _ws(args)
    if args.action == "get":
        if args.key:
            value = settings.get_setting(ws, args.key)
            return {"key": args.key, "value": value}, [dumps(value).strip()], 0
        values = settings.get_settings(ws)
        return {"settings": values}, [dumps(values).strip()], 0
    value = settings.cli_value(args.key, args.value)
    values = settings.set_settings(ws, {args.key: value})
    warning = refresh_quiet(ws)
    lines = ["%s = %s" % (args.key, dumps(values[args.key]).strip())]
    if warning:
        lines.append("warning: " + warning)
    return {"key": args.key, "value": values[args.key]}, lines, 0


def roster_command(args):
    ws = _ws(args)
    cmd = getattr(args, "roster_cmd", None)
    if cmd == "set":
        entry = roster.set_role(ws, args.role, args.address, args.contact)
        line = "%s = %s" % (args.role, entry["address"])
        if entry.get("contact"):
            line += "  (%s)" % entry["contact"]
        return {"role": args.role, "entry": entry}, [line], 0
    if cmd == "clear":
        data = roster.clear_roster(ws, args.role)
        msg = "cleared %s" % args.role if args.role else "roster cleared"
        return {"roster": data}, [msg], 0
    data = roster.load_roster(ws)
    lines = [
        "%s  %s  %s" % (role, data[role]["address"], data[role].get("contact") or "(no contact template)")
        for role in roster.ROLES if role in data
    ] or ["roster empty"]
    return {"roster": data}, lines, 0


def reference_command(args):
    ws = _ws(args)
    if args.action == "add":
        warnings = []
        refs = ref_inputs.add_refs(ws, args.files, args.name, args.pack, args.group, warnings)
        refresh_quiet(ws)
        lines = ["added %s (%s)" % (r["name"], r["format"]) for r in refs]
        return {"references": refs, "warnings": warnings}, lines + ["warning: " + w for w in warnings], 0
    if args.action == "prep":
        refs, messages = ref_inputs.prep_refs(ws, args.name)
        refresh_quiet(ws)
        return {"references": refs, "messages": messages}, messages, 0
    if args.action == "crop":
        files = ref_inputs.crop_ref(ws, args.name, args.page, args.rect, args.grid, args.inset)
        return {"files": files}, files, 0
    if args.action == "prompt":
        text = ref_inputs.ref_prompt(ws, args.name)
        return {"prompt": text}, [text.rstrip()], 0
    refs = ref_inputs.list_refs(ws)
    return {"references": refs}, [
        "%s · %s · %s · %d PNG(s) · %s" % (r["name"], r["format"], r["status"], len(r["pages"]),
                                           "analysis present" if r["analysis"] else "analysis pending")
        for r in refs] or ["no references"], 0


def _mark_lines(mark):
    return ["editing: %s since %s (%s)" % (mark.get("by"), mark.get("since"), mark.get("reason") or "no reason")]


def shared_command(args):
    """lib list | create | adopt: they do not need to run inside a working folder."""
    cmd = args.action
    if cmd == "list":
        r = shared.list_libraries()
        lines = []
        for lib in r["libraries"]:
            size = lib["size"] or {}
            kinds = ", ".join("%d %s" % (n, k) for k, n in sorted(lib["counts"].items())) or "empty"
            lines.append("%-16s %sx%s  latest %s (%d releases)  themes: %s  [%s]%s" % (
                lib["name"], size.get("width"), size.get("height"), lib["latest"] or "none", lib["releases"],
                ", ".join(lib["themes"]) or "-", kinds,
                "  EDITING by %s since %s" % (lib["editing"].get("by"), lib["editing"].get("since"))
                if lib["editing"] else ""))
        lines += ["warning: " + w for w in r["warnings"]]
        return r, lines or ["no shared libraries"], 0
    if cmd == "create":
        r = shared.create_library(args.name, args.size, args.title, args.lang, args.theme)
        return r, ["created shared library %s (%dx%d px): %s" % (r["name"], r["size"]["width"], r["size"]["height"],
                                                                  r["path"]),
                   "next: add references and let the UI agent build it (lib prompt session / init with "
                   "--workspace \"%s\"), then `lib release`" % Path(r["path"]).as_posix()], 0
    start = Path(args.source).expanduser() if args.source else (
        Path(args.workspace).expanduser() if args.workspace else None)
    source = Workspace.load(start)
    r = shared.adopt_library(args.name, source)
    lines = ["adopted %s as shared library %s: %s" % (source.root.name, r["name"], r["path"])]
    if r["released"]:
        lines.append("first release: %s" % r["released"])
    else:
        lines.append("library check failed; the library was kept. Fix it there, then run `lib release`:")
        lines += ["  " + e for e in r["errors"]]
    lines += ["warning: " + w for w in r["warnings"]]
    return r, lines, 1 if r["errors"] else 0


def usage_command(args, ws):
    vals = args.usage_args
    sub = vals[0] if vals and vals[0] in ("add", "remove") else None
    if sub == "remove":
        if len(vals) != 2:
            raise DrafterError("lib usage remove <number>")
        r = shared.remove_usage(ws, vals[1])
        return r, ["removed usage example #%s" % r["removed"]], 0
    if sub == "add":
        r = shared.usage_add(ws, vals[1:], args.selected)
        lines = ["recorded %d usage example(s)" % r["recorded"]]
        lines += ["  #%s %s/%s %s" % (x["id"], x["page"], x["attempt"], "" if x["recorded"] else "(already recorded)")
                  for x in r["results"]]
        lines += ["  warn: " + w for w in r["warnings"]]
        return r, lines, 0
    if vals:
        raise DrafterError("lib usage takes `add`, `remove` or nothing (got %r)" % vals[0])
    recs = shared.usage_query(ws, args.item, args.project)
    lines = ["#%s  %s  %s %s %s  \"%s\"  release %s  template %s  [%s]" % (
        r["id"], (r.get("at") or "")[:10], r.get("project"), r.get("page"), r.get("attempt"), r.get("title"),
        r.get("release"), r.get("template") or "-", ", ".join(r.get("components") or []))
        for r in recs]
    return {"usage": recs}, lines or ["no usage examples"], 0


def library_command(args):
    cmd = args.action
    if cmd in ("list", "create", "adopt"):
        return shared_command(args)
    ws = _ws(args)
    if cmd == "usage":
        return usage_command(args, ws)
    if cmd == "release":
        r = shared.release_library(ws, args.note or "", args.by, args.take_over)
        lines = [r["note"] if not r["created"] else
                 "released %s (%d files, %d previews)%s" % (r["release"], r["files"], r["previews"],
                                                            (": " + r["note"]) if r["note"] else "")]
        lines += ["warning: " + w for w in r["warnings"]]
        return r, lines, 0
    if cmd == "use":
        r = shared.use_library(ws, args.name, args.release)
        refresh_quiet(ws)
        lines = ["%s now uses shared library %s, release %s (default theme %s)" % (
            ws.root.name, r["name"], r["release"], r["default_theme"])]
        if r["backup"]:
            lines.append("  old local library moved to %s" % r["backup"])
        lines += ["  selected %s %s was built with %s; not rebuilt" % (p["page"], p["attempt"],
                                                                        p.get("library_rev") or "no recorded release")
                  for p in r["differing_pages"]]
        lines += ["  warn: " + w for w in r["warnings"]]
        return r, lines, 0
    if cmd == "update":
        r = shared.update_library(ws, args.to, args.allow_changes)
        if r.get("changed"):
            refresh_quiet(ws)
        return r, shared.update_lines(r), 0
    if cmd in ("init", "snapshot", "sheet", "apply"):
        ws.refuse_pinned("lib " + cmd)
    if cmd == "prompt" and args.task in ("init", "apply"):
        ws.refuse_pinned("lib prompt " + args.task)
    if cmd == "init":
        catalog = library.init_library(ws, args.theme)
        refresh_quiet(ws)
        return {"catalog": catalog}, ["library enabled; default theme: " + catalog["default_theme"]], 0
    if cmd == "snapshot":
        with shared.edit_guard(ws, args.by, args.take_over, args.reason):
            data = library.snapshot(ws, args.reason)
        refresh_quiet(ws)
        return data, ["snapshot: " + data["snapshot"], "library rev: " + data["rev"]], 0
    if cmd == "log":
        text = ui_requests.read_log(ws, args.since_last, args.reader)
        return {"log": text, "reader": args.reader}, [text.rstrip()] if text else [], 0
    if cmd == "request":
        data = ui_requests.request_ui(ws, args.page, args.attempt, args.reason, args.reply_to)
        refresh_quiet(ws)
        return data, ["waiting for UI request #%s · %s" % (data["request"], data["path"])], 0
    if cmd == "queue":
        items = ui_requests.queue_ui(ws)
        lines = [
            "#%s  %s/%s  reply-to %s  %s" % (
                r["request"], r["page"], r["attempt"], r["reply_to"] or "(none)", r["reason"]
            )
            for r in items
        ] or ["queue empty"]
        return {"requests": items}, lines, 0
    if cmd == "wait":
        data = ui_requests.wait_ui(ws, args.number, args.timeout, args.interval)
        return data, [data["answer"].rstrip()] if data["answer"] else [], 0
    if cmd == "answer":
        items = [item.strip() for item in (args.items or "").split(",") if item.strip()]
        data = ui_requests.answer_ui(ws, args.number, args.verdict, args.note, items)
        refresh_quiet(ws)
        lines = ["UI request #%s answered: %s" % (data["request"], data["action"])]
        if data.get("reply_to"):
            lines.append("reply to: %s" % data["reply_to"])
        else:
            lines.append("reply to: orchestrator (not registered)")
        if data.get("reply"):
            lines.append("reply: %s" % data["reply"])
        return data, lines, 0
    if cmd == "round-closed":
        rec = ui_requests.round_closed(ws)
        return {"last_round_end": rec}, [
            "round closed recorded (rev %s, last request #%04d)" % (rec["rev"], rec["last_request"])
        ], 0
    if cmd == "prompt":
        if args.task == "round-end":
            if len(args.values) > 1:
                raise DrafterError("lib prompt round-end takes at most 1 argument (optional legacy page)")
        else:
            counts = {"session": 0, "init": 0, "answer": 1, "apply": 2}
            if len(args.values) != counts[args.task]:
                raise DrafterError("lib prompt %s requires %d argument(s)" % (args.task, counts[args.task]))
        res = ui_requests.agent_prompt(ws, args.task, args.values, with_common=args.with_common, out=args.out)
        lines = []
        if res.get("note"):
            lines.append("note: " + res["note"])
        if res.get("nothing_to_do"):
            lines.append(res["message"])
            return res, lines, 0
        if res.get("out"):
            lines.append("wrote " + res["out"])
        else:
            lines.append(res["prompt"].rstrip())
        return res, lines, 0
    if cmd == "sheet":
        from .build import summary_lines
        data = sheets.build_sheets(ws, args.sheet)
        lines = [line for result in data["sheets"].values() for line in summary_lines(result)]
        return data, lines + data["warnings"], 0 if data["ok"] else 1
    if cmd == "apply":
        with shared.edit_guard(ws, args.by, args.take_over, "apply %s/%s" % (args.sheet, args.attempt)):
            data = sheets.apply_patch(ws, args.sheet, args.attempt)
        lines = ["library rev: " + data["rev"]]
        lines.extend("updated: " + name for name in data["updated"])
        lines.extend("skipped: " + why for why in data["skipped"])
        lines.extend("error: " + error for error in data["errors"])
        return data, lines, 0 if data["ok"] else 1
    warnings = []
    info = []
    if ws.is_pinned:
        errors, warnings, info = shared.check_pinned(ws)
    else:
        with file_lock(ws.runtime_dir / "config.lock", timeout=120):
            catalog = library.load_catalog(ws)
            errors = library.check_catalog(ws, catalog, warnings, info)
            if not errors:
                library.generate(ws, catalog)
    lines = errors or ["library check passed"]
    return ({"errors": errors, "warnings": warnings, "info": info},
            lines + ["warning: " + w for w in warnings] + ["info: " + i for i in info],
            1 if errors else 0)


def theme_command(args):
    ws = _ws(args)
    if args.action == "add":
        ws.refuse_pinned("theme add")
        with shared.edit_guard(ws, args.by, args.take_over, "Add theme %s" % args.name):
            catalog = library.add_theme(ws, args.name, args.source)
        lines = ["added theme %s · rev %s" % (args.name, catalog["rev"])]
    elif args.action == "default":
        settings.set_settings(ws, {"library.default_theme": args.name})
        catalog = library.load_catalog(ws)
        lines = ["default theme: " + library.effective_default_theme(ws, catalog)]
    else:
        catalog = library.load_catalog(ws)
        default = library.effective_default_theme(ws, catalog)
        lines = ["%s%s" % (t, " (default)" if t == default else "") for t in catalog["themes"]]
    if args.action != "list":
        refresh_quiet(ws)
    return {"themes": catalog["themes"], "default_theme": library.effective_default_theme(ws, catalog),
            "rev": catalog["rev"]}, lines, 0


def _edit_args(p):
    p.add_argument("--by", default="direct", help="who is editing (edit mark of a shared library folder)")
    p.add_argument("--take-over", dest="take_over", action="store_true",
                   help="continue an edit another session abandoned")


def register(sub):
    config = sub.add_parser("config", help="read or update workspace settings")
    cmds = config.add_subparsers(dest="action", required=True)
    cmds.add_parser("get").add_argument("key", nargs="?")
    p = cmds.add_parser("set")
    p.add_argument("key")
    p.add_argument("value")
    config.set_defaults(fn=config_command)

    rst = sub.add_parser("roster", help="manage session agent addresses (ui, orchestrator)")
    rcmds = rst.add_subparsers(dest="roster_cmd", required=False)
    p = rcmds.add_parser("set")
    p.add_argument("role")
    p.add_argument("address")
    p.add_argument("--contact", help='messaging command template with {address} and {message}')
    p = rcmds.add_parser("clear")
    p.add_argument("role", nargs="?")
    rst.set_defaults(fn=roster_command)

    pack = sub.add_parser("pack", help="browse local style pack catalogs")
    actions = pack.add_subparsers(dest="action", required=True)
    source = actions.add_parser("source").add_subparsers(dest="operation", required=True)
    for operation in ("add", "remove"):
        source.add_parser(operation).add_argument("folder")
    source.add_parser("list")
    p = actions.add_parser("list")
    p.add_argument("--track", choices=packs.TRACKS)
    p.add_argument("--text", default="")
    actions.add_parser("show").add_argument("slug")
    pack.set_defaults(fn=packs.command, needs_ws=False)

    refs = sub.add_parser("ref", help="add, prepare, crop or list style references")
    cmds = refs.add_subparsers(dest="action", required=True)
    p = cmds.add_parser("add")
    p.add_argument("files", nargs="*")
    p.add_argument("--pack")
    p.add_argument("--group", action="store_true")
    p.add_argument("--name")
    cmds.add_parser("prep").add_argument("name", nargs="?")
    p = cmds.add_parser("crop")
    p.add_argument("name")
    p.add_argument("page")
    p.add_argument("--rect", action="append")
    p.add_argument("--grid", help="split evenly into CxR cells (row-major from top-left)")
    p.add_argument("--inset", type=int, default=0, help="pixels to trim from each edge of a --grid cell")
    cmds.add_parser("list")
    cmds.add_parser("prompt").add_argument("name")
    refs.set_defaults(fn=reference_command)

    lib = sub.add_parser("lib", help="manage the design library, sheets and UI requests")
    cmds = lib.add_subparsers(dest="action", required=True)
    cmds.add_parser("init").add_argument("--theme")
    p = cmds.add_parser("snapshot")
    p.add_argument("--reason", required=True)
    _edit_args(p)
    cmds.add_parser("sheet").add_argument("sheet", nargs="?")
    cmds.add_parser("check")
    p = cmds.add_parser("apply")
    p.add_argument("sheet")
    p.add_argument("attempt")
    _edit_args(p)
    p = cmds.add_parser("request")
    p.add_argument("page")
    p.add_argument("attempt")
    p.add_argument("--reason", required=True)
    p.add_argument("--reply-to", dest="reply_to", help="producer address for the UI agent's reply")
    cmds.add_parser("queue")
    p = cmds.add_parser("wait")
    p.add_argument("number")
    p.add_argument("--timeout", type=float, default=600.0)
    p.add_argument("--interval", type=float, default=2.0)
    p = cmds.add_parser("answer")
    p.add_argument("number")
    p.add_argument("--action", dest="verdict", choices=ui_requests.ACTIONS, required=True)
    p.add_argument("--note", required=True)
    p.add_argument("--items")
    p = cmds.add_parser("log")
    p.add_argument("--since-last", action="store_true")
    p.add_argument("--reader", choices=ui_requests.LOG_READERS, default="orchestrator")
    cmds.add_parser("round-closed")
    p = cmds.add_parser("prompt")
    p.add_argument("task", choices=("session", "init", "answer", "apply", "round-end"))
    p.add_argument("values", nargs="*")
    p.add_argument("--with-common", action="store_true", help="prepend ui-common.md to the task prompt")
    p.add_argument("--out", help="write the prompt to this file (must not be inside library/)")
    cmds.add_parser("list", help="shared libraries on this computer")
    p = cmds.add_parser("create", help="create an empty shared library working folder")
    p.add_argument("name")
    p.add_argument("--size", required=True, help="16:9 | a4 | a4-landscape | letter | WxH (CSS px)")
    p.add_argument("--title")
    p.add_argument("--lang", default="en", choices=["en", "ko"])
    p.add_argument("--theme", help="name of the first theme (default: the library name)")
    p = cmds.add_parser("adopt", help="copy a project's local library into the shared home and release it")
    p.add_argument("name")
    p.add_argument("--from", dest="source", help="the project's working folder (default: the current one)")
    p = cmds.add_parser("release", help="library folder: check, then publish the current rev")
    p.add_argument("--note", default="")
    p.add_argument("--by", default="direct")
    p.add_argument("--take-over", dest="take_over", action="store_true")
    p = cmds.add_parser("use", help="project: pin a copy of a shared library release")
    p.add_argument("name")
    p.add_argument("--release")
    p = cmds.add_parser("update", help="pinned project: move to a newer (or given) release")
    p.add_argument("--to", metavar="RELEASE")
    p.add_argument("--allow-changes", dest="allow_changes", action="store_true")
    p = cmds.add_parser("usage", help="usage examples: [--item ID|name] [--project text] | add <page>… | "
                                      "add --selected | remove <number>")
    p.add_argument("usage_args", nargs="*")
    p.add_argument("--item")
    p.add_argument("--project")
    p.add_argument("--selected", action="store_true")
    lib.set_defaults(fn=library_command)

    theme = sub.add_parser("theme", help="add, list or select the default theme")
    cmds = theme.add_subparsers(dest="action", required=True)
    p = cmds.add_parser("add")
    p.add_argument("name")
    p.add_argument("--from", dest="source")
    _edit_args(p)
    cmds.add_parser("list")
    cmds.add_parser("default").add_argument("name")
    theme.set_defaults(fn=theme_command)
