"""Command line: python3 <skill>/scripts/drafter.py <command> ... (Windows: py -3 …; DESIGN §5).

Every command prints human-readable output, or one JSON object with --json.
Exit codes: 0 ok, 1 checks/operation failed, 2 usage or environment error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from . import TOOL_VERSION
from . import state as st_mod
from .util import EXIT_CHECK, EXIT_OK, EXIT_USAGE, DrafterError, human_bytes
from .workspace import Workspace

Result = Tuple[dict, List[str], int]


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # usage errors -> exit 2 with our format
        raise DrafterError("%s\n(see: %s --help)" % (message, self.prog))


def _ws(args) -> Workspace:
    start = Path(args.workspace).expanduser() if getattr(args, "workspace", None) else None
    return Workspace.load(start)


def _log(args) -> Callable[[str], None]:
    if getattr(args, "json", False):
        return lambda s: print(s, file=sys.stderr, flush=True)
    return lambda s: print(s, flush=True)


# ---------- commands ----------

def cmd_doctor(args) -> Result:
    from .doctor import doctor
    r = doctor(launch=not args.no_launch)
    lines = []
    for c in r["checks"]:
        mark = "ok  " if c["ok"] else ("FAIL" if c["required"] else "warn")
        lines.append("%s %-34s %s" % (mark, c["name"], c["detail"]))
        if c["fix"]:
            lines.append("     → %s" % c["fix"])
    lines.append("cache: %s" % r["cache"])
    lines.append("all requirements met" if r["ok"] else "requirements missing (see above)")
    return r, lines, EXIT_OK if r["ok"] else EXIT_USAGE


def cmd_agents_resolve(args) -> Result:
    from .agents import resolve_label, resolve_line
    r = resolve_label(args.label)
    if not r["ok"]:
        data = {k: v for k, v in r.items() if k != "ok"}
        raise DrafterError("cannot resolve \"%s\": %s" % (args.label, r["note"]), data=data)
    lines = [resolve_line(r)]
    if r["note"]:
        lines.append("  note: %s" % r["note"])
    return r, lines, EXIT_OK


def cmd_agents(args) -> Result:
    if getattr(args, "agents_cmd", None) == "resolve":
        return cmd_agents_resolve(args)
    from .agents import detect_agents, display_name
    if not 1 <= args.slots <= 26:
        raise DrafterError("--slots must be 1..26")
    r = detect_agents(args.slots)
    lines = []
    for a in r["agents"]:
        if not a["installed"]:
            lines.append("%-7s not installed (not on PATH)" % a["cli"])
            continue
        if a["models"] is not None:
            models = "%d models (%s)" % (len(a["models"]), a["models_source"])
        elif a["families"]:
            models = "models: %s" % a["models_source"]
        else:
            models = "models unknown"
        lines.append("%-7s %s %s · version %s · auth %s · %s" % (
            a["cli"], a["provider"], a["product"], a["version"] or "unknown", a["auth"], models))
        if a["families"]:
            lines.append("        families: " + ", ".join(display_name(a["cli"], f["family"]) for f in a["families"]))
        for n in a["notes"]:
            lines.append("        note: %s" % n)
    if r["suggestion"]:
        lines.append("suggestion (a family means its latest version; default effort is medium for every slot):")
        for s in r["suggestion"]:
            lines.append("  %s: %s%s" % (s["slot"], s["label"], "" if s["auth"] == "ok" else "  [auth unknown]"))
    else:
        lines.append("no usable agent CLI found (install and sign in to claude, codex or agy)")
    return r, lines, EXIT_OK


def cmd_init(args) -> Result:
    from .rounds import init_workspace
    target = Path(args.dir).expanduser() if args.dir else Path.cwd()
    r = init_workspace(target, args.size, args.title, args.lang)
    lines = ["created workspace %s (%dx%d px, lang %s)" % (r["root"], r["size"]["width"], r["size"]["height"], r["lang"])]
    lines += ["  " + c for c in r["created"]]
    lines.append("next: write shared/styles and rules/, then `page add <id> \"<title>\"`")
    return r, lines, EXIT_OK


def cmd_page(args) -> Result:
    from .rounds import page_add, page_list
    ws = _ws(args)
    if args.page_cmd == "add":
        r = page_add(ws, args.id, args.title)
        lines = ["created page %s \"%s\"" % (r["page"], r["title"]), "  brief: %s" % r["brief"]]
        lines += ["  note: " + n for n in r["notes"]]
        return r, lines, EXIT_OK
    pages = page_list(ws)
    lines = []
    for p in pages:
        lines.append("%-5s %-32s %3d attempts  last r%s  %s%s%s" % (
            p["page"], (p["title"] or "")[:32], p["attempts"],
            "%02d" % p["last_round"] if p["last_round"] is not None else "--",
            ("✓ " + p["selected"]) if p["selected"] else "  -",
            ("  ● %d open feedback" % p["open_feedback"]) if p["open_feedback"] else "",
            "  (excluded)" if p["excluded"] else ""))
    if not pages:
        lines.append("no pages yet (page add <id> \"<title>\")")
    return {"pages": pages}, lines, EXIT_OK


def _resolved_lines(resolved: dict, assigned: dict) -> List[str]:
    from .agents import resolve_line
    lines = []
    for aid, r in resolved.items():
        if not r:
            continue
        if r["ok"]:
            lines.append("  %s: %s%s" % (aid, resolve_line(r), ("  — " + r["note"]) if r["note"] else ""))
        else:
            lines.append("  warning: %s: cannot resolve \"%s\": %s (ask the user; do not pick another model)"
                         % (aid, assigned[aid], r["note"]))
    return lines


def cmd_round(args) -> Result:
    from .rounds import parse_directions, parse_producers, round_new, round_variant
    ws = _ws(args)
    producers = parse_producers(args.producer)
    if args.variant or args.source:
        if not (args.variant and args.source):
            raise DrafterError("--variant and --from go together")
        if args.parent or args.ref or args.round is not None or args.slots is not None or args.direction:
            raise DrafterError("--variant cannot be combined with --parent, --ref, --round, --slots or --direction")
        r = round_variant(ws, args.page, args.variant, args.source, producers, args.theme, args.target,
                          not args.no_resolve)
        lines = ["created variant %s/%s from %s" % (r["page"], r["attempt"], r["from"]),
                 "  %s" % r["dir"], "  prompt: %s/PROMPT.md" % r["dir"]]
        if r["assigned_producer"]:
            lines.append("  producer: %s" % r["assigned_producer"])
            lines += _resolved_lines({r["attempt"]: r["resolved"]}, {r["attempt"]: r["assigned_producer"]})
        return r, lines, EXIT_OK
    directions = parse_directions(args.direction)
    r = round_new(ws, args.page, args.slots, args.parent, args.ref or [], args.round, producers, args.theme,
                  args.target, not args.no_resolve, directions)
    lines = ["round %d for %s: %s%s" % (r["round"], r["page"], ", ".join(r["attempts"]),
                                        "  (slot count from defaults)" if r["slots_from_defaults"] else "")]
    if any(r["producers"].values()):
        lines.append("  producers: " + "; ".join("%s = %s" % (a, p or "(unassigned)")
                                                 for a, p in r["producers"].items()))
        lines += _resolved_lines(r["resolved"], r["producers"])
    if any(r["directions"].values()):
        lines.append("  directions:")
        for a, d in r["directions"].items():
            lines.append("    %s: %s" % (a, d or "(none)"))
    for note in r.get("direction_notes") or []:
        lines.append("  note: %s" % note)
    lines.append("  base: %s%s" % (r["parent"] or "none (blank skeleton)",
                                    ("; refs: " + ", ".join(r["refs"])) if r["refs"] else ""))
    lines.append("  BRIEF.md: Round %d section %s" % (r["round"], r["brief"]))
    if r["feedback_applied"]:
        lines.append("  open feedback moved into the brief: %s" % ", ".join(r["feedback_applied"]))
    for d in r["dirs"]:
        lines.append("  %s/PROMPT.md" % d)
    lines.append("next: fill the Round %d section of BRIEF.md, then hand each PROMPT.md to a producer" % r["round"])
    return r, lines, EXIT_OK


def cmd_defaults(args) -> Result:
    from .rounds import parse_producers, set_defaults
    ws = _ws(args)
    producers = parse_producers(args.producer)
    if args.slots is None and not producers and not args.clear:
        rd = ws.round_defaults
        changed = False
    else:
        rd = set_defaults(ws, args.slots, producers, args.clear)
        changed = True
    if not rd:
        lines = ["round defaults: not set (round new needs --slots)"]
    else:
        lines = ["round defaults%s:" % (" saved" if changed else ""),
                 "  slots: %s" % (rd.get("slots") if rd.get("slots") is not None else "(not set)")]
        for k, v in sorted((rd.get("producers") or {}).items()):
            lines.append("  producer %s: %s" % (k, v))
    return {"round_defaults": rd or None, "changed": changed}, lines, EXIT_OK


def cmd_prompt(args) -> Result:
    from .rounds import prompt_text
    ws = _ws(args)
    text = prompt_text(ws, args.page, args.attempt)
    return {"page": args.page, "attempt": args.attempt, "prompt": text}, [text.rstrip("\n")], EXIT_OK


def _build_targets(args) -> Tuple[Workspace, List[Tuple[str, str]], List[str]]:
    from .ids import split_page_attempt
    notes: List[str] = []
    modes = sum(bool(x) for x in (args.target, args.page, args.selected, args.all))
    if modes != 1:
        raise DrafterError("build needs exactly one of: <attempt path | page/attempt>, --page P, --selected, --all")
    if args.target:
        pa = split_page_attempt(args.target)
        p = Path(args.target).expanduser()
        if p.exists():
            ws = Workspace.load(p)
            pa = ws.resolve_attempt_path(p)
        elif pa:
            ws = _ws(args)
        else:
            raise DrafterError("%r is neither an attempt folder nor <page>/<attempt>" % args.target)
        ws.require_attempt(*pa)
        if pa[0] in ws.exclude:
            notes.append("%s is excluded in drafter.json (built anyway)" % pa[0])
        return ws, [pa], notes
    ws = _ws(args)
    if args.page:
        ws.require_page(args.page)
        ids = ws.attempt_ids(args.page)
        if not ids:
            raise DrafterError("page %s has no attempts" % args.page)
        return ws, [(args.page, a) for a in ids], notes
    st = st_mod.load(ws.root)
    targets = []
    for p in ws.draft_ids(include_excluded=False):
        if args.selected:
            a = st_mod.selected(st, p)
            if a and ws.attempt_dir(p, a).is_dir():
                targets.append((p, a))
        else:
            targets += [(p, a) for a in ws.attempt_ids(p)]
    if not targets:
        raise DrafterError("nothing to build")
    return ws, targets, notes


def cmd_build(args) -> Result:
    from .build import build_attempt, summary_lines
    from .gallery import refresh_quiet
    ws, targets, notes = _build_targets(args)
    log = _log(args)
    results, lines = [], []
    for n in notes:
        lines.append("note: " + n)
    for page, attempt in targets:
        r = build_attempt(ws, page, attempt)
        results.append(r)
        if len(targets) > 1 and not args.json:
            for ln in summary_lines(r):
                log(ln)
        else:
            lines += summary_lines(r)
    if not args.no_gallery:
        w = refresh_quiet(ws)
        if w:
            lines.append("warn: " + w)
    failed = [r for r in results if not r["ok"]]
    if len(targets) > 1:
        lines.append("built %d attempts: %d ok, %d failed%s" % (
            len(results), len(results) - len(failed), len(failed),
            (" (" + ", ".join("%s/%s" % (r["page"], r["attempt"]) for r in failed) + ")") if failed else ""))
    data = {"results": results, "failed": len(failed)} if len(results) > 1 else results[0]
    return data, lines, EXIT_CHECK if failed else EXIT_OK


def _shared_status(ws, lines: List[str]) -> dict:
    from . import shared
    out: dict = {}
    if ws.is_pinned:
        src = ws.library_source
        newer = shared.newer_release(ws)
        lines.append("shared library %s, release %s%s" % (src["name"], src["release"],
                                                          ("  (newer release %s: lib update)" % newer) if newer else ""))
        out["shared_library"] = {"name": src["name"], "release": src["release"], "newer_release": newer}
    elif ws.is_library:
        mark = shared.read_edit_mark(ws)
        latest = shared.latest_release(ws.root)
        lines.append("shared library %s, latest release %s" % (ws.root.name, latest or "none"))
        if mark:
            lines.append("editing: %s since %s (%s)" % (mark.get("by"), mark.get("since"), mark.get("reason") or "no reason"))
        out["shared_library"] = {"name": ws.root.name, "latest_release": latest, "editing": mark}
    return out


def cmd_status(args) -> Result:
    from .build import read_build
    from .rounds import page_summary
    from .ui_requests import count_open
    ws = _ws(args)
    st = st_mod.load(ws.root)
    open_requests = count_open(ws, args.page)
    if args.library:
        from .library import load_catalog
        catalog = load_catalog(ws) if ws.library_enabled else {}
        rev = catalog.get("rev")
        different = []
        for page in ([args.page] if args.page else ws.draft_ids()):
            ws.require_page(page)
            aid = st_mod.selected(st, page)
            if aid and rev:
                built_rev = ws.read_meta(page, aid)[0].get("library_rev")
                if built_rev != rev:
                    different.append({"page": page, "attempt": aid, "library_rev": built_rev})
        lines = ["library rev: %s" % rev] if rev else ["design library disabled"]
        lines.extend("%s/%s · built with %s" % (a["page"], a["attempt"], a["library_rev"] or "no recorded revision")
                     for a in different)
        outdated = [dict(a, current_rev=rev) for a in different]
        return {"library_rev": rev, "different": different, "library_outdated": outdated,
                "open_ui_requests": open_requests}, lines, EXIT_OK
    from .library import library_outdated, outdated_lines
    if not args.page:
        pages = [page_summary(ws, st, p) for p in ws.page_ids()]
        sheets = [page_summary(ws, st, p) for p in ws.sheet_ids()]
        lines = ["%s — %d pages, %dx%d px" % (ws.title, len(pages), ws.width, ws.height)]
        for p in pages + sheets:
            lines.append("  %-5s %-28s r%s  %2d attempts  %s%s" % (
                p["page"], (p["title"] or "")[:28],
                "%02d" % p["last_round"] if p["last_round"] is not None else "--", p["attempts"],
                ("✓ " + p["selected"]) if p["selected"] else "not selected",
                ("  ● %d open feedback" % p["open_feedback"]) if p["open_feedback"] else ""))
        unselected = [p["page"] for p in pages if not p["selected"] and not p["excluded"]]
        if unselected:
            lines.append("not selected: %s" % ", ".join(unselected))
        outdated = library_outdated(ws, st)
        lines.extend(outdated_lines(outdated))
        if ws.library_enabled:
            lines.append("open UI requests: %d" % open_requests)
        extra = _shared_status(ws, lines)
        res = {"title": ws.title, "pages": pages, "sheets": sheets, "unselected": unselected,
               "open_ui_requests": open_requests, "library_outdated": outdated}
        res.update(extra)
        return res, lines, EXIT_OK
    page = args.page
    ws.require_page(page)
    sel = st_mod.selected(st, page)
    attempts = []
    lines = ["%s %s" % (page, ws.page_title(page))]
    if sel:
        note = (st["selections"][page] or {}).get("note")
        lines.append("  selected: %s%s" % (sel, (" — " + note) if note else ""))
    cur_round = None
    for a in ws.attempt_ids(page):
        meta, err = ws.read_meta(page, a)
        b = read_build(ws, page, a)
        prod = meta.get("producer") or {}
        item = {"id": a, "status": meta.get("status") or ("error" if err else "?"), "title": meta.get("title") or "",
                "summary": meta.get("summary") or "", "parent": meta.get("parent"),
                "producer": prod, "build": None if not b else {"ok": b.get("ok"), "errors": b.get("errors"),
                                                              "warnings": b.get("warnings"),
                                                              "bytes": (b.get("pdf") or {}).get("bytes")},
                "report": (ws.attempt_dir(page, a) / "REPORT.md").is_file()}
        attempts.append(item)
        r = int(a[1:3])
        if r != cur_round:
            cur_round = r
            lines.append("  round %d" % r)
        if b:
            res = "build ok" if b.get("ok") else "build FAILED: " + ", ".join(b.get("errors") or [])
            if b.get("warnings"):
                res += " (warn: %s)" % ", ".join(b["warnings"])
        else:
            res = "not built"
        missing = [k for k, v in (("title", item["title"]), ("summary", item["summary"]), ("REPORT.md", item["report"])) if not v]
        who = " ".join(x for x in (prod.get("agent"), prod.get("model")) if x)
        lines.append("    %s%-12s %-8s %s%s%s" % ("✓ " if a == sel else "  ", a, item["status"], res,
                                                 ("  · " + who) if who else "",
                                                 ("  · missing " + ", ".join(missing)) if missing else ""))
        if item["title"]:
            lines.append("        %s" % item["title"])
    fb = st_mod.open_feedback(st, page)
    for f in fb:
        lines.append("  ● %s on %s: %s" % (f["id"], f["attempt"], f["text"]))
    outdated = library_outdated(ws, st, [page]) if not ws.is_sheet(page) else []
    lines.extend(outdated_lines(outdated))
    missing_directions: List[str] = []
    if not ws.is_sheet(page):
        from .brief import missing_slot_directions
        from .ids import parse_attempt
        parsed = [(it, parse_attempt(it["id"])) for it in attempts]
        rounds_ge1 = [pa.round for _, pa in parsed if pa and pa.round >= 1]
        if rounds_ge1:
            latest_round = max(rounds_ge1)
            round_items = [(it, pa) for it, pa in parsed if pa and pa.round == latest_round]
            base_slots = [it["id"] for it, pa in round_items if not pa.variant]
            has_open = any(it["status"] in ("pending", "needs-ui") for it, _ in round_items)
            if len(base_slots) >= 2 and has_open:
                missing_directions = missing_slot_directions(ws.page_dir(page) / "BRIEF.md", latest_round, base_slots)
    if missing_directions:
        lines.append("  note: missing slot directions for %s (fill the Slots table in BRIEF.md, or pass --direction to `round new`)"
                     % ", ".join(missing_directions))
    if ws.library_enabled:
        lines.append("open UI requests: %d" % open_requests)
    return {"page": page, "selected": sel, "attempts": attempts, "open_feedback": fb,
            "open_ui_requests": open_requests, "library_outdated": outdated,
            "missing_directions": missing_directions,
            "superseded": st["superseded"].get(page, [])}, lines, EXIT_OK


def cmd_select(args) -> Result:
    from .actions import do_select
    from .library import outdated_lines
    r = do_select(_ws(args), args.page, args.attempt, args.note)
    lines = ["selected %s/%s" % (r["page"], r["attempt"])]
    if r["superseded"]:
        lines.append("  previous selection %s is now superseded" % r["superseded"])
    lines += outdated_lines(r.get("library_outdated") or [])
    lines += ["  warn: " + w for w in r["warnings"]]
    return r, lines, EXIT_OK


def cmd_unselect(args) -> Result:
    from .actions import do_unselect
    r = do_unselect(_ws(args), args.page)
    return r, ["unselected %s (was %s)" % (r["page"], r["unselected"])], EXIT_OK


def cmd_feedback(args) -> Result:
    from .actions import do_feedback_add, do_feedback_dismiss
    ws = _ws(args)
    if args.fb_cmd == "add":
        r = do_feedback_add(ws, args.page, args.attempt, args.text)
        f = r["feedback"]
        return r, ["added feedback %s on %s/%s" % (f["id"], f["page"], f["attempt"])], EXIT_OK
    if args.fb_cmd == "dismiss":
        r = do_feedback_dismiss(ws, args.id)
        return r, ["dismissed %s" % args.id], EXIT_OK
    st = st_mod.load(ws.root)
    items = [f for f in st["feedback"] if (not args.open or f.get("status") == "open")
             and (not args.page or f.get("page") == args.page)]
    lines = ["%s  %-9s %s/%s  %s%s" % (f["id"], f.get("status"), f.get("page"), f.get("attempt"), f.get("text"),
                                       ("  (applied in %s)" % f["applied_in"]) if f.get("applied_in") else "")
             for f in items] or ["no feedback"]
    return {"feedback": items}, lines, EXIT_OK


def cmd_inplace(args) -> Result:
    from .history import inplace
    r = inplace(_ws(args), args.page, args.attempt, args.reason)
    return r, ["snapshot saved: %s" % r["snapshot"],
               "you may now edit %s/%s in place; rebuild afterwards" % (r["page"], r["attempt"])], EXIT_OK


def cmd_history(args) -> Result:
    from .history import list_history, restore
    ws = _ws(args)
    if args.restore:
        r = restore(ws, args.page, args.attempt, args.restore)
        return r, ["restored %s/%s to %s" % (r["page"], r["attempt"], r["restored"]),
                   "  current state saved first: %s" % r["saved_current_as"],
                   "  rebuild to refresh out/: build %s/%s" % (r["page"], r["attempt"])], EXIT_OK
    items = list_history(ws, args.page, args.attempt)
    lines = ["%s  %s  %s" % (h["stamp"], h.get("at") or "", h.get("reason") or "") for h in items] or ["no history"]
    return {"page": args.page, "attempt": args.attempt, "history": items}, lines, EXIT_OK


def cmd_deck(args) -> Result:
    from .deck import deck_build
    from .gallery import refresh_quiet
    ws = _ws(args)
    if args.deck_cmd == "list":
        st = st_mod.load(ws.root)
        decks = []
        lines = []
        for name, d in ws.decks.items():
            pages = list(d.get("pages") or [])
            missing = [p for p in pages if not st_mod.selected(st, p)]
            decks.append({"name": name, "title": d.get("title"), "pages": pages, "output": d.get("output"),
                          "unselected": missing})
            lines.append("%s: %s → decks/%s/%s%s" % (name, " ".join(pages) or "(no pages)", name, d.get("output"),
                                                      ("  (not selected: %s)" % ", ".join(missing)) if missing else ""))
        return {"decks": decks}, lines or ["no decks"], EXIT_OK
    copy_to = Path(args.copy_to) if args.copy_to else None
    from .deck import LOSSLESS_NOTE
    notes = []
    if args.quality is not None or args.dpi is not None:
        notes.append(LOSSLESS_NOTE)
        _log(args)("note: " + LOSSLESS_NOTE)
    r = deck_build(ws, args.name, args.compress, copy_to, args.allow_unselected,
                   rebuild_engine=args.rebuild_engine, log=_log(args))
    if notes:
        r["notes"] = notes
    lines = ["deck %s: %d pages → %s (%s)" % (r["deck"], r["pdf_pages"] or 0, r["output"], human_bytes(r["bytes"]))]
    lines.append("  " + " ".join("%s:%s" % (p["page"], p["attempt"]) for p in r["pages"]))
    if r["compressed"]:
        c = r["compressed"]
        lines.append("  compressed (lossless) %s → %s" % (human_bytes(c["before_bytes"]), human_bytes(c["after_bytes"])))
    if r["archived"]:
        lines.append("  previous deck archived: %s" % r["archived"])
    if r["copied_to"]:
        lines.append("  copied to %s" % r["copied_to"])
    from .library import outdated_lines
    lines += outdated_lines(r.get("library_outdated") or [])
    lines += ["  warn: " + w for w in r["warnings"]]
    refresh_quiet(ws)
    return r, lines, EXIT_OK


def cmd_export(args) -> Result:
    from .export import export, export_pdf, export_zip
    ws = _ws(args)
    if args.kind in ("zip", "pdf"):
        if args.target or args.selected:
            raise DrafterError("export %s takes no <page/attempt> or --selected (use --deck / --all)" % args.kind)
        if args.kind == "pdf":
            if args.all:
                raise DrafterError("--all is only for export zip")
            r = export_pdf(ws, args.deck, Path(args.out), log=_log(args))
            lines = ["exported deck %s (%d pages) → %s (%s)" % (r["deck"], len(r["pages"]), r["path"],
                                                                human_bytes(r["bytes"]))]
            from .gallery import refresh_quiet
            refresh_quiet(ws)
        else:
            if args.all and args.deck:
                raise DrafterError("--deck does not apply with --all")
            r = export_zip(ws, args.all, args.deck, Path(args.out), log=_log(args))
            lines = ["exported %d image(s) (2x) → %s (%s)" % (len(r["files"]), r["path"], human_bytes(r["bytes"]))]
        lines += ["  warn: " + w for w in r["warnings"]]
        return r, lines, EXIT_OK
    if args.all or args.deck:
        raise DrafterError("--all and --deck are only for export zip|pdf")
    r = export(ws, args.kind, args.target, args.selected, Path(args.out), log=_log(args))
    lines = ["exported %d %s file(s) to %s" % (len(r["files"]), args.kind, r["out"])]
    lines += ["  " + f for f in r["files"]] + ["  warn: " + w for w in r["warnings"]]
    return r, lines, EXIT_OK


def cmd_gallery(args) -> Result:
    from .gallery import write_gallery
    ws = _ws(args)
    r = write_gallery(ws)
    lines = ["gallery: %s" % r["index"], "  %d pages, %d attempts (data: %s)" % (r["pages"], r["attempts"], r["data"])]
    if not r["ui"]:
        lines.append("  warn: gallery UI files are missing from the skill (assets/gallery/index.html)")
    if args.open:
        from .util import open_path
        open_path(Path(r["index"]))
    return r, lines, EXIT_OK


def cmd_serve(args) -> Result:
    from .serve import serve, serve_status, serve_stop
    if args.status and args.stop:
        raise DrafterError("use only one of --status and --stop")
    ws = _ws(args)
    if args.status:
        rec = serve_status(ws)
        if rec is None:
            return {"running": False}, ["no gallery server is running for %s" % ws.root], EXIT_CHECK
        return ({"running": True, "url": rec["url"], "pid": rec["pid"], "port": rec["port"],
                 "started": rec.get("started")}, [rec["url"]], EXIT_OK)
    if args.stop:
        rec = serve_stop(ws)
        if rec is None:
            return {"running": False, "stopped": False}, ["no gallery server is running for %s" % ws.root], EXIT_CHECK
        if not rec["exited"]:
            return ({"running": True, "stopped": False, "pid": rec["pid"], "url": rec["url"]},
                    ["asked the server (pid %d) to stop but it is still running" % rec["pid"]], EXIT_CHECK)
        return ({"running": False, "stopped": True, "pid": rec["pid"], "url": rec["url"]},
                ["stopped gallery server %s (pid %d)" % (rec["url"], rec["pid"])], EXIT_OK)
    reused = {}
    code = serve(ws, args.port, args.open, log=_log(args), on_reuse=reused.update)
    if reused:
        return ({"reused": True, "running": True, "url": reused["url"], "pid": reused["pid"],
                 "port": reused["port"]}, [], code)
    return {"stopped": True}, [], code


def cmd_image(args) -> Result:
    from . import render as rnd
    import re as _re
    if args.image_cmd == "sheet":
        result = rnd.image_sheet([Path(value).expanduser() for value in args.inputs],
                                 Path(args.out).expanduser(), args.columns, args.width)
        return result, ["wrote " + result["out"]], EXIT_OK
    src = Path(args.input).expanduser()
    if args.image_cmd == "fit":
        r = rnd.image_fit(src, Path(args.out).expanduser(), args.width, enlarge=args.enlarge)
        how = "kept original size" if r["kept_size"] and not r["enlarged"] else "scaled"
        return r, ["%s %dx%d → %s %dx%d (%s)" % (src.name, r["source_width"], r["source_height"], r["out"],
                                                 r["width"], r["height"], how)], EXIT_OK
    rects = []
    for rect in args.rect:
        if not _re.fullmatch(r"\d+,\d+,\d+,\d+", rect):
            raise DrafterError("--rect needs four integers x,y,w,h")
        rects.append(tuple(int(v) for v in rect.split(",")))
    outs = [Path(o).expanduser() for o in args.out]
    if len(outs) == 1 and len(rects) > 1:
        o = outs[0]
        outs = [o.with_name("%s-%d%s" % (o.stem, i, o.suffix or ".png")) for i in range(1, len(rects) + 1)]
    if len(outs) != len(rects):
        raise DrafterError("give one --out per --rect (or a single --out name)")
    items = rnd.image_crop(src, rects, outs, args.width)
    return {"files": items}, ["%s %dx%d" % (i["out"], i["width"], i["height"]) for i in items], EXIT_OK


def cmd_migrate(args) -> Result:
    from .doctor import migrate
    start = Path(args.workspace).expanduser() if args.workspace else Path.cwd()
    r = migrate(start)
    if not r["changed"]:
        return r, ["workspace is already at format_version %d" % r["to"]], EXIT_OK
    return r, ["migrated to format_version %d (backup: %s)" % (r["to"], r["backup"])], EXIT_OK


# ---------- parser ----------

def make_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="drafter.py", description="pdf-drafter %s — draft fixed-size pages as HTML, review, merge to PDF"
                % TOOL_VERSION)
    p.add_argument("--version", action="version", version="pdf-drafter %s" % TOOL_VERSION)
    sub = p.add_subparsers(dest="cmd", metavar="<command>", parser_class=_Parser)

    s = sub.add_parser("doctor", help="check requirements (Python, browser, bundled pypdf, converters)")
    s.add_argument("--no-launch", action="store_true", help="find the browser but do not start it")
    s.add_argument("--no-compile", dest="no_launch", action="store_true", help=argparse.SUPPRESS)  # before 3.0
    s.set_defaults(fn=cmd_doctor, needs_ws=False)

    s = sub.add_parser("agents", help="detect local agent CLIs (claude, codex, agy) and suggest slot producers")
    s.add_argument("--slots", type=int, default=3, help="number of slots to suggest (default 3)")
    s.set_defaults(fn=cmd_agents, needs_ws=False)
    ag = s.add_subparsers(dest="agents_cmd", metavar="resolve", parser_class=_Parser)
    a = ag.add_parser("resolve", help="which CLI, model ID and effort a producer label means")
    a.add_argument("label", help="e.g. \"Anthropic Claude Sonnet (claude)\", \"hydrogen\", \"Codex high\"")

    s = sub.add_parser("init", help="create a workspace in the current folder")
    s.add_argument("--size", default="16:9", help="16:9 | a4 | a4-landscape | letter | WxH (CSS px)")
    s.add_argument("--title")
    s.add_argument("--lang", default="en", choices=["en", "ko"])
    s.add_argument("--dir", help="create the workspace here instead of the current folder")
    s.set_defaults(fn=cmd_init)

    s = sub.add_parser("page", help="add or list pages")
    ps = s.add_subparsers(dest="page_cmd", metavar="add|list", parser_class=_Parser)
    a = ps.add_parser("add", help="create pages/<id>/ with BRIEF.md")
    a.add_argument("id")
    a.add_argument("title")
    ps.add_parser("list", help="list pages")
    s.set_defaults(fn=cmd_page)

    s = sub.add_parser("round", help="start a round of slots, or a variant")
    rs = s.add_subparsers(dest="round_cmd", metavar="new", parser_class=_Parser)
    a = rs.add_parser("new", help="round new <page> --slots N [--parent ID] [--ref ID ...] | --variant NAME --from ID")
    a.add_argument("page")
    a.add_argument("--slots", type=int, help="number of slots (default: round_defaults.slots, see `defaults`)")
    a.add_argument("--producer", action="append", metavar="SLOT=TEXT",
                   help="assigned producer for this round only, e.g. a=\"Claude Sonnet medium\" (repeatable)")
    a.add_argument("--direction", action="append", metavar="SLOT=TEXT",
                   help="slot-specific direction for BRIEF.md, e.g. a=\"one dominant figure\" (repeatable)")
    a.add_argument("--no-resolve", action="store_true",
                   help="do not look up the model ID behind each producer label")
    a.add_argument("--parent")
    a.add_argument("--ref", nargs="+", action="extend")
    a.add_argument("--round", type=int, help="add slots to this round number instead of starting the next one")
    a.add_argument("--variant")
    a.add_argument("--from", dest="source")
    a.add_argument("--theme", metavar="NAME")
    a.add_argument("--target", action="append", metavar="ID")
    s.set_defaults(fn=cmd_round)

    s = sub.add_parser("defaults", help="show or save round defaults: slot count and producer per slot")
    s.add_argument("--slots", type=int)
    s.add_argument("--producer", action="append", metavar="SLOT=TEXT",
                   help="e.g. a=\"Claude Sonnet medium\" (repeatable; an empty value removes that slot)")
    s.add_argument("--clear", action="store_true", help="remove the saved defaults (then apply --slots/--producer)")
    s.set_defaults(fn=cmd_defaults)

    s = sub.add_parser("prompt", help="print the slot instructions (PROMPT.md)")
    s.add_argument("page")
    s.add_argument("attempt")
    s.set_defaults(fn=cmd_prompt)

    s = sub.add_parser("build", help="render, check and rasterize attempts")
    s.add_argument("target", nargs="?", help="attempt folder or <page>/<attempt>")
    s.add_argument("--page")
    s.add_argument("--selected", action="store_true")
    s.add_argument("--all", action="store_true")
    s.add_argument("--no-gallery", action="store_true", help="do not refresh _gallery/data.js")
    s.set_defaults(fn=cmd_build)

    s = sub.add_parser("status", help="rounds, attempts, selections and open feedback")
    s.add_argument("page", nargs="?")
    s.add_argument("--library", action="store_true")
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("select", help="record the selected attempt of a page")
    s.add_argument("page")
    s.add_argument("attempt")
    s.add_argument("--note")
    s.set_defaults(fn=cmd_select)

    s = sub.add_parser("unselect", help="remove a page's selection")
    s.add_argument("page")
    s.set_defaults(fn=cmd_unselect)

    s = sub.add_parser("feedback", help="feedback notes: add | list | dismiss")
    fs = s.add_subparsers(dest="fb_cmd", metavar="add|list|dismiss", parser_class=_Parser)
    a = fs.add_parser("add")
    a.add_argument("page")
    a.add_argument("attempt")
    a.add_argument("text")
    a = fs.add_parser("list")
    a.add_argument("--open", action="store_true")
    a.add_argument("--page")
    a = fs.add_parser("dismiss")
    a.add_argument("id")
    s.set_defaults(fn=cmd_feedback)

    s = sub.add_parser("inplace", help="snapshot an attempt before an explicit in-place edit")
    s.add_argument("page")
    s.add_argument("attempt")
    s.add_argument("--reason", required=True, help="the user's instruction, verbatim")
    s.set_defaults(fn=cmd_inplace)

    s = sub.add_parser("history", help="list or restore in-place snapshots")
    s.add_argument("page")
    s.add_argument("attempt")
    s.add_argument("--restore", metavar="STAMP")
    s.set_defaults(fn=cmd_history)

    s = sub.add_parser("deck", help="deck build [name] | deck list")
    ds = s.add_subparsers(dest="deck_cmd", metavar="build|list", parser_class=_Parser)
    a = ds.add_parser("build")
    a.add_argument("name", nargs="?")
    a.add_argument("--compress", action="store_true", help="lossless: compressed streams, duplicate objects removed")
    a.add_argument("--quality", type=float, default=None, help=argparse.SUPPRESS)  # removed in 3.0: ignored
    a.add_argument("--dpi", type=int, default=None, help=argparse.SUPPRESS)  # removed in 3.0: ignored
    a.add_argument("--rebuild-engine", action="store_true",
                   help="also rebuild selected drafts built with another engine (WebKit, before 3.0)")
    a.add_argument("--copy-to", metavar="DIR")
    a.add_argument("--allow-unselected", action="store_true")
    ds.add_parser("list")
    s.set_defaults(fn=cmd_deck)

    s = sub.add_parser("export", help="export png|html <page/attempt | --selected> --out DIR | "
                                      "export zip [--all] [--deck NAME] --out FILE.zip | "
                                      "export pdf [--deck NAME] --out FILE.pdf")
    s.add_argument("kind", choices=["png", "html", "zip", "pdf"])
    s.add_argument("target", nargs="?")
    s.add_argument("--selected", action="store_true")
    s.add_argument("--all", action="store_true", help="zip: every successfully built attempt as <page>/<attempt>.png")
    s.add_argument("--deck", help="zip/pdf: deck whose order and pages to use (default: like deck build)")
    s.add_argument("--out", required=True, help="png/html: folder; zip/pdf: file")
    s.set_defaults(fn=cmd_export)

    s = sub.add_parser("gallery", help="regenerate _gallery/ and print its path")
    s.add_argument("--open", action="store_true", help="open it in the default browser")
    s.set_defaults(fn=cmd_gallery)

    s = sub.add_parser("serve", help="live gallery on 127.0.0.1 with select/feedback buttons "
                                     "(reuses this workspace's running server)")
    s.add_argument("--port", type=int, default=8765, help="first port to try (next free one is used)")
    s.add_argument("--open", action="store_true", help="open the gallery URL in the default browser")
    s.add_argument("--status", action="store_true", help="print the running server's URL (exit 1 if none)")
    s.add_argument("--stop", action="store_true", help="stop the running server of this workspace")
    s.set_defaults(fn=cmd_serve)

    s = sub.add_parser("migrate", help="upgrade the workspace format (backs up first)")
    s.set_defaults(fn=cmd_migrate)

    s = sub.add_parser("image", help="image fit <in> --width N --out <out> | image crop <in> --rect x,y,w,h --out <out>")
    isub = s.add_subparsers(dest="image_cmd", metavar="fit|crop|sheet", parser_class=_Parser)
    a = isub.add_parser("fit", help="scale an image to a width (never enlarges unless --enlarge)")
    a.add_argument("input")
    a.add_argument("--width", type=int, required=True)
    a.add_argument("--out", required=True, help="output file (.png, .jpg or .webp)")
    a.add_argument("--enlarge", action="store_true")
    a = isub.add_parser("sheet", help="make a labeled grid of up to 40 images")
    a.add_argument("inputs", nargs="+")
    a.add_argument("--out", required=True)
    a.add_argument("--columns", type=int, default=4)
    a.add_argument("--width", type=int, default=1920)
    a = isub.add_parser("crop", help="cut one or more rectangles (source pixels) out of an image")
    a.add_argument("input")
    a.add_argument("--rect", action="append", required=True, help="x,y,w,h (repeatable)")
    a.add_argument("--out", action="append", required=True,
                   help="output file per --rect, or one name used as <stem>-1.png, <stem>-2.png …")
    a.add_argument("--width", type=int, help="also scale each crop to this width")
    s.set_defaults(fn=cmd_image, needs_ws=False)
    from .d2_cli import register
    register(sub)
    return p


def _strip_global(argv: List[str]) -> Tuple[List[str], bool, Optional[str]]:
    out, as_json, ws = [], False, None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--":
            out.extend(argv[i:])
            break
        if a == "--json":
            as_json = True
        elif a == "--workspace" and i + 1 < len(argv):
            ws = argv[i + 1]
            i += 1
        elif a.startswith("--workspace="):
            ws = a.split("=", 1)[1]
        else:
            out.append(a)
        i += 1
    return out, as_json, ws


def main(argv: Optional[List[str]] = None) -> int:
    from .util import console_utf8
    console_utf8()
    raw = list(sys.argv[1:] if argv is None else argv)
    rest, as_json, ws = _strip_global(raw)
    parser = make_parser()
    try:
        args = parser.parse_args(rest)
        args.json = as_json
        args.workspace = ws
        if not getattr(args, "fn", None):
            parser.print_help()
            return EXIT_USAGE
        for sub_attr, name in (("page_cmd", "page"), ("round_cmd", "round"), ("fb_cmd", "feedback"),
                               ("deck_cmd", "deck"), ("image_cmd", "image")):
            if args.cmd == name and not getattr(args, sub_attr, None):
                raise DrafterError("`%s` needs a subcommand (see: drafter.py %s --help)" % (name, name))
        if args.cmd == "serve":
            data, lines, code = args.fn(args)  # long-running: each export opens its own browser
        else:
            from .render import session
            with session():  # at most one headless browser per command, started on first use
                data, lines, code = args.fn(args)
    except DrafterError as e:
        if as_json:
            out = {"ok": False, "error": e.message}
            out.update(e.data)
            print(json.dumps(out, ensure_ascii=False, indent=2))
        else:
            for warning in e.data.get("warnings", []):
                print("warning: " + warning, file=sys.stderr)
            print("error: %s" % e.message, file=sys.stderr)
        return e.code
    except KeyboardInterrupt:
        return 130
    if as_json:
        out = {"ok": code == EXIT_OK}
        out.update(data)
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for ln in lines:
            print(ln)
    return code
