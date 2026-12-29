"""build: render, inspect, rasterize, judge (DESIGN §6)."""
from __future__ import annotations

import contextlib
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from . import TOOL_VERSION
from . import render as rnd
from .util import CHECK_JS, DrafterError, file_lock, human_bytes, now_iso, read_json, rel_posix
from .util import write_json_atomic, write_text_atomic
from .workspace import Workspace, validate_meta

EXTERNAL_RE = re.compile(r"^\s*(?:(?:https?|wss?):)?//", re.I)
CSS_URL_RE = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.I | re.S)
CSS_IMPORT_RE = re.compile(r"@import\s+(?:url\(\s*)?['\"]?([^'\")\s;]+)", re.I)
CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)

HD_PNG = "page@2x.png"  # 2x raster for the viewer, present mode and exports (DESIGN §12.5)

CHECK_ORDER = ["meta", "render", "overflow", "single_page", "min_font_px", "contrast", "word_break",
               "type3_fonts", "external_requests",
               "blur_effects", "text_layer", "library", "standalone"]


# ---------- static external URL scan ----------

def _is_external(url: str) -> bool:
    u = (url or "").strip()
    return bool(u) and bool(EXTERNAL_RE.match(u))


def scan_css(text: str, origin: str, found: List[dict], css_path: Optional[Path] = None,
             local_css: Optional[List[Path]] = None) -> None:
    text = CSS_COMMENT_RE.sub("", text)
    for m in CSS_URL_RE.finditer(text):
        u = m.group(2).strip()
        if u.lower().startswith("data:"):
            continue
        if _is_external(u):
            found.append({"where": origin, "url": u})
    for m in CSS_IMPORT_RE.finditer(text):
        u = m.group(1)
        if _is_external(u):
            found.append({"where": origin + " @import", "url": u})
        elif css_path is not None and local_css is not None and not u.lower().startswith("data:"):
            local_css.append((css_path.parent / u.split("?")[0].split("#")[0]).resolve())


class _HtmlScan(HTMLParser):
    URL_ATTRS = {"src", "poster", "data", "xlink:href", "background", "action", "formaction", "manifest"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: List[dict] = []
        self.stylesheets: List[str] = []
        self._in_style = False
        self._style_buf: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        tag = tag.lower()
        where = "<%s>" % tag
        for k, v in a.items():
            if k in self.URL_ATTRS and _is_external(v):
                self.found.append({"where": "%s %s" % (where, k), "url": v.strip()})
            elif k == "srcset":
                for part in v.split(","):
                    u = part.strip().split(" ")[0]
                    if _is_external(u):
                        self.found.append({"where": where + " srcset", "url": u})
            elif k == "href" and tag in ("link", "image", "use", "script", "base", "feimage"):
                if _is_external(v):
                    self.found.append({"where": where + " href", "url": v.strip()})
            elif k == "style":
                scan_css(v, where + " style", self.found)
        if tag == "link" and "stylesheet" in a.get("rel", "").lower() and a.get("href"):
            if not _is_external(a["href"]):
                self.stylesheets.append(a["href"])
        if tag == "style":
            self._in_style = True
            self._style_buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "style" and self._in_style:
            self._in_style = False
            scan_css("".join(self._style_buf), "<style>", self.found)

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self._style_buf.append(data)


def static_scan(attempt_dir: Path, root: Path) -> List[dict]:
    """External URL references in index.html, linked local CSS (recursively) and CSS in the attempt."""
    html = attempt_dir / "index.html"
    p = _HtmlScan()
    p.feed(html.read_text(encoding="utf-8", errors="replace"))
    p.close()
    found = list(p.found)
    queue: List[Path] = []
    for href in p.stylesheets:
        if href.lower().startswith("data:"):
            continue
        queue.append((attempt_dir / href.split("?")[0].split("#")[0]).resolve())
    queue += sorted(attempt_dir.rglob("*.css"))
    seen: Set[Path] = set()
    while queue:
        css = queue.pop(0).resolve()
        if css in seen or not css.is_file():
            continue
        seen.add(css)
        try:
            rel = css.relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = str(css)
        if "/out/" in "/" + rel:
            continue
        scan_css(css.read_text(encoding="utf-8", errors="replace"), rel, found, css, queue)
    # de-duplicate
    out, keys = [], set()
    for f in found:
        k = (f["where"], f["url"])
        if k not in keys:
            keys.add(k)
            out.append(f)
    return out


# ---------- judgement ----------

def _excepted(exceptions: List[dict], check: str, items: List[dict]) -> Tuple[bool, List[dict]]:
    """(whole check excepted?, items not covered by an exception)."""
    exc = [e for e in exceptions if e.get("check") == check]
    if not exc:
        return False, items
    if any(not e.get("selector") for e in exc):
        return True, []
    rest = []
    for it in items:
        sel = str(it.get("selector", ""))
        if not any(str(e["selector"]) in sel for e in exc):
            rest.append(it)
    return False, rest


def _text_check(name: str, level: str, findings: List[dict], exceptions: List[dict]) -> dict:
    if level == "off":
        return {"status": "off", "items": []}
    items, info = [], []
    for item in findings:
        if _excepted(exceptions, name, [item])[1]:
            items.append(item)
        else:
            info.append(dict(item, accepted=True))
    status = "info" if info else "pass"
    if items:
        status = "fail" if level == "error" else "warn"
    return {"status": status, "items": items, "info": info}


def _contrast_check(level: str, render_res: dict, exceptions: List[dict]) -> dict:
    data = render_res.get("contrast") or {}
    result = _text_check("contrast", level, data.get("items", []), exceptions)
    if level == "off":
        return result
    result.update(checked=data.get("checked", 0), unverified=data.get("unverified", 0))
    if render_res.get("contrast_error"):
        result["measurement_failed"] = True
        result["message"] = "Contrast measurement failed: " + render_res["contrast_error"]
    elif result["unverified"]:
        result["message"] = "%d text(s) could not be verified" % result["unverified"]
    if result.get("message") and not result["items"]:
        result["status"] = "info"
    return result


def _classify_contrast(ws, check: dict, theme: str, base_sheet: bool) -> None:
    from .library import read_contrast
    known = set()
    explain = ""
    if not base_sheet:
        data = read_contrast(ws)
        if data is None:
            explain = ("Contrast data will be included in the next shared library release." if ws.is_pinned else
                       "No library contrast data. Run lib sheet, then lib check.")
        elif data["theme"] != theme:
            explain = "Library contrast has not been checked for this theme."
        else:
            known = {(i["component"], i["template"], i["fg"]) for i in data["items"]
                     if i["component"] or i["template"]}
    remaining = []
    for item in check["items"]:
        key = (item["component"], item["template"], item["fg"])
        if base_sheet or explain or key in known:
            check["info"].append(item)
        else:
            remaining.append(item)
    check["items"] = remaining
    if not remaining:
        check["status"] = "info"
    if explain:
        check["message"] = " ".join(filter(None, (check.get("message"), explain)))


def judge(checks_cfg: dict, exceptions: List[dict], render_res: Optional[dict], insp: Optional[dict],
          static_urls: List[dict], meta_problems: List[str], expected_pt: Tuple[float, float]) -> Dict[str, dict]:
    res: Dict[str, dict] = {}

    def put(name: str, enabled, items: List, level: str = "error", message: str = "") -> None:
        if not enabled:
            res[name] = {"status": "off", "items": []}
            return
        status = "pass"
        if items:
            status = "fail" if level == "error" else "warn"
            whole, rest = _excepted(exceptions, name, [i if isinstance(i, dict) else {"detail": i} for i in items])
            if status == "fail" and (whole or not rest):
                status = "warn"
                message = (message + " " if message else "") + "(approved exception in meta.json)"
        entry = {"status": status, "items": items[:50]}
        if message:
            entry["message"] = message.strip()
        res[name] = entry

    put("meta", True, [{"detail": p} for p in meta_problems])
    rerr = []
    if render_res is None or not render_res.get("ok"):
        rerr.append({"detail": (render_res or {}).get("error", "render did not run")})
    elif render_res.get("check_error"):
        rerr.append({"detail": render_res["check_error"]})
    put("render", True, rerr)
    chk = (render_res or {}).get("check") or {}
    if render_res and render_res.get("ok") and chk:
        put("overflow", checks_cfg.get("overflow", True), chk.get("overflow") or [],
            message=_count_msg(chk, "overflow"))
        sp_items = []
        if insp and insp.get("pages") != 1:
            sp_items.append({"detail": "PDF has %s pages" % insp.get("pages")})
        if chk.get("page_count", 1) != 1:
            sp_items.append({"detail": "%s elements with class=\"page\" (expected 1)" % chk.get("page_count")})
        if insp:
            w, h = insp.get("size_pt") or [0, 0]
            if abs(w - expected_pt[0]) > 0.5 or abs(h - expected_pt[1]) > 0.5:
                sp_items.append({"detail": "PDF page is %sx%s pt, expected %sx%s pt" % (w, h, expected_pt[0], expected_pt[1])})
        put("single_page", checks_cfg.get("single_page", True), sp_items)
        single = res["single_page"]
        if single["status"] != "off" and chk.get("page_box"):
            single["items"].append(chk["page_box"])
            if single["status"] == "pass":
                single["status"] = "warn"
        mf = checks_cfg.get("min_font_px", 16)
        put("min_font_px", bool(mf), chk.get("min_font") or [], message=("below %spx" % mf) if mf else "")
        res["contrast"] = _contrast_check(checks_cfg.get("contrast", "warn"), render_res, exceptions)
        res["word_break"] = _text_check("word_break", checks_cfg.get("word_break", "warn"),
                                        chk.get("word_break", []), exceptions)
        t3, t3_vector = [], []
        for f in (insp or {}).get("fonts", []):
            if f.get("subtype") == "Type3":
                if f.get("type3_kind") == "vector" and f.get("to_unicode"):
                    t3_vector.append({"detail": "Type 3 font %s with vector outlines (text stays selectable)"
                                                % f.get("name")})
                else:
                    why = "bitmap glyphs (e.g. color emoji)" if f.get("type3_kind", "bitmap") == "bitmap" \
                        else "no text mapping (ToUnicode)"
                    t3.append({"detail": "Type 3 font %s: %s" % (f.get("name"), why)})
            elif not f.get("embedded"):
                t3.append({"detail": "font not embedded: %s (%s)" % (f.get("name"), f.get("subtype"))})
        t3_cfg = checks_cfg.get("type3_fonts", True)
        if not t3_cfg:
            put("type3_fonts", False, [])
        elif t3:
            items = t3 if t3_cfg == "allow-outlines" else (t3 + t3_vector)
            put("type3_fonts", True, items)
            if t3_cfg == "allow-outlines" and t3_vector:
                res["type3_fonts"]["info"] = t3_vector[:50]
        elif t3_vector:
            if t3_cfg == "allow-outlines":
                res["type3_fonts"] = {
                    "status": "pass",
                    "items": [],
                    "info": t3_vector[:50],
                    "message": "system font written as Type 3 outlines (allowed by checks.type3_fonts = allow-outlines)",
                }
            else:
                # A system font the browser cannot embed: fine in the PDF, but use a local font file
                # (library/fonts/) so the page looks the same on every computer and OS. DESIGN §14.3
                put("type3_fonts", True, t3_vector, level="warn",
                    message="a system font was written as Type 3 outlines: use a local font file (library/fonts/), "
                            "or accept system fonts: config set checks.type3_fonts allow-outlines")
        else:
            put("type3_fonts", True, [])
        ext = [{"detail": "%s: %s" % (s["where"], s["url"])} for s in static_urls]
        ext += [{"detail": "runtime request: %s" % b} for b in render_res.get("blocked") or []]
        seen = {s["url"] for s in static_urls}
        ext += [{"detail": "runtime resource: %s" % u} for u in chk.get("resources") or [] if u not in seen]
        put("external_requests", checks_cfg.get("external_requests", True), ext)
        be = checks_cfg.get("blur_effects", "warn")
        put("blur_effects", be != "off", chk.get("blur") or [], level="error" if be == "error" else "warn",
            message=_count_msg(chk, "blur"))
        tl = []
        if insp and (chk.get("text_chars") or 0) > 0 and (insp.get("text_chars") or 0) == 0:
            tl.append({"detail": "page has %d visible characters but the PDF has no extractable text"
                                 % chk.get("text_chars")})
        put("text_layer", True, tl)
    else:
        ext = [{"detail": "%s: %s" % (s["where"], s["url"])} for s in static_urls]
        put("external_requests", checks_cfg.get("external_requests", True), ext)
    return res


def _count_msg(chk: dict, key: str) -> str:
    n = (chk.get("counts") or {}).get(key)
    shown = len(chk.get(key if key != "min_font_px" else "min_font") or [])
    return "%d found (showing %d)" % (n, shown) if n and n > shown else ""


# ---------- build ----------

def build_attempt(ws: Workspace, page: str, attempt: str, check_js: Path = CHECK_JS, catalog=None) -> dict:
    from .library import load_catalog
    adir = ws.require_attempt(page, attempt)
    # Keep the inputs, built assets and revision coherent with tool-driven
    # library changes and concurrent builds of the same attempt.
    lock = file_lock(ws.runtime_dir / "config.lock", timeout=120) if ws.library_enabled else contextlib.nullcontext()
    with lock, file_lock(adir / ".build.lock", timeout=120):
        current = load_catalog(ws) if ws.library_enabled else None
        if catalog is not None and current["rev"] != catalog["rev"]:
            raise DrafterError("library changed during sheet generation; run lib sheet again", 1)
        return _build_attempt(ws, page, attempt, adir, check_js, current)


def _build_attempt(ws, page, attempt, adir, check_js, catalog):
    from .export import inline_html
    from .library_checks import css_candidates, library_result
    from .sheets import assemble
    meta, merr = ws.read_meta(page, attempt)
    meta_problems = [merr] if merr else validate_meta(meta, page, attempt)
    sheet = catalog is not None and ws.is_sheet(page)
    skipped = []
    if sheet and not meta_problems:
        try:
            skipped = assemble(ws, page, adir, meta, catalog)
        except (DrafterError, ValueError) as exc:
            raise DrafterError("%s/%s: %s" % (page, attempt, exc), 1)
    if not (adir / "index.html").is_file():
        raise DrafterError("%s has no index.html" % adir, 1)
    started = time.monotonic()
    out = adir / "out"
    out.mkdir(exist_ok=True)
    pdf, png, png2x = out / "page.pdf", out / "page.png", out / HD_PNG
    for f in (pdf, png, png2x):
        if f.exists():
            f.unlink()
    static_urls = static_scan(adir, ws.root)
    cfg = ws.checks
    opts = {"width": ws.width, "height": ws.height, "min_font_px": cfg.get("min_font_px") or 0}
    exceptions = meta.get("exceptions")
    exceptions = [e for e in exceptions if isinstance(e, dict)] if isinstance(exceptions, list) else []
    opts["word_break"] = cfg.get("word_break", "warn") != "off"
    opts["single_page"] = cfg.get("single_page", True)
    opts["contrast"] = cfg.get("contrast", "warn") != "off"
    if opts["contrast"]:
        opts["contrast_exceptions"] = [str(e.get("selector") or "") for e in exceptions
                                       if e.get("check") == "contrast"]
    findings = []
    library_check = catalog is not None and cfg.get("library", "warn") != "off"
    if library_check:
        opts["library"] = {"themes": list(catalog["themes"])}
    if library_check and not sheet:
        findings, color_candidates = css_candidates(adir, catalog["layout_vars"])
        opts["library"].update({
            "templates": [item["name"] for item in catalog["items"] if item["kind"] == "template"],
            "components": [item["name"] for item in catalog["items"] if item["kind"] == "component"],
            "styles": [rel_posix(ws.library_dir / "library.css", adir), "page.css"],
            "color_candidates": color_candidates,
        })
    if sheet:
        opts["library_sheet"] = True
        opts["base_sheet"] = attempt == "r00-a"
    try:
        render_res = rnd.render(adir / "index.html", pdf, png, ws.width, ws.height, ws.root, check_js, opts,
                                out_png2x=png2x)
    except DrafterError as e:
        if e.code == 2:
            raise
        render_res = {"ok": False, "error": e.message}
    insp = None
    if render_res.get("ok") and pdf.is_file():
        insp = rnd.inspect(pdf)
        if not insp.get("ok"):
            render_res = {"ok": False, "error": "inspect failed: %s" % insp.get("error")}
            insp = None
    expected_pt = (ws.width * 0.75, ws.height * 0.75)
    checks = judge(cfg, exceptions, render_res, insp, static_urls, meta_problems, expected_pt)
    if catalog is not None and checks.get("contrast", {}).get("items"):
        _classify_contrast(ws, checks["contrast"], meta.get("theme"), sheet and attempt == "r00-a")
    sheet_overflow = sheet and bool((render_res.get("check") or {}).get("overflow"))
    if sheet_overflow and not cfg.get("overflow", True):
        checks["overflow"] = {"status": "fail", "items": render_res["check"]["overflow"]}
    if library_check:
        findings += (render_res.get("check") or {}).get("library", [])
        checks["library"] = library_result(findings, exceptions)
    elif catalog is not None:
        checks["library"] = {"status": "off", "items": []}
    standalone = out / "standalone.html"
    if catalog is not None and render_res.get("ok") and pdf.is_file():
        html, missing = inline_html(adir / "index.html")
        write_text_atomic(standalone, html)
        if missing:
            checks["standalone"] = {"status": "warn", "items": [{"detail": f} for f in missing]}
    elif standalone.exists():
        standalone.unlink()
    errors = [k for k in CHECK_ORDER if checks.get(k, {}).get("status") == "fail"]
    warnings = [k for k in CHECK_ORDER if checks.get(k, {}).get("status") == "warn"]
    ok = not errors
    result = {
        "ok": ok,
        "page": page,
        "attempt": attempt,
        "built_at": now_iso(),
        "tool_version": TOOL_VERSION,
        "duration_s": round(time.monotonic() - started, 2),
        "size_px": {"width": ws.width, "height": ws.height},
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "pdf": None,
        "png": None,
        "png_hd": None,
        "engine": render_res.get("engine"),
        "engine_version": render_res.get("engine_version"),
        "os": render_res.get("os"),
    }
    if catalog is not None and standalone.is_file():
        result["standalone"] = "out/standalone.html"
        result["library_rev"] = catalog["rev"]
    if skipped:
        result["patch_skipped"] = skipped
    if sheet:
        result["sheet_overflow"] = sheet_overflow
    if insp:
        result["pdf"] = {k: insp.get(k) for k in ("pages", "size_pt", "bytes", "fonts", "images", "text_chars")}
        result["pdf"]["path"] = "out/page.pdf"
    if render_res.get("png"):
        result["png"] = {"path": "out/page.png", "width": render_res["png"].get("width"),
                         "height": render_res["png"].get("height")}
    if render_res.get("png2x") and png2x.is_file():
        result["png_hd"] = {"path": "out/" + HD_PNG, "width": render_res["png2x"].get("width"),
                            "height": render_res["png2x"].get("height")}
    write_json_atomic(out / "build.json", result)
    if not merr:
        meta["status"] = "done" if ok else "failed"
        if catalog is not None and standalone.is_file():
            meta["library_rev"] = catalog["rev"]
        if catalog is not None and meta.get("status") == "done":
            from .ui_requests import pending_requests
            if pending_requests(ws, meta):
                meta["status"] = "needs-ui"
        ws.write_meta(page, attempt, meta)
    result["dir"] = str(adir)
    return result


def ensure_hd_png(ws: Workspace, page: str, attempt: str) -> Optional[Path]:
    """out/page@2x.png. An older build without it gets a 2x screenshot of the attempt's HTML
    (the PDF is not rasterized any more; DESIGN §14.2)."""
    adir = ws.attempt_dir(page, attempt)
    out = adir / "out"
    hd, pdf = out / HD_PNG, out / "page.pdf"
    if hd.is_file() and (not pdf.is_file() or hd.stat().st_mtime >= pdf.stat().st_mtime - 0.001):
        return hd
    if not pdf.is_file():
        return None
    r = rnd.screenshot(adir / "index.html", hd, ws.width, ws.height, ws.root, scale=2)
    if not r.get("ok") or not hd.is_file():
        raise DrafterError("cannot make %s for %s/%s: %s" % (HD_PNG, page, attempt, r.get("error")), 1)
    return hd


def read_build(ws: Workspace, page: str, attempt: str) -> Optional[dict]:
    p = ws.attempt_dir(page, attempt) / "out" / "build.json"
    if not p.is_file():
        return None
    try:
        return read_json(p)
    except Exception:
        return None


def is_stale(ws: Workspace, page: str, attempt: str) -> bool:
    """True if the attempt has no successful build or a source file is newer than its PDF."""
    adir = ws.attempt_dir(page, attempt)
    pdf = adir / "out" / "page.pdf"
    b = read_build(ws, page, attempt)
    if not pdf.is_file() or not b or not b.get("ok"):
        return True
    t = pdf.stat().st_mtime
    for f in adir.rglob("*"):
        if "out" in f.relative_to(adir).parts or not f.is_file():
            continue
        if f.name in ("meta.json", "REPORT.md", "PROMPT.md"):
            continue
        if f.stat().st_mtime > t + 0.001:
            return True
    for f in (ws.root / "shared").rglob("*"):
        if f.is_file() and f.stat().st_mtime > t + 0.001:
            return True
    return False


def contrast_text(item: dict) -> str:
    parts = ["%.2f:1 (needs %g:1) %s on %s" % (item["ratio"], item["need"], item["fg"], item["bg"]),
             item.get("component") or item.get("template"), "%d texts" % item["count"],
             json.dumps(item["text"], ensure_ascii=False) if item.get("text") else ""]
    return " · ".join(part for part in parts if part)


def summary_lines(r: dict) -> List[str]:
    head = "%s/%s  %s" % (r["page"], r["attempt"], "OK" if r["ok"] else "FAILED")
    pdf = r.get("pdf")
    if pdf:
        fonts = pdf.get("fonts") or []
        kinds = sorted({f.get("subtype", "?") for f in fonts})
        head += "  · %d page · %sx%s pt · %s · %d fonts (%s) · %.1fs" % (
            pdf.get("pages", 0), _num(pdf["size_pt"][0]), _num(pdf["size_pt"][1]), human_bytes(pdf.get("bytes")),
            len(fonts), ", ".join(kinds) or "none", r.get("duration_s", 0))
    lines = [head]
    for name in CHECK_ORDER:
        c = r["checks"].get(name)
        if not c or c["status"] in ("pass", "off"):
            continue
        tag = {"fail": "FAIL", "info": "info"}.get(c["status"], "warn")
        items = c.get("items") or c.get("info") or []
        msg = c.get("message", "")
        lines.append("  %s %s: %d item(s) %s" % (tag, name, len(items), msg))
        if name == "contrast" and c["status"] == "info":
            continue
        for it in items[:8]:
            if name == "contrast":
                lines.append("      - " + contrast_text(it))
            elif isinstance(it, dict):
                parts = [str(it.get(k)) for k in ("selector", "kind", "px", "detail", "text") if it.get(k) not in (None, "")]
                if "px" in it:
                    parts = [str(it.get("selector")), "%spx" % it["px"], repr(it.get("text", ""))]
                lines.append("      - " + " · ".join(parts))
            else:
                lines.append("      - %s" % it)
        if len(items) > 8:
            lines.append("      … %d more (see out/build.json)" % (len(items) - 8))
    for skipped in r.get("patch_skipped", []):
        lines.append("  skipped: " + skipped)
    if r.get("pdf"):
        lines.append("  out: %s/out/page.pdf" % r.get("dir", ""))
    return lines


def _num(x) -> str:
    return ("%.1f" % x).rstrip("0").rstrip(".")
