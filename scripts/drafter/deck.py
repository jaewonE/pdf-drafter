"""deck build: merge selected attempts in deck order (DESIGN §5)."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import List, Optional

from . import pdf
from . import render as rnd
from . import state as st_mod
from .build import build_attempt, is_stale, read_build
from .ids import attempt_sort_key
from .util import DrafterError, fix_mode, now_iso, replace, stamp, write_json_atomic
from .workspace import Workspace

LOSSLESS_NOTE = "lossless only since 3.0: --quality and --dpi are ignored"


def current_engine() -> str:
    """Engine name of the browser this machine renders with ('' when none is found)."""
    from .cdp import BrowserNotFound, find_browser
    try:
        return find_browser()[0]
    except BrowserNotFound:
        return ""


def engine_label(build: Optional[dict]) -> str:
    """Engine an attempt was built with: chrome / edge / chromium, or 'webkit' for builds before 3.0."""
    if not build:
        return ""
    return str(build.get("engine") or "webkit")


def engine_differs(build: Optional[dict], engine: str) -> bool:
    """True when a successful build came from another engine family than `engine`.

    Chrome, Edge and Chromium share Blink and are treated as one engine; WebKit builds (before 3.0)
    differ."""
    if not build or not build.get("ok"):
        return False
    return engine_label(build) == "webkit" and bool(engine)


def pick_deck(ws: Workspace, name: Optional[str]) -> str:
    decks = ws.decks
    if not decks:
        raise DrafterError("drafter.json has no decks")
    if name:
        if name not in decks:
            raise DrafterError("deck %r not found (decks: %s)" % (name, ", ".join(decks)))
        return name
    if len(decks) == 1:
        return next(iter(decks))
    if "main" in decks:
        return "main"
    raise DrafterError("several decks defined; name one: %s" % ", ".join(decks))


def latest_attempt(ws: Workspace, page: str) -> Optional[str]:
    """Newest attempt with a successful build (highest round, then slot order)."""
    best = None
    for a in sorted(ws.attempt_ids(page), key=attempt_sort_key):
        b = read_build(ws, page, a)
        if b and b.get("ok"):
            best = a
    return best


def deck_plan(ws: Workspace, name: Optional[str], allow_unselected: bool = False):
    """(deck name, [(page, attempt)], warnings). Raises exit 1 with data {missing} if pages lack a selection."""
    name = pick_deck(ws, name)
    deck = ws.decks[name]
    pages = list(deck.get("pages") or [])
    if not pages:
        raise DrafterError("deck %r has no pages (edit decks.%s.pages in drafter.json)" % (name, name))
    st = st_mod.load(ws.root)
    plan, missing, warnings = [], [], []
    for p in pages:
        ws.require_page(p)
        sel = st_mod.selected(st, p)
        if sel and not ws.attempt_dir(p, sel).is_dir():
            warnings.append("%s: selected attempt %s no longer exists" % (p, sel))
            sel = None
        if not sel:
            if allow_unselected:
                lat = latest_attempt(ws, p)
                if not lat:
                    missing.append(p)
                    continue
                warnings.append("%s: no selection, using latest built attempt %s" % (p, lat))
                sel = lat
            else:
                missing.append(p)
                continue
        plan.append((p, sel))
    if missing:
        if allow_unselected:
            msg = "pages without a selection or any successfully built attempt: %s" % ", ".join(missing)
        else:
            msg = "pages without a selection: %s (select them, or pass --allow-unselected)" % ", ".join(missing)
        raise DrafterError(msg, 1, {"missing": missing})
    return name, plan, warnings


def deck_build(ws: Workspace, name: Optional[str], compress: bool, copy_to: Optional[Path],
               allow_unselected: bool, rebuild_engine: bool = False, log=print) -> dict:
    name, plan, warnings = deck_plan(ws, name, allow_unselected)
    deck = ws.decks[name]
    rebuilt = []
    other_engine = []
    engine = current_engine()
    with rnd.session():
        for p, a in plan:
            b = read_build(ws, p, a)
            pdf_file = ws.attempt_dir(p, a) / "out" / "page.pdf"
            if engine_differs(b, engine) and pdf_file.is_file() and not rebuild_engine:
                # Built by an older engine: keep its PDF (a rebuild may change line breaks). DESIGN §14.3
                stale = is_stale(ws, p, a)
                other_engine.append({"page": p, "attempt": a, "engine": engine_label(b), "stale": stale})
                if stale:
                    warnings.append("%s/%s: sources changed after its %s build; its old PDF is used until it is "
                                    "rebuilt (--rebuild-engine)" % (p, a, engine_label(b)))
                continue
            if is_stale(ws, p, a) or (rebuild_engine and engine_differs(b, engine)):
                log("building %s/%s (%s) …" % (p, a, "other engine" if engine_differs(b, engine)
                                               else "missing or out of date"))
                r = build_attempt(ws, p, a)
                rebuilt.append("%s/%s" % (p, a))
                if not r["ok"]:
                    raise DrafterError("build failed for %s/%s: %s" % (p, a, ", ".join(r["errors"])), 1)
    if other_engine:
        warnings.append("built with another engine, used as is (rebuild with --rebuild-engine): %s"
                        % ", ".join("%s/%s (%s)" % (o["page"], o["attempt"], o["engine"]) for o in other_engine))
    ddir = ws.root / "decks" / name
    ddir.mkdir(parents=True, exist_ok=True)
    output = ddir / str(deck.get("output") or (name + ".pdf"))
    archived = None
    if output.exists():
        arch = ddir / "archive"
        arch.mkdir(exist_ok=True)
        archived = arch / ("%s_%s.pdf" % (name, stamp()))
        n = 2
        while archived.exists():
            archived = arch / ("%s_%s-%d.pdf" % (name, stamp(), n))
            n += 1
        replace(str(output), str(archived))
    fd, tmp = tempfile.mkstemp(prefix=".merge.", suffix=".pdf", dir=str(ddir))
    os.close(fd)
    fix_mode(tmp)
    try:
        title = str(deck.get("title") or ws.title or "") or None
        info = pdf.merge(Path(tmp), [ws.attempt_dir(p, a) / "out" / "page.pdf" for p, a in plan], title=title)
        if not info.get("ok"):
            raise DrafterError("merge failed: %s" % info.get("error"), 1)
        merged_bytes = info.get("bytes")
        comp = None
        if compress:
            fd2, tmp2 = tempfile.mkstemp(prefix=".compress.", suffix=".pdf", dir=str(ddir))
            os.close(fd2)
            try:
                cinfo = pdf.compress(Path(tmp), Path(tmp2), title=title)
                if not cinfo.get("ok"):
                    raise DrafterError("compress failed: %s" % cinfo.get("error"), 1)
                fix_mode(tmp2)
                replace(tmp2, str(output))
            finally:
                if os.path.exists(tmp2):
                    os.unlink(tmp2)
            comp = {"before_bytes": merged_bytes, "after_bytes": cinfo.get("bytes"), "lossless": True}
            info = cinfo
        else:
            replace(tmp, str(output))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    fonts = info.get("fonts") or []
    t3 = [f["name"] for f in fonts if (f.get("subtype") == "Type3" and not (f.get("type3_kind") == "vector"
                                                                           and f.get("to_unicode")))
          or not f.get("embedded")]
    if t3:
        warnings.append("merged PDF has Type 3 or non-embedded fonts: %s" % ", ".join(t3))
    if info.get("pages") != len(plan):
        warnings.append("merged PDF has %s pages, expected %d" % (info.get("pages"), len(plan)))
    copied = None
    if copy_to:
        copy_to = copy_to.expanduser().resolve()
        copy_to.mkdir(parents=True, exist_ok=True)
        copied = copy_to / output.name
        shutil.copy2(str(output), str(copied))
    outdated = []
    if ws.library_enabled:
        from .library import load_catalog
        cur_rev = load_catalog(ws)["rev"]
        for p, a in plan:
            meta, err = ws.read_meta(p, a)
            if not err and meta.get("library_rev") != cur_rev:
                outdated.append({"page": p, "attempt": a, "library_rev": meta.get("library_rev"),
                                 "current_rev": cur_rev})
    manifest = {"deck": name, "built_at": now_iso(), "output": output.name,
                "pages": [{"page": p, "attempt": a} for p, a in plan],
                "bytes": output.stat().st_size, "pdf_pages": info.get("pages"),
                "compressed": comp, "other_engine": other_engine, "warnings": warnings,
                "library_outdated": outdated}
    write_json_atomic(ddir / "deck.json", manifest)
    return {"deck": name, "output": str(output), "bytes": output.stat().st_size, "pages": manifest["pages"],
            "pdf_pages": info.get("pages"), "archived": str(archived) if archived else None,
            "compressed": comp, "copied_to": str(copied) if copied else None, "rebuilt": rebuilt,
            "other_engine": other_engine, "warnings": warnings, "library_outdated": outdated}
