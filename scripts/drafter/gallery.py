"""Gallery data (`_gallery/data.js`, DESIGN §7.1) and asset copy."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional

from . import TOOL_VERSION
from . import state as st_mod
from .brief import round_first_request
from .build import CHECK_ORDER, HD_PNG, contrast_text, read_build
from .ids import page_group, parse_attempt
from .util import ASSETS, DRAFTER_PY, now_iso, rel_posix, write_text_atomic
from .workspace import META_STATUSES, Workspace

REPORT_MAX = 200_000
CHECK_ITEMS_MAX = 5
GALLERY_ASSETS = ASSETS / "gallery"
SKIP_ASSET_DIRS = {"dev"}


def _rel(ws: Workspace, p: Path) -> str:
    return rel_posix(p, ws.gallery_dir)


def _file(ws: Workspace, p: Path) -> Optional[str]:
    return _rel(ws, p) if p.is_file() else None


def _item_text(item) -> str:
    """One finding of a check as a line, in the same field order as the build report."""
    if not isinstance(item, dict):
        return str(item)
    if "ratio" in item:
        return contrast_text(item)
    if "px" in item:
        parts = [item.get("selector"), "%spx" % item["px"], repr(item.get("text", ""))]
    else:
        parts = [item.get(k) for k in ("selector", "kind", "detail", "text")]
    parts = [str(x) for x in parts if x not in (None, "")]
    return " · ".join(parts) or json.dumps(item, ensure_ascii=False)


def failed_checks(build: dict) -> List[dict]:
    """The checks of build.json that did not pass (fail, warn, or accepted as info)."""
    checks = build.get("checks") if isinstance(build.get("checks"), dict) else {}
    names = [n for n in CHECK_ORDER if n in checks] + [n for n in checks if n not in CHECK_ORDER]
    out = []
    for name in names:
        c = checks[name]
        if not isinstance(c, dict) or c.get("status") in (None, "pass", "off"):
            continue
        items = c.get("items") or c.get("info") or []
        reference = (name == "contrast" and c["status"] == "info" and
                     (not items or c.get("message") or any(not i.get("accepted") for i in items)))
        out.append({"name": name, "status": c["status"], "reference": bool(reference),
                    "message": c.get("message") or "",
                    "items": [_item_text(i) for i in items[:CHECK_ITEMS_MAX]],
                    "more": max(0, len(items) - CHECK_ITEMS_MAX)})
    # a build.json that only lists names still gets one row per problem
    seen = {c["name"] for c in out}
    for key, status in (("errors", "fail"), ("warnings", "warn")):
        out += [{"name": n, "status": status, "message": "", "items": [], "more": 0}
                for n in build.get(key) or [] if n not in seen]
    return out


def attempt_entry(ws: Workspace, st: dict, page: str, aid: str, item_names: Optional[Dict[str, str]] = None) -> dict:
    pa = parse_attempt(aid)
    adir = ws.attempt_dir(page, aid)
    meta, err = ws.read_meta(page, aid)
    b = read_build(ws, page, aid)
    status = meta.get("status") if meta.get("status") in META_STATUSES else ("failed" if err else "pending")
    report = adir / "REPORT.md"
    prod = meta.get("producer") if isinstance(meta.get("producer"), dict) else {}
    entry = {
        "id": aid, "round": pa.round, "slot": pa.slot, "variant": pa.variant,
        "parent": meta.get("parent"), "refs": list(meta.get("refs") or []), "children": [],
        "title": meta.get("title") or "", "summary": meta.get("summary") or "",
        "producer": {"agent": prod.get("agent", ""), "model": prod.get("model", ""), "effort": prod.get("effort", "")},
        "created": meta.get("created") or "", "status": status,
        "theme": meta.get("theme"), "library_rev": meta.get("library_rev"),
        "assigned_producer": meta.get("assigned_producer"), "resolved_producer": meta.get("resolved_producer"),
        "ui_requests": meta.get("ui_requests", []), "targets": meta.get("targets", []),
        "build": None,
        "files": {
            "html": _file(ws, adir / "index.html"),
            "image": _file(ws, adir / "out" / "page.png"),
            "image_hd": _file(ws, adir / "out" / HD_PNG),
            "pdf": _file(ws, adir / "out" / "page.pdf"),
            "report": _file(ws, report),
        },
        "report_text": report.read_text(encoding="utf-8", errors="replace")[:REPORT_MAX] if report.is_file() else None,
        "feedback": [{"id": f["id"], "text": f.get("text", ""), "at": f.get("at", ""), "status": f.get("status", "open")}
                     for f in st["feedback"] if f.get("page") == page and f.get("attempt") == aid],
    }
    if item_names is not None:
        # An item that has left the catalog keeps its ID and has no name.
        ids = meta.get("sheet_items") if isinstance(meta.get("sheet_items"), list) else []
        entry["sheet_items"] = [{"id": i, "name": item_names.get(i, "")} for i in ids]
    if ws.library_enabled:
        entry["files"]["standalone"] = _file(ws, adir / "out" / "standalone.html")
    if err:
        entry["error"] = err
    if b:
        entry["build"] = {"ok": bool(b.get("ok")), "warnings": list(b.get("warnings") or []),
                          "errors": list(b.get("errors") or []), "checks": failed_checks(b),
                          "pdf_bytes": (b.get("pdf") or {}).get("bytes"), "built_at": b.get("built_at"),
                          # engine: chrome/edge/chromium, or webkit for builds before 3.0 (DESIGN §14.3)
                          "engine": str(b.get("engine") or "webkit"), "engine_version": b.get("engine_version") or "",
                          "os": b.get("os") or ""}
    return entry


def page_entry(ws: Workspace, st: dict, page: str, item_names: Optional[Dict[str, str]] = None) -> dict:
    attempts = [attempt_entry(ws, st, page, a, item_names) for a in ws.attempt_ids(page)]
    by_id = {a["id"]: a for a in attempts}
    for a in attempts:
        p = a.get("parent")
        if p in by_id:
            by_id[p]["children"].append(a["id"])
    sel = st_mod.selected(st, page)
    lineage: List[str] = []
    cur = sel if sel in by_id else None
    while cur and cur in by_id and cur not in lineage:
        lineage.append(cur)
        cur = by_id[cur].get("parent")
    lineage.reverse()
    rounds: Dict[int, List[dict]] = {}
    for a in attempts:
        rounds.setdefault(a["round"], []).append(a)
    brief = ws.page_dir(page) / "BRIEF.md"
    round_list = []
    for r in sorted(rounds):
        parents: List[str] = []
        for a in rounds[r]:
            p = a.get("parent")
            if p and p not in parents and (by_id.get(p, {}).get("round") != r):
                parents.append(p)
        round_list.append({"round": r, "parent_summary": ", ".join(parents) or None,
                           "first_request": round_first_request(brief, r), "attempts": rounds[r]})
    created = [a["created"] for a in attempts if a.get("created")]
    sel_info = st["selections"].get(page) or {}
    return {
        "id": page, "group": page_group(page), "title": ws.page_title(page),
        "brief": _file(ws, brief),
        "selected": sel if sel in by_id else None,
        "selection_note": sel_info.get("note") or None,
        "lineage": lineage,
        "superseded": list(st["superseded"].get(page) or []),
        "open_feedback": len(st_mod.open_feedback(st, page)),
        "latest": max(created) if created else None,
        "rounds": round_list,
    }


def build_data(ws: Workspace, mode: str = "static") -> dict:
    from .library import effective_default_theme, load_catalog
    from .ref_inputs import list_refs
    from .settings import get_settings
    st = st_mod.load(ws.root)
    catalog = load_catalog(ws) if ws.library_enabled else {}
    item_names = {item["id"]: item["name"] for item in catalog.get("items", [])}
    item_names.update((theme, theme) for theme in catalog.get("themes", []))
    decks = []
    for name, d in ws.decks.items():
        out = ws.root / "decks" / name / str(d.get("output") or (name + ".pdf"))
        decks.append({"name": name, "title": d.get("title") or name, "pages": list(d.get("pages") or []),
                      "output": d.get("output"), "latest": _file(ws, out)})
    return {
        "tool_version": TOOL_VERSION,
        "generated": now_iso(),
        "workspace": {"title": ws.title, "root": str(ws.root), "size": {"width": ws.width, "height": ws.height},
                      "lang": ws.lang, "groups": ws.groups, "gallery_mode": ws.gallery_mode},
        "skill": {"drafter_py": DRAFTER_PY.as_posix(), "python": Path(sys.executable).as_posix()},
        "mode": mode,
        "decks": decks,
        "pages": [page_entry(ws, st, p) for p in ws.page_ids(include_excluded=False)],
        "sheets": [page_entry(ws, st, p, item_names) for p in ws.sheet_ids() if p not in ws.exclude],
        "library": {"rev": catalog["rev"], "themes": list(catalog["themes"]),
                    "default_theme": effective_default_theme(ws, catalog)} if catalog else None,
        "shared": shared_data(ws, catalog),
        "settings": get_settings(ws, catalog),
        "references": [{"name": ref["name"], "format": ref["format"], "status": ref["status"]}
                       for ref in list_refs(ws)],
    }


def shared_data(ws: Workspace, catalog: dict) -> Optional[dict]:
    """The shared-library part of the gallery data (d4.0). None for a local library."""
    from . import shared
    from .util import drafter_command
    if not (ws.is_pinned or ws.is_library):
        return None
    out = {"kind": "pinned" if ws.is_pinned else "library", "name": shared.library_name(ws),
           "release": None, "latest": None, "newer": None, "update_command": None, "previews": [],
           "usage": [], "usage_items": [], "record_usage": ws.record_usage}
    if ws.is_pinned:
        out["release"] = ws.library_source["release"]
        try:
            manifest = shared.read_manifest(ws.library_dir)
        except Exception:  # noqa: BLE001 - a damaged copy shows no previews; `lib check` explains
            manifest = {}
        for pv in manifest.get("previews") or []:
            png = ws.library_dir / str(pv.get("png") or "")
            if png.is_file():
                out["previews"].append({"sheet": pv.get("sheet"), "group": pv.get("group"), "title": pv.get("title"),
                                        "items": pv.get("items") or [], "image": _rel(ws, png)})
        out["newer"] = shared.newer_release(ws)
        root = shared.libraries_dir() / out["name"]
        out["latest"] = shared.latest_release(root) if root.is_dir() else None
        if out["newer"]:
            out["update_command"] = "%s --workspace \"%s\" lib update" % (drafter_command(), ws.root.as_posix())
    else:
        out["latest"] = shared.latest_release(ws.root)
        out["editing"] = shared.read_edit_mark(ws)
        for rec in shared.read_usage(ws.root):
            d = ws.root / "usage" / rec["id"]
            if not (d / "page.png").is_file():
                continue
            item = dict(rec)
            item["image"] = _rel(ws, d / "page.png")
            item["html"] = _file(ws, d / "index.html")
            out["usage"].append(item)
        out["usage"].reverse()
    out["usage_items"] = [{"id": i["id"], "name": i["name"], "kind": i["kind"]} for i in catalog.get("items", [])
                          if i.get("kind") in ("component", "template")]
    return out


def data_js(data: dict) -> str:
    body = json.dumps(data, ensure_ascii=False, indent=1).replace("</", "<\\/")
    return "window.DRAFTER = %s;\n" % body


def copy_assets(ws: Workspace) -> bool:
    """Copy assets/gallery/* (except dev/) into _gallery/. Returns False if the gallery UI is missing."""
    gd = ws.gallery_dir
    gd.mkdir(exist_ok=True)
    if not GALLERY_ASSETS.is_dir():
        return False
    for src in GALLERY_ASSETS.iterdir():
        if src.name in SKIP_ASSET_DIRS or src.name.startswith("."):
            continue
        dst = gd / src.name
        if src.is_dir():
            if dst.exists():
                shutil.rmtree(str(dst))
            shutil.copytree(str(src), str(dst))
        else:
            shutil.copy2(str(src), str(dst))
    return (gd / "index.html").is_file()


def write_gallery(ws: Workspace) -> dict:
    has_ui = copy_assets(ws)
    data = build_data(ws)
    write_text_atomic(ws.gallery_dir / "data.js", data_js(data))
    n = sum(len(r["attempts"]) for p in data["pages"] for r in p["rounds"])
    return {"index": str(ws.gallery_dir / "index.html"), "data": str(ws.gallery_dir / "data.js"),
            "pages": len(data["pages"]), "attempts": n, "ui": has_ui}


def refresh_quiet(ws: Workspace) -> Optional[str]:
    """Refresh the gallery after a state change; return a warning instead of raising."""
    try:
        write_gallery(ws)
        return None
    except Exception as e:  # gallery refresh must never break the main command
        return "gallery refresh failed: %s" % e
