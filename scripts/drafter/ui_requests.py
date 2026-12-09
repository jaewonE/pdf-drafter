"""UI verdicts and the library prompts printed for the orchestrator."""
from __future__ import annotations

import json
import re

from .brief import render_template
from .library import load_catalog, log_entry
from .util import ASSETS, DRAFTER_PY, SKILL_ROOT, DrafterError, file_lock, now_iso
from .util import write_text_atomic

REQUEST_ID = re.compile(r"\d{4,}")
RECORD = "<!-- drafter-request "
ACTIONS = ("use", "generalize", "define", "exception")


def _path(ws, request):
    if not REQUEST_ID.fullmatch(request):
        raise DrafterError("UI request ID must be at least four digits")
    return ws.library_dir / "requests" / (request + ".md")


def _record(path):
    if not path.is_file():
        raise DrafterError("UI request #%s does not exist" % path.stem)
    text = path.read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith(RECORD) and line.endswith(" -->"):
            return text, json.loads(line[len(RECORD):-4])
    raise DrafterError("invalid UI request #%s" % path.stem)


def _record_line(data):
    return RECORD + json.dumps(data, ensure_ascii=False).replace(">", r"\u003e") + " -->"


def pending_requests(ws, meta):
    return [n for n in meta.get("ui_requests", []) if _path(ws, n).is_file() and
            not _record(_path(ws, n))[1].get("answer")]


def count_open(ws, page=None):
    if not ws.library_enabled:
        return 0
    count = 0
    for path in (ws.library_dir / "requests").glob("*.md"):
        if REQUEST_ID.fullmatch(path.stem):
            _, record = _record(path)
            if not record.get("answer") and (page is None or record["page"] == page):
                count += 1
    return count


def request_ui(ws, page, attempt, reason):
    from .build import read_build
    ws.require_attempt(page, attempt)
    if not reason.strip():
        raise DrafterError("request reason is required")
    with file_lock(ws.runtime_dir / "config.lock"):
        load_catalog(ws)
        meta, error = ws.read_meta(page, attempt)
        if error:
            raise DrafterError(error)
        existing = pending_requests(ws, meta)
        if existing:
            raise DrafterError("%s/%s already has open UI request #%s" % (page, attempt, existing[0]))
        build = read_build(ws, page, attempt) or {}
        warnings = (build.get("checks", {}).get("library") or {}).get("items", [])
        if not warnings:
            raise DrafterError("build this attempt first; it has no library warnings to submit")
        folder = ws.library_dir / "requests"
        folder.mkdir(exist_ok=True)
        number = 1 + max((int(p.stem) for p in folder.glob("*.md") if REQUEST_ID.fullmatch(p.stem)), default=0)
        request = "%04d" % number
        data = {"page": page, "attempt": attempt, "warnings": warnings}
        lines = ["# UI request #%s" % request, "", _record_line(data), "",
                 "- Draft: \x60%s/%s\x60" % (page, attempt), "- Opened: " + now_iso(),
                 "", "## Build warnings", ""]
        for warning in warnings:
            lines.append("- " + " · ".join(str(warning[k]) for k in ("kind", "selector", "detail") if warning.get(k)))
        lines.extend(["", "## Reason", "", reason.strip(), ""])
        path = _path(ws, request)
        write_text_atomic(path, "\n".join(lines))
        meta["status"] = "needs-ui"
        meta.setdefault("ui_requests", []).append(request)
        ws.write_meta(page, attempt, meta)
    return {"request": request, "path": str(path), "page": page, "attempt": attempt}


def answer_ui(ws, number, action, note, items):
    if action not in ACTIONS or not note.strip():
        raise DrafterError("answer requires an action and a nonempty note")
    with file_lock(ws.runtime_dir / "config.lock"):
        catalog = load_catalog(ws)
        path = _path(ws, number)
        text, data = _record(path)
        if data.get("answer"):
            raise DrafterError("UI request #%s already has an answer" % number)
        unknown = set(items) - {item["id"] for item in catalog["items"]}
        if unknown:
            raise DrafterError("unknown item IDs: %s" % ", ".join(sorted(unknown)))
        page, attempt = data["page"], data["attempt"]
        ws.require_attempt(page, attempt)
        meta, error = ws.read_meta(page, attempt)
        if error:
            raise DrafterError(error)
        if action == "exception":
            for warning in data["warnings"]:
                entry = {"check": "library", "reason": note.strip(), "request": number}
                entry.update({k: warning[k] for k in ("kind", "selector", "detail") if warning.get(k)})
                if entry not in meta.setdefault("exceptions", []):
                    meta["exceptions"].append(entry)
        meta["status"] = "pending"
        ws.write_meta(page, attempt, meta)
        answered = dict(data, answer=action)
        updated = text.replace(_record_line(data), _record_line(answered), 1).rstrip()
        write_text_atomic(path, "%s\n\n## Answer · %s\n\n- Action: %s%s\n\n%s\n"
                          % (updated, now_iso(), action, " (" + ", ".join(items) + ")" if items else "", note.strip()))
        log_entry(ws, catalog, "- request #%s (%s/%s): %s\n- why: %s" % (number, page, attempt, action, note.strip()))
    return {"request": number, "action": action, "path": str(path)}


def read_log(ws, since_last=False):
    load_catalog(ws)
    path = ws.library_dir / "UI_LOG.md"
    if not since_last:
        return path.read_text(encoding="utf-8")
    marker = ws.runtime_dir / "cursor-ui-log"
    with file_lock(ws.runtime_dir / "ui-log.lock"):
        data = path.read_bytes()
        try:
            offset = int(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            offset = 0
        if offset < 0 or offset > len(data):
            offset = 0
        text = data[offset:].decode("utf-8", errors="replace")
        write_text_atomic(marker, str(len(data)) + "\n")
    return text


def agent_prompt(ws, task, args):
    from .ids import parse_attempt
    from .ref_inputs import list_refs
    from .sheets import round_active
    catalog = load_catalog(ws)
    visual = ws.config.get("ui_visual_review", False)
    values = {"workspace": ws.root, "library_dir": ws.library_dir, "library_rev": catalog["rev"],
              "themes": ", ".join(catalog["themes"]), "default_theme": catalog["default_theme"],
              "width": ws.width, "height": ws.height, "drafter_py": DRAFTER_PY, "skill_root": SKILL_ROOT,
              "visual_review": ("You may view rendered drafts at round end to check them against the library."
                                if visual else ""),
              "visual_step": ("3. Compare the round's draft PNGs with the library sheets and record visual "
                              "inconsistencies in UI_LOG.md." if visual else "")}
    if task == "init":
        refs = list_refs(ws)
        values["sources"] = ("\n".join("- %s (ANALYSIS.md and facts.json when present)" % r["dir"] for r in refs)
                             or "No style references. Read the page briefs and workspace rules.")
    elif task == "answer":
        number = args[0]
        path = _path(ws, number)
        _, data = _record(path)
        values.update(request=number, request_file=path, attempt_dir=ws.require_attempt(data["page"], data["attempt"]),
                      round_active="yes" if round_active(ws) else "no")
    elif task == "apply":
        sheet, aid = args
        adir = ws.require_attempt(sheet, aid)
        if not ws.is_sheet(sheet):
            raise DrafterError("expected a library sheet")
        meta, _ = ws.read_meta(sheet, aid)
        values.update(sheet=sheet, attempt=aid, attempt_dir=adir, targets=", ".join(meta.get("targets", [])))
    elif task == "round-end":
        page = args[0]
        ws.require_page(page)
        attempts = ws.attempt_ids(page)
        if not attempts:
            raise DrafterError("page %s has no rounds" % page)
        round_no = max(parse_attempt(a).round for a in attempts)
        requests = [n for a in attempts if parse_attempt(a).round == round_no
                    for n in ws.read_meta(page, a)[0].get("ui_requests", [])]
        values.update(page=page, round=round_no, requests=", ".join("#" + n for n in requests) or "none")
    prompts = ASSETS / "prompts"
    return render_template(prompts / "ui-common.md", values) + "\n" + render_template(prompts / ("ui-" + task + ".md"), values)
