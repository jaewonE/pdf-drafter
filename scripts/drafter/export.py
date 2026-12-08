"""export png|html (DESIGN §5). HTML export inlines CSS, fonts, images and scripts as data URIs."""
from __future__ import annotations

import base64
import mimetypes
import re
import shutil
from pathlib import Path
from typing import List, Optional, Set, Tuple

from . import state as st_mod
from .build import CSS_COMMENT_RE, _is_external, build_attempt, is_stale
from .util import DrafterError, write_text_atomic
from .workspace import Workspace

MIME_EXTRA = {".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".otf": "font/otf",
              ".svg": "image/svg+xml", ".webp": "image/webp", ".avif": "image/avif"}

LINK_RE = re.compile(r"<link\b[^>]*>", re.I)
ATTR_RE = re.compile(r"""([\w:-]+)\s*=\s*("([^"]*)"|'([^']*)')""")
SRC_ATTR_RE = re.compile(r"""(\s(?:src|poster|href|xlink:href)\s*=\s*)("([^"]*)"|'([^']*)')""", re.I)
SCRIPT_SRC_RE = re.compile(r"""<script\b([^>]*)\ssrc\s*=\s*("([^"]*)"|'([^']*)')([^>]*)>\s*</script>""", re.I)
STYLE_BLOCK_RE = re.compile(r"(<style\b[^>]*>)(.*?)(</style>)", re.I | re.S)
STYLE_ATTR_RE = re.compile(r"""(\sstyle\s*=\s*)("([^"]*)"|'([^']*)')""", re.I)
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


def inline_html(html_path: Path) -> Tuple[str, List[str]]:
    base = html_path.parent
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

    text = SRC_ATTR_RE.sub(src_attr, text)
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
            src = adir / "out" / "page.png"
            if not src.is_file():
                raise DrafterError("%s/%s has no out/page.png" % (page, attempt), 1)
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
