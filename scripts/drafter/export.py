"""export png|html (DESIGN §5). HTML export inlines CSS, fonts, images and scripts as data URIs."""
from __future__ import annotations

import base64
import mimetypes
import re
import os
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import List, Optional, Set, Tuple

from . import state as st_mod
from .build import CSS_COMMENT_RE, _is_external, build_attempt, ensure_hd_png, is_stale, read_build
from .util import DrafterError, fix_mode, replace, write_text_atomic
from .workspace import Workspace

MIME_EXTRA = {".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".otf": "font/otf",
              ".svg": "image/svg+xml", ".webp": "image/webp", ".avif": "image/avif"}

LINK_RE = re.compile(r"<link\b[^>]*>", re.I)
ATTR_RE = re.compile(r"""([\w:-]+)\s*=\s*("([^"]*)"|'([^']*)')""")
SRC_ATTR_RE = re.compile(r"""(\s(?:src|poster|href|xlink:href)\s*=\s*)("([^"]*)"|'([^']*)')""", re.I)
SCRIPT_SRC_RE = re.compile(r"""<script\b([^>]*)\ssrc\s*=\s*("([^"]*)"|'([^']*)')([^>]*)>\s*</script>""", re.I)
STYLE_BLOCK_RE = re.compile(r"(<style\b[^>]*>)(.*?)(</style>)", re.I | re.S)
STYLE_ATTR_RE = re.compile(r"""(\sstyle\s*=\s*)("([^"]*)"|'([^']*)')""", re.I)
SRCSET_RE = re.compile(r"""(\ssrcset\s*=\s*)("([^"]*)"|'([^']*)')""", re.I)
SRCSET_CANDIDATE = re.compile(r"\s*,?\s*((?:data:\S+|[^\s,]+))([ \t]+[^,]*)?", re.I)
CSS_URL_RE = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.I | re.S)
CSS_IMPORT_RE = re.compile(r"@import\s+(?:url\(\s*)?(['\"]?)([^'\")\s;]+)\1\s*\)?\s*([^;]*);", re.I)


def _mime(p: Path) -> str:
    return MIME_EXTRA.get(p.suffix.lower()) or mimetypes.guess_type(str(p))[0] or "application/octet-stream"


def _data_uri(p: Path) -> str:
    return "data:%s;base64,%s" % (_mime(p), base64.b64encode(p.read_bytes()).decode("ascii"))


def _local(base: Path, url: str) -> Optional[Path]:
    u = url.strip()
    if not u or u.startswith("#") or u.lower().startswith(("data:", "blob:", "javascript:", "mailto:")) or _is_external(u):
        return None
    if u.lower().startswith("file://"):
        u = u[7:]
    u = u.split("#")[0].split("?")[0]
    from urllib.parse import unquote
    p = (base / unquote(u)).resolve()
    return p if p.is_file() else None


def inline_css(text: str, base: Path, seen: Set[Path], missing: List[str]) -> str:
    text = CSS_COMMENT_RE.sub("", text)

    def imp(m: "re.Match") -> str:
        p = _local(base, m.group(2))
        if not p or p in seen:
            if not p:
                missing.append(m.group(2))
            return m.group(0) if not p else ""
        seen.add(p)
        inner = inline_css(p.read_text(encoding="utf-8", errors="replace"), p.parent, seen, missing)
        media = m.group(3).strip()
        return "@media %s {\n%s\n}" % (media, inner) if media else inner

    text = CSS_IMPORT_RE.sub(imp, text)

    def url(m: "re.Match") -> str:
        p = _local(base, m.group(2))
        if not p:
            u = m.group(2).strip()
            if u and not u.startswith(("#", "data:")) and not _is_external(u):
                missing.append(u)
            return m.group(0)
        return 'url("%s")' % _data_uri(p)

    return CSS_URL_RE.sub(url, text)


def inline_html(html_path: Path, base: Optional[Path] = None) -> Tuple[str, List[str]]:
    base = base or html_path.parent
    text = html_path.read_text(encoding="utf-8", errors="replace")
    missing: List[str] = []

    def link(m: "re.Match") -> str:
        tag = m.group(0)
        attrs = {a.group(1).lower(): (a.group(3) if a.group(3) is not None else a.group(4)) for a in ATTR_RE.finditer(tag)}
        if "stylesheet" not in (attrs.get("rel") or "").lower():
            return tag
        p = _local(base, attrs.get("href", ""))
        if not p:
            missing.append(attrs.get("href", ""))
            return tag
        css = inline_css(p.read_text(encoding="utf-8", errors="replace"), p.parent, {p}, missing)
        media = attrs.get("media")
        return "<style%s>/* %s */\n%s\n</style>" % (' media="%s"' % media if media else "", p.name, css)

    text = LINK_RE.sub(link, text)

    def script(m: "re.Match") -> str:
        src = m.group(3) if m.group(3) is not None else m.group(4)
        p = _local(base, src)
        if not p:
            return m.group(0)
        body = p.read_text(encoding="utf-8", errors="replace").replace("</script", "<\\/script")
        return "<script%s%s>\n%s\n</script>" % (m.group(1), m.group(5), body)

    text = SCRIPT_SRC_RE.sub(script, text)
    text = STYLE_BLOCK_RE.sub(lambda m: m.group(1) + inline_css(m.group(2), base, set(), missing) + m.group(3), text)

    def style_attr(m: "re.Match") -> str:
        q = '"' if m.group(3) is not None else "'"
        v = m.group(3) if m.group(3) is not None else m.group(4)
        v = inline_css(v, base, set(), missing).replace(q, "&quot;" if q == '"' else "&#39;")
        return "%s%s%s%s" % (m.group(1), q, v, q)

    text = STYLE_ATTR_RE.sub(style_attr, text)

    def src_attr(m: "re.Match") -> str:
        v = m.group(3) if m.group(3) is not None else m.group(4)
        name = m.group(1).strip().lower()
        p = _local(base, v)
        if not p or p.suffix.lower() in (".html", ".htm"):
            return m.group(0)
        if name.startswith("href") and p.suffix.lower() in (".css", ".js"):
            return m.group(0)
        return '%s"%s"' % (m.group(1), _data_uri(p))

    def srcset(m: "re.Match") -> str:
        value = m.group(3) if m.group(3) is not None else m.group(4)
        candidates = []
        for candidate in SRCSET_CANDIDATE.finditer(value):
            url = candidate.group(1).rstrip(",")
            path = _local(base, url)
            candidates.append((_data_uri(path) if path else url) + (candidate.group(2) or ""))
        return '%s"%s"' % (m.group(1), ", ".join(candidates)) if candidates else m.group(0)

    text = SRCSET_RE.sub(srcset, SRC_ATTR_RE.sub(src_attr, text))
    return text, sorted(set(m for m in missing if m))


def _targets(ws: Workspace, spec: Optional[str], selected: bool) -> List[Tuple[str, str]]:
    from .ids import split_page_attempt
    if selected:
        st = st_mod.load(ws.root)
        out = []
        for p in ws.page_ids(include_excluded=False):
            a = st_mod.selected(st, p)
            if a and ws.attempt_dir(p, a).is_dir():
                out.append((p, a))
        if not out:
            raise DrafterError("no selected attempts to export")
        return out
    if not spec:
        raise DrafterError("give <page>/<attempt> or --selected")
    pa = split_page_attempt(spec)
    if not pa:
        p = Path(spec)
        if p.is_dir():
            pa = ws.resolve_attempt_path(p)
        else:
            raise DrafterError("%r is not <page>/<attempt> or an attempt folder" % spec)
    ws.require_attempt(*pa)
    return [pa]


def export(ws: Workspace, kind: str, spec: Optional[str], selected: bool, out_dir: Path, log=print) -> dict:
    out_dir = out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    files, warnings = [], []
    for page, attempt in _targets(ws, spec, selected):
        adir = ws.attempt_dir(page, attempt)
        if kind == "png":
            if is_stale(ws, page, attempt):
                log("building %s/%s …" % (page, attempt))
                r = build_attempt(ws, page, attempt)
                if not r["ok"]:
                    warnings.append("%s/%s build failed (%s); exported anyway" % (page, attempt, ", ".join(r["errors"])))
            src = ensure_hd_png(ws, page, attempt)
            if src is None:
                raise DrafterError("%s/%s has no out/page.pdf to rasterize" % (page, attempt), 1)
            dst = out_dir / ("%s_%s.png" % (page, attempt))
            shutil.copy2(str(src), str(dst))
        elif kind == "html":
            text, missing = inline_html(adir / "index.html")
            if missing:
                warnings.append("%s/%s: could not inline %s" % (page, attempt, ", ".join(missing[:10])))
            dst = out_dir / ("%s_%s.html" % (page, attempt))
            write_text_atomic(dst, text)
        else:
            raise DrafterError("export kind must be png or html")
        files.append(str(dst))
    return {"kind": kind, "out": str(out_dir), "files": files, "warnings": warnings}


# ---------- d1.1: export zip / export pdf (DESIGN §12.3) ----------

EXPORT_KINDS = ("pdf", "zip_selected", "zip_all")


WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % i for i in range(1, 10)} | {"LPT%d" % i for i in range(1, 10)}


def _safe_name(text: str) -> str:
    out = "".join("_" if c in '/\\:*?"<>|' or ord(c) < 32 else c for c in (text or "").strip())
    out = "_".join(out.split())
    out = out.strip("._") or "pdf-drafter"
    if out.split(".")[0].upper() in WINDOWS_RESERVED:  # CON, NUL, COM1 … cannot be file names on Windows
        out = "_" + out
    return out


def default_name(ws: Workspace, kind: str, deck: Optional[str] = None) -> str:
    """File name proposed in the save dialog."""
    base = _safe_name(ws.title)
    if kind == "pdf":
        from .deck import pick_deck
        name = pick_deck(ws, deck)
        out = str(ws.decks[name].get("output") or (name + ".pdf"))
        return Path(out).name
    if kind == "zip_selected":
        return "%s_images.zip" % base
    if kind == "zip_all":
        return "%s_all-versions.zip" % base
    raise DrafterError("export kind must be one of: %s" % ", ".join(EXPORT_KINDS))


def _out_file(path: Path, suffix: str) -> Path:
    path = path.expanduser()
    if path.is_dir():
        raise DrafterError("--out must be a file path, not a folder: %s" % path)
    if path.suffix.lower() != suffix:
        path = path.with_name(path.name + suffix)
    path = path.resolve()
    if not path.parent.is_dir():
        raise DrafterError("folder does not exist: %s" % path.parent)
    return path


def _write_via_temp(dst: Path, write) -> None:
    """write(tmp_path) then rename into place, so a failed export never leaves half a file."""
    fd, tmp = tempfile.mkstemp(prefix=".export.", suffix=dst.suffix, dir=str(dst.parent))
    os.close(fd)
    try:
        write(Path(tmp))
        fix_mode(tmp)
        replace(tmp, str(dst))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def selected_order(ws: Workspace, deck: Optional[str]) -> Tuple[Optional[str], List[Tuple[str, str]], List[str]]:
    """(deck name or None, [(page, attempt)] in deck order, pages skipped for lack of a selection).

    Uses the deck's page order (deck chosen like `deck build`); without decks, page order.
    Excluded pages are left out.
    """
    from .deck import pick_deck
    st = st_mod.load(ws.root)
    name: Optional[str] = None
    if ws.decks:
        name = pick_deck(ws, deck)
        pages = list(ws.decks[name].get("pages") or [])
    elif deck:
        raise DrafterError("drafter.json has no decks")
    else:
        pages = ws.page_ids(include_excluded=False)
    excluded = set(ws.exclude)
    plan, missing = [], []
    for p in pages:
        if p in excluded:
            continue
        ws.require_page(p)
        a = st_mod.selected(st, p)
        if a and ws.attempt_dir(p, a).is_dir():
            plan.append((p, a))
        else:
            missing.append(p)
    return name, plan, missing


def all_versions(ws: Workspace) -> Tuple[List[Tuple[str, str]], List[str]]:
    """Every attempt with a finished, successful build (no failed/pending, no excluded pages)."""
    plan, skipped = [], []
    for p in ws.page_ids(include_excluded=False):
        for a in ws.attempt_ids(p):
            meta, err = ws.read_meta(p, a)
            b = read_build(ws, p, a)
            pdf = ws.attempt_dir(p, a) / "out" / "page.pdf"
            if err or meta.get("status") != "done" or not b or not b.get("ok") or not pdf.is_file():
                skipped.append("%s/%s" % (p, a))
                continue
            plan.append((p, a))
    return plan, skipped


def export_zip(ws: Workspace, all_attempts: bool, deck: Optional[str], out: Path, log=print) -> dict:
    """Zip of 2x PNGs. Selected: `01_<page>-<attempt>.png` in deck order. All: `<page>/<attempt>.png`."""
    out = _out_file(out, ".zip")
    warnings: List[str] = []
    entries: List[Tuple[str, Path]] = []
    deck_name = None
    if all_attempts:
        plan, skipped = all_versions(ws)
        if not plan:
            raise DrafterError("no successfully built attempts to export", 1)
        for p, a in plan:
            hd = ensure_hd_png(ws, p, a)
            entries.append(("%s/%s.png" % (p, a), hd))
        if skipped:
            warnings.append("skipped (failed, pending or not built): %s" % ", ".join(skipped[:30])
                            + (" …" if len(skipped) > 30 else ""))
    else:
        deck_name, plan, missing = selected_order(ws, deck)
        if not plan:
            raise DrafterError("no selected attempts to export", 1, {"missing": missing})
        if missing:
            warnings.append("pages without a selection (not in the zip): %s" % ", ".join(missing))
        width = max(2, len(str(len(plan))))
        for i, (p, a) in enumerate(plan, 1):
            if is_stale(ws, p, a):
                log("building %s/%s …" % (p, a))
                r = build_attempt(ws, p, a)
                if not r["ok"]:
                    warnings.append("%s/%s build failed (%s); exported anyway" % (p, a, ", ".join(r["errors"])))
            hd = ensure_hd_png(ws, p, a)
            if hd is None:
                raise DrafterError("%s/%s has no out/page.pdf to rasterize" % (p, a), 1)
            entries.append(("%0*d_%s-%s.png" % (width, i, p, a), hd))

    def write(tmp: Path) -> None:
        with zipfile.ZipFile(str(tmp), "w", compression=zipfile.ZIP_STORED) as z:  # PNG is already compressed
            for arc, src in entries:
                z.write(str(src), arc)

    _write_via_temp(out, write)
    return {"kind": "zip_all" if all_attempts else "zip_selected", "deck": deck_name, "path": str(out),
            "bytes": out.stat().st_size, "files": [arc for arc, _ in entries], "warnings": warnings}


def export_pdf(ws: Workspace, deck: Optional[str], out: Path, log=print) -> dict:
    """`deck build` of the deck's selected attempts, then a copy to `out`."""
    from .deck import deck_build
    out = _out_file(out, ".pdf")
    r = deck_build(ws, deck, False, None, False, log=log)
    _write_via_temp(out, lambda tmp: shutil.copyfile(r["output"], str(tmp)))
    return {"kind": "pdf", "deck": r["deck"], "path": str(out), "bytes": out.stat().st_size,
            "deck_output": r["output"], "pages": r["pages"], "warnings": r["warnings"]}


def export_precheck(ws: Workspace, kind: str, deck: Optional[str]) -> None:
    """Fail before the save dialog when the export cannot work (e.g. pages without a selection)."""
    from .deck import deck_plan
    if kind == "pdf":
        deck_plan(ws, deck)
    elif kind == "zip_selected":
        _, plan, missing = selected_order(ws, deck)
        if not plan:
            raise DrafterError("no selected attempts to export", 1, {"missing": missing})
    elif kind == "zip_all":
        if not all_versions(ws)[0]:
            raise DrafterError("no successfully built attempts to export", 1)
    else:
        raise DrafterError("export kind must be one of: %s" % ", ".join(EXPORT_KINDS))


def run_export(ws: Workspace, kind: str, deck: Optional[str], out: Path, log=print) -> dict:
    if kind == "pdf":
        return export_pdf(ws, deck, out, log=log)
    if kind in ("zip_selected", "zip_all"):
        return export_zip(ws, kind == "zip_all", deck, out, log=log)
    raise DrafterError("export kind must be one of: %s" % ", ".join(EXPORT_KINDS))
