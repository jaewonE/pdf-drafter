"""deck build: merge selected attempts in deck order (DESIGN §5)."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import List, Optional

from . import render as rnd
from . import state as st_mod
from .build import build_attempt, is_stale, read_build
from .ids import attempt_sort_key
from .util import DrafterError, fix_mode, now_iso, stamp, write_json_atomic
from .workspace import Workspace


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
               allow_unselected: bool, quality: float = 0.7, dpi: int = 144, log=print) -> dict:
    name, plan, warnings = deck_plan(ws, name, allow_unselected)
    deck = ws.decks[name]
    rebuilt = []
    for p, a in plan:
        if is_stale(ws, p, a):
            log("building %s/%s (missing or out of date) …" % (p, a))
            r = build_attempt(ws, p, a)
            rebuilt.append("%s/%s" % (p, a))
            if not r["ok"]:
                raise DrafterError("build failed for %s/%s: %s" % (p, a, ", ".join(r["errors"])), 1)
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
        shutil.move(str(output), str(archived))
    fd, tmp = tempfile.mkstemp(prefix=".merge.", suffix=".pdf", dir=str(ddir))
    os.close(fd)
    fix_mode(tmp)
    try:
        info = rnd.merge(Path(tmp), [ws.attempt_dir(p, a) / "out" / "page.pdf" for p, a in plan])
        if not info.get("ok"):
            raise DrafterError("merge failed: %s" % info.get("error"), 1)
        merged_bytes = info.get("bytes")
        comp = None
        if compress:
            cinfo = rnd.compress(Path(tmp), output, quality=quality, dpi=dpi)
            if not cinfo.get("ok"):
                raise DrafterError("compress failed: %s" % cinfo.get("error"), 1)
            comp = {"before_bytes": merged_bytes, "after_bytes": cinfo.get("bytes"), "quality": quality, "dpi": dpi}
            info = cinfo
        else:
            os.replace(tmp, str(output))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    fonts = info.get("fonts") or []
    t3 = [f["name"] for f in fonts if f.get("subtype") == "Type3" or not f.get("embedded")]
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
    manifest = {"deck": name, "built_at": now_iso(), "output": output.name,
                "pages": [{"page": p, "attempt": a} for p, a in plan],
                "bytes": output.stat().st_size, "pdf_pages": info.get("pages"),
                "compressed": comp, "warnings": warnings}
    write_json_atomic(ddir / "deck.json", manifest)
    return {"deck": name, "output": str(output), "bytes": output.stat().st_size, "pages": manifest["pages"],
            "pdf_pages": info.get("pages"), "archived": str(archived) if archived else None,
            "compressed": comp, "copied_to": str(copied) if copied else None, "rebuilt": rebuilt,
            "warnings": warnings}
