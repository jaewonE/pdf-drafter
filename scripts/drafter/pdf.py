"""PDF inspection, merge and lossless compression with the bundled pypdf (DESIGN §14.2).

Replaces the PDFKit / CoreGraphics parts of the old Swift helper. Results keep the helper's
JSON shape: inspect -> {ok, pages, size_pt, page_sizes_pt, fonts, images, text_chars,
text_sample, bytes}; merge / compress add {out}.

Untrusted PDFs (user references) are read in a separate process with a time and size limit:
see reference_facts().
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

from . import TOOL_VERSION
from .util import DrafterError

logging.getLogger("pypdf").setLevel(logging.ERROR)  # pypdf warns about harmless quirks on stderr

REFERENCE_TIMEOUT_S = 30
REFERENCE_MAX_BYTES = 100 * 1024 * 1024
MAX_DEPTH = 8


def pypdf_version() -> str:
    import pypdf
    return pypdf.__version__


def _resolve(obj):
    try:
        return obj.get_object() if obj is not None else None
    except Exception:
        return None


def _name(d, key: str) -> Optional[str]:
    v = _resolve(d.get(key)) if d is not None else None
    if v is None:
        return None
    s = str(v)
    return s[1:] if s.startswith("/") else s


def _collect_fonts(resources, fonts: Dict[str, dict], depth: int = 0) -> None:
    """Fonts of a resource dictionary and its Form XObjects (same rules as the Swift helper)."""
    if depth > MAX_DEPTH or resources is None:
        return
    font_dict = _resolve(resources.get("/Font"))
    if font_dict is not None and hasattr(font_dict, "values"):
        for ref in font_dict.values():
            font = _resolve(ref)
            if font is None or not hasattr(font, "get"):
                continue
            subtype = _name(font, "/Subtype") or "?"
            base = _name(font, "/BaseFont") or ("(Type3)" if subtype == "Type3" else "?")
            embedded = False
            desc_source = font
            if subtype == "Type0":
                arr = _resolve(font.get("/DescendantFonts"))
                if arr is not None and len(arr) > 0:
                    desc_source = _resolve(arr[0])
            entry = {"name": base, "subtype": subtype, "embedded": embedded}
            key = base + "|" + subtype
            if subtype == "Type3":
                entry["embedded"] = True  # glyphs are content streams; reported separately as Type 3
                entry["type3_kind"] = _type3_kind(font)
                entry["to_unicode"] = font.get("/ToUnicode") is not None
                key += "|%s|%s" % (entry["type3_kind"], entry["to_unicode"])
            elif desc_source is not None:
                desc = _resolve(desc_source.get("/FontDescriptor"))
                if desc is not None:
                    entry["embedded"] = any(k in desc for k in ("/FontFile", "/FontFile2", "/FontFile3"))
            fonts[key] = entry
    for sub in _forms(resources):
        _collect_fonts(sub, fonts, depth + 1)


def _type3_kind(font) -> str:
    """'bitmap' when glyphs paint images (color emoji: XObject images or inline images), else 'vector'.

    Chrome writes fonts it cannot embed (e.g. Apple SD Gothic Neo on macOS) as Type 3 with vector
    outlines and a ToUnicode map: sharp and searchable. Color emoji become Type 3 bitmaps."""
    res = _resolve(font.get("/Resources"))
    if res is not None and _count_images(res) > 0:
        return "bitmap"
    procs = _resolve(font.get("/CharProcs"))
    if procs is not None and hasattr(procs, "values"):
        for ref in procs.values():
            try:
                data = _resolve(ref).get_data()
            except Exception:
                continue
            if b"\nBI" in data or data.startswith(b"BI") or b" Do" in data:
                return "bitmap"
    return "vector"


def _forms(resources) -> List:
    out = []
    xobjs = _resolve(resources.get("/XObject")) if resources is not None else None
    if xobjs is None or not hasattr(xobjs, "values"):
        return out
    for ref in xobjs.values():
        x = _resolve(ref)
        if x is not None and hasattr(x, "get") and _name(x, "/Subtype") == "Form":
            r = _resolve(x.get("/Resources"))
            if r is not None:
                out.append(r)
    return out


def _count_images(resources, depth: int = 0) -> int:
    if depth > MAX_DEPTH or resources is None:
        return 0
    n = 0
    xobjs = _resolve(resources.get("/XObject"))
    if xobjs is None or not hasattr(xobjs, "values"):
        return 0
    for ref in xobjs.values():
        x = _resolve(ref)
        if x is None or not hasattr(x, "get"):
            continue
        sub = _name(x, "/Subtype")
        if sub == "Image":
            n += 1
        elif sub == "Form":
            n += _count_images(_resolve(x.get("/Resources")), depth + 1)
    return n


def _num(x: float) -> float:
    x = float(x)
    return int(x) if x == int(x) else round(x, 3)


def inspect(path: Path, text: bool = True) -> dict:
    """Page count and sizes, fonts (embedded or not, Type 3), images, extractable text."""
    from pypdf import PdfReader
    path = Path(path)
    try:
        reader = PdfReader(str(path))
        pages = list(reader.pages)
    except Exception as exc:
        return {"ok": False, "error": "cannot open PDF: %s (%s)" % (path, exc)}
    fonts: Dict[str, dict] = {}
    sizes: List[List[float]] = []
    images = 0
    chunks: List[str] = []
    try:
        for page in pages:
            box = page.mediabox
            sizes.append([_num(box.width), _num(box.height)])
            res = _resolve(page.get("/Resources"))
            _collect_fonts(res, fonts)
            images += _count_images(res)
            if text:
                try:
                    chunks.append(page.extract_text() or "")
                except Exception:
                    chunks.append("")
    except Exception as exc:
        return {"ok": False, "error": "cannot read PDF: %s (%s)" % (path, exc)}
    joined = "\n".join(chunks)
    return {
        "ok": True,
        "pages": len(pages),
        "size_pt": sizes[0] if sizes else [0, 0],
        "page_sizes_pt": sizes,
        "fonts": sorted(fonts.values(), key=lambda f: f["name"]),
        "images": images,
        "text_chars": len(joined.strip()),
        "text_sample": joined[:200],
        "bytes": path.stat().st_size if path.is_file() else 0,
    }


def _metadata(writer, title: Optional[str]) -> None:
    meta = {"/Producer": "pdf-drafter %s (pypdf %s)" % (TOOL_VERSION, pypdf_version()),
            "/Creator": "pdf-drafter"}
    if title:
        meta["/Title"] = title
    writer.add_metadata(meta)


def merge(out: Path, pdfs: List[Path], title: Optional[str] = None) -> dict:
    """Pages of `pdfs` in order into `out`; then inspect(out)."""
    from pypdf import PdfWriter
    writer = PdfWriter()
    for p in pdfs:
        if not Path(p).is_file():
            return {"ok": False, "error": "cannot open PDF: %s" % p}
        try:
            writer.append(str(p))
        except Exception as exc:
            return {"ok": False, "error": "cannot open PDF: %s (%s)" % (p, exc)}
    _metadata(writer, title)
    try:
        with open(str(out), "wb") as f:
            writer.write(f)
    except OSError as exc:
        return {"ok": False, "error": "cannot write merged PDF: %s (%s)" % (out, exc)}
    info = inspect(out)
    info["out"] = str(out)
    return info


def compress(src: Path, dst: Path, title: Optional[str] = None) -> dict:
    """Lossless only: compressed content streams, identical objects merged, orphans dropped."""
    from pypdf import PdfWriter
    try:
        writer = PdfWriter(clone_from=str(src))
        for page in writer.pages:
            page.compress_content_streams(level=9)
        writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
        _metadata(writer, title)
        with open(str(dst), "wb") as f:
            writer.write(f)
    except Exception as exc:
        return {"ok": False, "error": "cannot compress PDF: %s (%s)" % (src, exc)}
    info = inspect(dst)
    info["out"] = str(dst)
    info["input_bytes"] = Path(src).stat().st_size
    info["lossless"] = True
    return info


# ---------- untrusted reference PDFs: separate process, time and size limits ----------

def reference_facts(path: Path, timeout: float = REFERENCE_TIMEOUT_S, max_bytes: int = REFERENCE_MAX_BYTES) -> dict:
    """{pages, page_sizes_pt, fonts (embedded names)} of a user PDF, read in a child process."""
    path = Path(path)
    size = path.stat().st_size
    if size > max_bytes:
        raise DrafterError("reference PDF is %d MB; the limit is %d MB. Give a smaller PDF (fewer pages or "
                           "smaller images)." % (size // (1024 * 1024), max_bytes // (1024 * 1024)), 1)
    worker = Path(__file__).resolve().with_name("pdf_worker.py")
    try:
        proc = subprocess.run([sys.executable, "-I", str(worker), str(path)], capture_output=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise DrafterError("reading the reference PDF took longer than %ds; it may be damaged. "
                           "Re-export it or give page images instead." % timeout, 1)
    try:
        data = json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        data = {"ok": False, "error": (proc.stderr or "no output").strip()[-800:]}
    if not data.get("ok"):
        raise DrafterError("cannot read reference PDF %s: %s" % (path.name, data.get("error")), 1)
    data.pop("ok", None)
    return data
