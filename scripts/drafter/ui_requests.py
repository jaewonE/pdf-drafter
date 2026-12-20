"""UI verdicts, request queue/wait, round-end tracking and UI agent prompts."""
from __future__ import annotations

import json
from pathlib import Path
import re
import time
from typing import List, Optional, Tuple

from . import roster
from .brief import render_template, render_text
from .ids import parse_attempt
from .library import effective_default_theme, load_catalog, log_entry
from .util import (ASSETS, DRAFTER_PY, EXIT_TIMEOUT, EXIT_USAGE, SKILL_ROOT, DrafterError,
                   file_lock, now_iso, read_json, write_json_atomic, write_text_atomic)

REQUEST_ID = re.compile(r"\d{4,}")
RECORD = "<!-- drafter-request "
ACTIONS = ("use", "generalize", "define", "exception")
LOG_READERS = ("orchestrator", "ui")
NOTHING_TO_DO_MSG = "nothing to do: no UI requests, deferred changes or library changes since the last round end"


def normalize_request_id(raw) -> str:
    """Accept 7 or 0007 (any positive integer) and return the canonical 4+-digit ID."""
    s = str(raw).strip() if raw is not None else ""
    if not re.fullmatch(r"\d+", s):
        raise DrafterError("UI request ID must be a positive integer (got %r)" % (raw,), EXIT_USAGE)
    n = int(s)
    if n <= 0:
        raise DrafterError("UI request ID must be a positive integer (got %r)" % (raw,), EXIT_USAGE)
    return "%04d" % n


def _path(ws, request) -> Path:
    canonical = normalize_request_id(request)
    return ws.requests_dir / (canonical + ".md")


def _record(path: Path) -> Tuple[str, dict]:
    if not path.is_file():
        raise DrafterError("UI request #%s does not exist" % path.stem, EXIT_USAGE)
    text = path.read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith(RECORD) and line.endswith(" -->"):
            return text, json.loads(line[len(RECORD):-4])
    raise DrafterError("invalid UI request #%s" % path.stem, EXIT_USAGE)


def _record_line(data: dict) -> str:
    return RECORD + json.dumps(data, ensure_ascii=False).replace(">", r"\u003e") + " -->"


def _request_files(ws) -> List[Path]:
    folder = ws.requests_dir
    if not folder.is_dir():
        return []
    files = [p for p in folder.glob("*.md") if REQUEST_ID.fullmatch(p.stem)]
    files.sort(key=lambda p: int(p.stem))
    return files


def _reason_first_line(text: str) -> str:
    in_reason = False
    for line in text.splitlines():
        if line.strip() == "## Reason":
            in_reason = True
            continue
        if in_reason:
            if line.startswith("## "):
                break
            if line.strip():
                return line.strip()
    return ""


def _answer_section(text: str) -> str:
    idx = text.find("\n## Answer")
    if idx >= 0:
        return text[idx + 1:].strip()
    if text.startswith("## Answer"):
        return text.strip()
    return ""


def pending_requests(ws, meta: dict) -> List[str]:
    out = []
    for n in meta.get("ui_requests", []):
        try:
            p = _path(ws, n)
        except DrafterError:
            continue
        if p.is_file() and not _record(p)[1].get("answer"):
            out.append(n)
    return out


def count_open(ws, page: Optional[str] = None) -> int:
    if not ws.library_enabled:
        return 0
    count = 0
    for path in _request_files(ws):
        _, record = _record(path)
        if not record.get("answer") and (page is None or record["page"] == page):
            count += 1
    return count


def queue_ui(ws) -> List[dict]:
    """Unanswered requests in ascending numeric order."""
    load_catalog(ws)
    items = []
    for path in _request_files(ws):
        text, record = _record(path)
        if record.get("answer"):
            continue
        items.append({
            "request": path.stem,
            "page": record["page"],
            "attempt": record["attempt"],
            "reply_to": record.get("reply_to") or None,
            "reason": _reason_first_line(text),
            "path": str(path),
        })
    return items


def request_ui(ws, page: str, attempt: str, reason: str, reply_to: Optional[str] = None) -> dict:
    from .build import read_build
    ws.require_attempt(page, attempt)
    if not reason.strip():
        raise DrafterError("request reason is required", EXIT_USAGE)
    reply_clean = (reply_to or "").strip() or None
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
        folder = ws.requests_dir
        folder.mkdir(parents=True, exist_ok=True)
        number = 1 + max((int(p.stem) for p in folder.glob("*.md") if REQUEST_ID.fullmatch(p.stem)), default=0)
        request = "%04d" % number
        data = {"page": page, "attempt": attempt, "warnings": warnings}
        if reply_clean:
            data["reply_to"] = reply_clean
        lines = [
            "# UI request #%s" % request, "", _record_line(data), "",
            "- Draft: `%s/%s`" % (page, attempt),
            "- Opened: " + now_iso(),
            "- Reply-to: " + (reply_clean or "(none)"),
            "", "## Build warnings", "",
        ]
        for warning in warnings:
            lines.append("- " + " · ".join(str(warning[k]) for k in ("kind", "selector", "detail") if warning.get(k)))
        lines.extend(["", "## Reason", "", reason.strip(), ""])
        path = _path(ws, request)
        write_text_atomic(path, "\n".join(lines))
        meta["status"] = "needs-ui"
        meta.setdefault("ui_requests", []).append(request)
        ws.write_meta(page, attempt, meta)
    return {"request": request, "path": str(path), "page": page, "attempt": attempt, "reply_to": reply_clean}


def answer_ui(ws, number, action: str, note: str, items: List[str]) -> dict:
    req = normalize_request_id(number)
    if action not in ACTIONS or not note.strip():
        raise DrafterError("answer requires an action and a nonempty note", EXIT_USAGE)
    with file_lock(ws.runtime_dir / "config.lock"):
        catalog = load_catalog(ws)
        path = _path(ws, req)
        text, data = _record(path)
        if data.get("answer"):
            raise DrafterError("UI request #%s already has an answer" % req)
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
                entry = {"check": "library", "reason": note.strip(), "request": req}
                entry.update({k: warning[k] for k in ("kind", "selector", "detail") if warning.get(k)})
                if entry not in meta.setdefault("exceptions", []):
                    meta["exceptions"].append(entry)
        meta["status"] = "pending"
        ws.write_meta(page, attempt, meta)
        answered_at = now_iso()
        answered = dict(data, answer=action, answered_at=answered_at)
        updated = text.replace(_record_line(data), _record_line(answered), 1).rstrip()
        write_text_atomic(path, "%s\n\n## Answer · %s\n\n- Action: %s%s\n\n%s\n"
                          % (updated, answered_at, action, " (" + ", ".join(items) + ")" if items else "", note.strip()))
        log_entry(ws, catalog, "- request #%s (%s/%s): %s\n- why: %s" % (req, page, attempt, action, note.strip()))
    reply_msg = "UI request #%s answered: %s" % (req, action)
    reply_to = data.get("reply_to") or None
    if reply_to:
        reply_cmd = roster.reply_line(ws, reply_to, reply_msg)
    else:
        orch = roster.get_role(ws, "orchestrator")
        reply_to = orch["address"] if orch else None
        reply_cmd = roster.contact_line(ws, "orchestrator", reply_msg)
    return {
        "request": req,
        "action": action,
        "path": str(path),
        "reply_to": reply_to,
        "reply": reply_cmd,
    }


def wait_ui(ws, number, timeout: float = 600.0, interval: float = 2.0) -> dict:
    """Wait until request #N has an answer, then return it; exit 3 on timeout."""
    load_catalog(ws)
    req = normalize_request_id(number)
    if timeout < 0:
        raise DrafterError("--timeout must be >= 0", EXIT_USAGE)
    if interval <= 0:
        raise DrafterError("--interval must be > 0", EXIT_USAGE)
    path = _path(ws, req)
    if not path.is_file():
        raise DrafterError("UI request #%s does not exist" % req, EXIT_USAGE)
    deadline = time.monotonic() + timeout
    while True:
        text, data = _record(path)
        if data.get("answer"):
            return {
                "request": req,
                "action": data["answer"],
                "answer": _answer_section(text),
                "path": str(path),
            }
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            t_label = "%d" % int(timeout) if timeout == int(timeout) else "%g" % timeout
            raise DrafterError("UI request #%s unanswered after %ss" % (req, t_label), EXIT_TIMEOUT)
        time.sleep(min(interval, remaining))


def read_log(ws, since_last: bool = False, reader: str = "orchestrator") -> str:
    if reader not in LOG_READERS:
        raise DrafterError("unknown log reader %r; choose from %s" % (reader, ", ".join(LOG_READERS)), EXIT_USAGE)
    load_catalog(ws)
    path = ws.ui_log_path
    if not path.is_file():
        return ""
    if not since_last:
        return path.read_text(encoding="utf-8")
    # Keep the existing cursor filename for orchestrator (backward compatible).
    marker_name = "cursor-ui-log" if reader == "orchestrator" else "cursor-ui-log-" + reader
    marker = ws.runtime_dir / marker_name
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


# ---------- round-end state (.drafter/ui_state.json) ----------

def _ui_state_path(ws) -> Path:
    return ws.runtime_dir / "ui_state.json"


def _load_ui_state(ws) -> dict:
    data = read_json(_ui_state_path(ws), default={})
    return data if isinstance(data, dict) else {}


def round_closed(ws) -> dict:
    """Record the current library state as the last round end in .drafter/ui_state.json."""
    catalog = load_catalog(ws)
    with file_lock(ws.runtime_dir / "ui-state.lock"):
        files = _request_files(ws)
        last_req = max((int(p.stem) for p in files), default=0)
        closed_answered = []
        for p in files:
            _, rec = _record(p)
            if rec.get("answer"):
                closed_answered.append(p.stem)
        log_path = ws.ui_log_path
        log_offset = log_path.stat().st_size if log_path.is_file() else 0
        state = _load_ui_state(ws)
        state["last_round_end"] = {
            "at": now_iso(),
            "last_request": last_req,
            "rev": catalog["rev"],
            "log_offset": log_offset,
            "closed_answered": closed_answered,
        }
        write_json_atomic(_ui_state_path(ws), state)
    return state["last_round_end"]


def _round_end_summary(ws, catalog: dict) -> dict:
    state = _load_ui_state(ws)
    last = state.get("last_round_end")
    last_at = last.get("at") if isinstance(last, dict) else None
    last_req = int(last.get("last_request", 0)) if isinstance(last, dict) else 0
    last_rev = last.get("rev") if isinstance(last, dict) else None
    log_offset = int(last.get("log_offset", 0)) if isinstance(last, dict) else 0
    closed_answered = set(last.get("closed_answered", [])) if isinstance(last, dict) else set()

    answered_reqs: List[str] = []
    req_pages: List[str] = []
    for p in _request_files(ws):
        _, rec = _record(p)
        if not rec.get("answer"):
            continue
        if p.stem in closed_answered:
            continue
        is_new = (last is None) or (int(p.stem) > last_req) or ((rec.get("answered_at") or "") >= (last_at or ""))
        if is_new:
            answered_reqs.append(p.stem)
            if rec.get("page") and rec["page"] not in req_pages:
                req_pages.append(rec["page"])

    log_path = ws.ui_log_path
    log_bytes = log_path.read_bytes() if log_path.is_file() else b""
    if log_offset < 0 or log_offset > len(log_bytes):
        log_offset = 0
    new_log = log_bytes[log_offset:].decode("utf-8", errors="replace")
    has_deferred = bool(re.search(r"\bdeferred\b", new_log, re.I))

    if last_rev is not None:
        rev_changed = catalog["rev"] != last_rev
    else:
        history = ws.library_dir / ".history"
        rev_changed = history.is_dir() and any(history.iterdir())

    pages: List[str] = []
    for page in ws.page_ids():
        has_recent = False
        for aid in ws.attempt_ids(page):
            if parse_attempt(aid).round <= 0:
                continue
            meta, _ = ws.read_meta(page, aid)
            created = meta.get("created") or ""
            if last_at is None or created >= last_at:
                has_recent = True
                break
        if has_recent or page in req_pages:
            pages.append(page)
    for page in req_pages:
        if page not in pages:
            pages.append(page)

    nothing = not answered_reqs and not has_deferred and not rev_changed
    return {
        "nothing_to_do": nothing,
        "requests": answered_reqs,
        "has_deferred": has_deferred,
        "rev_changed": rev_changed,
        "pages": pages,
    }


def _check_out_path(ws, out: Optional[str]) -> Optional[Path]:
    if not out:
        return None
    target = Path(out).expanduser().resolve()
    lib_root = ws.library_dir.resolve()
    if target == lib_root or target.is_relative_to(lib_root):
        raise DrafterError("library/ is written only by the UI agent; use .drafter/prompts/", EXIT_USAGE)
    return target


def _shared_block(ws, values: dict) -> str:
    """`{{shared_block}}` of ui-common.md: empty for a local library (DESIGN §18)."""
    if not (ws.is_pinned or ws.is_library):
        return ""
    from . import shared
    name = shared.library_name(ws)
    root = shared.library_root(name) if ws.is_pinned else ws.root
    latest = shared.latest_release(root) if root.is_dir() else None
    extra = {"library_name": name, "library_workspace": root,
             "pinned_release": ws.library_source["release"] if ws.is_pinned else "none",
             "latest_release": latest or "none",
             "editor": ws.root.as_posix() if ws.is_pinned else "direct",
             "project": ws.root, "project_log": ws.ui_log_path}
    path = ASSETS / "prompts" / ("ui-shared-project.md" if ws.is_pinned else "ui-shared-library.md")
    return render_template(path, dict(values, **extra)).strip("\n")


def agent_prompt(ws, task: str, args: List[str], with_common: bool = False, out: Optional[str] = None) -> dict:
    """Render a UI agent prompt. Returns {prompt, nothing_to_do?, note?, out?}."""
    from .ref_inputs import list_refs
    from .sheets import round_active
    out_path = _check_out_path(ws, out)
    catalog = load_catalog(ws)
    origin = ws.library_dir
    copy_catalog = catalog  # this project's own copy: round-end compares against it
    if ws.is_pinned:  # library/ prompts speak about the original (DESIGN §18)
        from . import shared
        origin_ws = shared.library_root(ws.library_source["name"])
        if (origin_ws / "library" / "library.json").is_file():
            origin = origin_ws / "library"
            try:
                catalog = read_json(origin / "library.json")
            except (OSError, ValueError):
                pass
    visual = ws.config.get("ui_visual_review", False)
    values = {
        "workspace": ws.root,
        "library_dir": origin,
        "library_rev": catalog["rev"],
        "themes": ", ".join(catalog["themes"]),
        "default_theme": effective_default_theme(ws, copy_catalog) if ws.is_pinned else catalog["default_theme"],
        "width": ws.width,
        "height": ws.height,
        "drafter_py": DRAFTER_PY,
        "skill_root": SKILL_ROOT,
        "visual_review": ("You may view rendered drafts at round end to check them against the library."
                          if visual else ""),
        "visual_step": ("3. Compare the round's draft PNGs with the library sheets and record visual "
                        "inconsistencies in UI_LOG.md." if visual else ""),
    }
    values["shared_block"] = _shared_block(ws, values)
    note = None
    if task == "session":
        values["contact_hint"] = roster.contact_hint(ws)
        values["orchestrator_contact"] = roster.orchestrator_contact(ws)
    elif task == "init":
        refs = list_refs(ws)
        values["sources"] = ("\n".join("- %s (ANALYSIS.md and facts.json when present)" % r["dir"] for r in refs)
                             or "No style references. Read the page briefs and workspace rules.")
    elif task == "answer":
        req = normalize_request_id(args[0])
        path = _path(ws, req)
        _, data = _record(path)
        reply_to = data.get("reply_to") or None
        if not reply_to:
            orch = roster.get_role(ws, "orchestrator")
            reply_to = orch["address"] if orch else "the orchestrator"
        values.update(
            request=req,
            request_file=path,
            reply_to=reply_to,
            attempt_dir=ws.require_attempt(data["page"], data["attempt"]),
            round_active="yes" if round_active(ws) else "no",
        )
    elif task == "apply":
        sheet, aid = args
        adir = ws.require_attempt(sheet, aid)
        if not ws.is_sheet(sheet):
            raise DrafterError("expected a library sheet")
        meta, _ = ws.read_meta(sheet, aid)
        values.update(sheet=sheet, attempt=aid, attempt_dir=adir, targets=", ".join(meta.get("targets", [])))
    elif task == "round-end":
        if args:
            note = "page argument %r is ignored; round-end now covers all pages since the last round close" % args[0]
        summary = _round_end_summary(ws, copy_catalog)
        if summary["nothing_to_do"]:
            res = {"prompt": "", "nothing_to_do": True, "message": NOTHING_TO_DO_MSG}
            if note:
                res["note"] = note
            return res
        values.update(
            pages=", ".join(summary["pages"]) or "all pages",
            requests=", ".join("#" + n for n in summary["requests"]) or "none",
        )
    else:
        raise DrafterError("unknown lib prompt task %r" % task, EXIT_USAGE)

    prompts = ASSETS / "prompts"
    body = render_template(prompts / ("ui-" + task + ".md"), values)
    if task == "session" or with_common:
        common = (prompts / "ui-common.md").read_text(encoding="utf-8")
        if not values["shared_block"]:  # no empty line where the block would have been
            common = re.sub(r"^[ \t]*\{\{shared_block\}\}[ \t]*\n", "", common, flags=re.M)
        text = render_text(common, values) + "\n" + body
    else:
        text = body
    res = {"prompt": text}
    if task == "round-end":
        res["nothing_to_do"] = False
    if note:
        res["note"] = note
    if out_path is not None:
        write_text_atomic(out_path, text)
        res["out"] = str(out_path)
    return res
