"""CLI adapters for references, settings and the design library."""
from __future__ import annotations

from . import library, ref_inputs, settings, sheets, ui_requests
from .gallery import refresh_quiet
from .util import DrafterError, dumps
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


def reference_command(args):
    ws = _ws(args)
    if args.action == "add":
        refs = ref_inputs.add_refs(ws, args.files, args.name)
        refresh_quiet(ws)
        return {"references": refs}, ["added %s (%s)" % (r["name"], r["format"]) for r in refs], 0
    if args.action == "prep":
        refs, messages = ref_inputs.prep_refs(ws, args.name)
        refresh_quiet(ws)
        return {"references": refs, "messages": messages}, messages, 0
    if args.action == "crop":
        files = ref_inputs.crop_ref(ws, args.name, args.page, args.rect)
        return {"files": files}, files, 0
    if args.action == "prompt":
        text = ref_inputs.ref_prompt(ws, args.name)
        return {"prompt": text}, [text.rstrip()], 0
    refs = ref_inputs.list_refs(ws)
    return {"references": refs}, [
        "%s · %s · %s · %d PNG(s) · %s" % (r["name"], r["format"], r["status"], len(r["pages"]),
                                           "analysis present" if r["analysis"] else "analysis pending")
        for r in refs] or ["no references"], 0


def library_command(args):
    ws = _ws(args)
    cmd = args.action
    if cmd == "init":
        catalog = library.init_library(ws, args.theme)
        refresh_quiet(ws)
        return {"catalog": catalog}, ["library enabled; default theme: " + catalog["default_theme"]], 0
    if cmd == "snapshot":
        data = library.snapshot(ws, args.reason)
        refresh_quiet(ws)
        return data, ["snapshot: " + data["snapshot"], "library rev: " + data["rev"]], 0
    if cmd == "log":
        text = ui_requests.read_log(ws, args.since_last)
        return {"log": text}, [text.rstrip()] if text else [], 0
    if cmd == "request":
        data = ui_requests.request_ui(ws, args.page, args.attempt, args.reason)
        refresh_quiet(ws)
        return data, ["waiting for UI request #%s · %s" % (data["request"], data["path"])], 0
    if cmd == "answer":
        items = [item.strip() for item in (args.items or "").split(",") if item.strip()]
        data = ui_requests.answer_ui(ws, args.number, args.verdict, args.note, items)
        refresh_quiet(ws)
        return data, ["UI request #%s answered: %s" % (args.number, args.verdict)], 0
    if cmd == "prompt":
        counts = {"init": 0, "answer": 1, "apply": 2, "round-end": 1}
        if len(args.values) != counts[args.task]:
            raise DrafterError("lib prompt %s requires %d argument(s)" % (args.task, counts[args.task]))
        text = ui_requests.agent_prompt(ws, args.task, args.values)
        return {"prompt": text}, [text.rstrip()], 0
    if cmd == "sheet":
        from .build import summary_lines
        data = sheets.build_sheets(ws, args.sheet)
        lines = [line for result in data["sheets"].values() for line in summary_lines(result)]
        return data, lines + data["warnings"], 0 if data["ok"] else 1
    if cmd == "apply":
        data = sheets.apply_patch(ws, args.sheet, args.attempt)
        lines = ["library rev: " + data["rev"]]
        lines.extend("updated: " + name for name in data["updated"])
        lines.extend("skipped: " + why for why in data["skipped"])
        lines.extend("error: " + error for error in data["errors"])
        return data, lines, 0 if data["ok"] else 1
    catalog = library.load_catalog(ws)
    warnings = []
    errors = library.check_catalog(ws, catalog, warnings)
    if not errors:
        library.generate(ws, catalog)
    lines = errors or ["library check passed"]
    return {"errors": errors, "warnings": warnings}, lines + ["warning: " + w for w in warnings], 1 if errors else 0


def theme_command(args):
    ws = _ws(args)
    if args.action == "add":
        catalog = library.add_theme(ws, args.name, args.source)
        lines = ["added theme %s · rev %s" % (args.name, catalog["rev"])]
    elif args.action == "default":
        settings.set_settings(ws, {"library.default_theme": args.name})
        catalog = library.load_catalog(ws)
        lines = ["default theme: " + catalog["default_theme"]]
    else:
        catalog = library.load_catalog(ws)
        lines = ["%s%s" % (t, " (default)" if t == catalog["default_theme"] else "") for t in catalog["themes"]]
    if args.action != "list":
        refresh_quiet(ws)
    return {"themes": catalog["themes"], "default_theme": catalog["default_theme"],
            "rev": catalog["rev"]}, lines, 0


def register(sub):
    config = sub.add_parser("config", help="read or update workspace settings")
    cmds = config.add_subparsers(dest="action", required=True)
    cmds.add_parser("get").add_argument("key", nargs="?")
    p = cmds.add_parser("set")
    p.add_argument("key")
    p.add_argument("value")
    config.set_defaults(fn=config_command)

    refs = sub.add_parser("ref", help="add, prepare, crop or list style references")
    cmds = refs.add_subparsers(dest="action", required=True)
    p = cmds.add_parser("add")
    p.add_argument("files", nargs="+")
    p.add_argument("--name")
    cmds.add_parser("prep").add_argument("name", nargs="?")
    p = cmds.add_parser("crop")
    p.add_argument("name")
    p.add_argument("page")
    p.add_argument("--rect", action="append", required=True)
    cmds.add_parser("list")
    cmds.add_parser("prompt").add_argument("name")
    refs.set_defaults(fn=reference_command)

    lib = sub.add_parser("lib", help="manage the design library, sheets and UI requests")
    cmds = lib.add_subparsers(dest="action", required=True)
    cmds.add_parser("init").add_argument("--theme")
    cmds.add_parser("snapshot").add_argument("--reason", required=True)
    cmds.add_parser("sheet").add_argument("sheet", nargs="?")
    cmds.add_parser("check")
    p = cmds.add_parser("apply")
    p.add_argument("sheet")
    p.add_argument("attempt")
    p = cmds.add_parser("request")
    p.add_argument("page")
    p.add_argument("attempt")
    p.add_argument("--reason", required=True)
    p = cmds.add_parser("answer")
    p.add_argument("number")
    p.add_argument("--action", dest="verdict", choices=ui_requests.ACTIONS, required=True)
    p.add_argument("--note", required=True)
    p.add_argument("--items")
    cmds.add_parser("log").add_argument("--since-last", action="store_true")
    p = cmds.add_parser("prompt")
    p.add_argument("task", choices=("init", "answer", "apply", "round-end"))
    p.add_argument("values", nargs="*")
    lib.set_defaults(fn=library_command)

    theme = sub.add_parser("theme", help="add, list or select the default theme")
    cmds = theme.add_subparsers(dest="action", required=True)
    p = cmds.add_parser("add")
    p.add_argument("name")
    p.add_argument("--from", dest="source")
    cmds.add_parser("list")
    cmds.add_parser("default").add_argument("name")
    theme.set_defaults(fn=theme_command)
