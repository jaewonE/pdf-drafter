"""State-changing actions shared by the CLI and `serve`: select, unselect, feedback."""
from __future__ import annotations

from typing import Optional

from . import state as st_mod
from .build import read_build
from .gallery import refresh_quiet
from .ids import parse_attempt
from .util import DrafterError
from .workspace import Workspace


def do_select(ws: Workspace, page: str, attempt: str, note: Optional[str]) -> dict:
    ws.require_attempt(page, attempt)
    warnings = []
    b = read_build(ws, page, attempt)
    if not b:
        warnings.append("%s/%s has not been built yet" % (page, attempt))
    elif not b.get("ok"):
        warnings.append("%s/%s last build failed (%s)" % (page, attempt, ", ".join(b.get("errors") or [])))
    with st_mod.edit(ws.root) as st:
        prev = st_mod.select(st, page, attempt, note)
    from .library import library_outdated
    outdated = library_outdated(ws, pages=[page])
    if ws.is_pinned:
        from .shared import record_selected_usage
        warnings += record_selected_usage(ws, page, attempt)
    w = refresh_quiet(ws)
    if w:
        warnings.append(w)
    return {"page": page, "attempt": attempt, "note": note or "", "superseded": prev,
            "warnings": warnings, "library_outdated": outdated}


def do_unselect(ws: Workspace, page: str) -> dict:
    ws.require_page(page)
    with st_mod.edit(ws.root) as st:
        prev = st_mod.unselect(st, page)
    if prev is None:
        raise DrafterError("page %s has no selection" % page)
    w = refresh_quiet(ws)
    return {"page": page, "unselected": prev, "warnings": [w] if w else []}


def do_feedback_add(ws: Workspace, page: str, attempt: str, text: str) -> dict:
    if not parse_attempt(attempt):
        raise DrafterError("invalid attempt ID %r" % attempt)
    ws.require_attempt(page, attempt)
    if not text or not text.strip():
        raise DrafterError("feedback text is empty")
    with st_mod.edit(ws.root) as st:
        item = st_mod.add_feedback(st, page, attempt, text.strip())
    w = refresh_quiet(ws)
    return {"feedback": item, "warnings": [w] if w else []}


def do_feedback_dismiss(ws: Workspace, fid: str) -> dict:
    with st_mod.edit(ws.root) as st:
        f = st_mod.find_feedback(st, fid)
        if f.get("status") != "open":
            raise DrafterError("feedback %s is already %s" % (fid, f.get("status")))
        f["status"] = "dismissed"
        item = dict(f)
    w = refresh_quiet(ws)
    return {"feedback": item, "warnings": [w] if w else []}
