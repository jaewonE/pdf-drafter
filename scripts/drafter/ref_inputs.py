"""Collect immutable style references and prepare local page images and facts."""
from __future__ import annotations

from pathlib import Path
import json
import re
import shutil
import tempfile
import unicodedata
from urllib.parse import urlsplit
from xml.etree import ElementTree
import zipfile

from . import packs, render
from .brief import render_template, render_text
from .convert import convert_presentation
from .library import NAME
from .util import ASSETS, DRAFTER_PY, SKILL_ROOT, DrafterError, file_lock, replace, write_json_atomic, write_text_atomic

IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif", ".gif", ".tif", ".tiff", ".bmp", ".avif"}
SLIDES = {".ppt", ".pptx", ".key"}
HTML = {".html", ".htm"}
PAGE = re.compile(r"p\d{2,}")
PAGES = "pages"
CONVERTED = "converted.pdf"  # presentation references: the PDF the agent reads


def _reference_root(ws):
    return ws.root / "references"


def _original(dir):
    if (dir / "original.html").is_file():
        return dir / "original.html"
    return next(iter(sorted(dir.glob("original.*"))), None)


def _format(path):
    if path.is_dir() and path.name == "original.pack":
        return "pack"
    if (path.is_dir() and path.name == "original.images") or path.suffix.lower() in IMAGE:
        return "image"
    if path.suffix.lower() == ".pdf":
        return "pdf"
    if path.suffix.lower() in HTML or path.name == "original.folder":
        return "html"
    if path.suffix.lower() in SLIDES:
        return "presentation"
    return "other"


def _ref(ws, name):
    if not NAME.fullmatch(name):
        raise DrafterError("reference name must be kebab-case")
    dir = _reference_root(ws) / name
    path = _original(dir)
    if path is None:
        raise DrafterError("reference %r does not exist" % name)
    return dir, path


def _slug(value):
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "reference"


def list_refs(ws):
    root = _reference_root(ws)
    if not root.is_dir():
        return []
    result = []
    for dir in sorted(root.iterdir()):
        if not dir.is_dir() or not NAME.fullmatch(dir.name):
            continue
        path = _original(dir)
        if path is None:
            continue
        fmt = _format(path)
        pages = sorted(p.name for p in (dir / PAGES).glob("*.png"))
        facts = (dir / "facts.json").is_file()
        result.append({"name": dir.name, "dir": str(dir), "original": path.name, "format": fmt,
                       "pages": pages, "facts": facts, "analysis": (dir / "ANALYSIS.md").is_file(),
                       "pdf": CONVERTED if (dir / CONVERTED).is_file() else None,
                       "status": ("prepared" if facts and (pages or fmt == "pdf"
                                                           or (fmt == "presentation" and (dir / CONVERTED).is_file()))
                                  else "direct" if fmt == "other" else "added")})
    return result


def add_refs(ws, inputs, name=None, pack=None, group=False, warnings=None):
    if pack is not None and (inputs or group):
        raise DrafterError("--pack cannot be combined with files or --group")
    if pack is None and not inputs:
        raise DrafterError("ref add needs files or --pack")
    if group and not name:
        raise DrafterError("--group requires --name")
    if name is not None and not NAME.fullmatch(name):
        raise DrafterError("--name must be kebab-case")
    sources = []
    for value in inputs:
        path = Path(value).expanduser()
        if path.is_file() or path.is_dir():
            sources.append((path.resolve(), None))
        elif urlsplit(value).scheme in ("http", "https") and urlsplit(value).netloc:
            sources.append((None, value))
        else:
            raise DrafterError("reference file does not exist: " + value)
    if group and any(not path or not path.is_file() or path.suffix.lower() not in IMAGE
                     for path, _ in sources):
        raise DrafterError("--group accepts only image files")
    if pack is not None:
        selected, notes = packs.lookup(pack)
        if warnings is not None:
            warnings.extend(notes)
        name = name or pack
    if group or pack is not None:
        sources = [(None, None)]
    added = []
    root = _reference_root(ws)
    with file_lock(ws.runtime_dir / "references.lock"):
        root.mkdir(exist_ok=True)
        for source, url in sources:
            base = name or _slug(source.stem if source else urlsplit(url).hostname or "reference")
            target = root / base
            index = 1
            while target.exists():
                index += 1
                target = root / ("%s-%d" % (base, index))
            with tempfile.TemporaryDirectory(prefix=".add-", dir=str(root)) as tmp:
                stage = Path(tmp) / "reference"
                stage.mkdir()
                if pack is not None:
                    try:
                        packs.snapshot(selected, stage / "original.pack")
                    except OSError as exc:
                        raise DrafterError("cannot copy style pack: " + packs.line(exc), 1)
                elif group:
                    folder = stage / "original.images"
                    folder.mkdir()
                    for i, value in enumerate(inputs, 1):
                        path = Path(value).expanduser()
                        shutil.copyfile(path, folder / ("%03d%s" % (i, path.suffix)))
                    write_json_atomic(stage / "image-names.json", [Path(value).name for value in inputs])
                elif url:
                    write_text_atomic(stage / "original.url", url + "\n")
                elif source.is_dir() and source.suffix.lower() not in SLIDES:
                    is_html = any(p.is_file() and p.suffix.lower() in HTML for p in source.iterdir())
                    shutil.copytree(source, stage / ("original.folder" if is_html else "original.dir"), symlinks=True)
                elif source.is_dir():
                    shutil.copytree(source, stage / ("original" + source.suffix.lower()), symlinks=True)
                else:
                    shutil.copy2(source, stage / ("original" + (source.suffix.lower() or ".file")))
                replace(str(stage), str(target))
            added.append(target.name)
    return [r for r in list_refs(ws) if r["name"] in added]


PDF_NOTE = "agents read PDFs directly; no page images are made"


def image_size(path):
    return render.image_size(Path(path))


def _pdf_facts(original):
    """Page count, page sizes and embedded font names (separate process, 30 s, 100 MB; DESIGN §14.4)."""
    from .pdf import reference_facts
    return reference_facts(original)


def _html_entry(path):
    if path.is_file():
        return path
    for name in ("index.html", "index.htm"):
        if (path / name).is_file():
            return path / name
    candidates = [p for p in path.iterdir() if p.is_file() and p.suffix.lower() in HTML]
    if len(candidates) != 1:
        raise DrafterError("HTML reference folder needs index.html or a single HTML file: %s" % path)
    return candidates[0]


def _pptx_facts(original):
    deco = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    presentation = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    data = {"theme_colors": {}, "theme_fonts": {}, "slide_layouts": []}
    try:
        with zipfile.ZipFile(original) as z:
            if "ppt/theme/theme1.xml" in z.namelist():
                xml = ElementTree.fromstring(z.read("ppt/theme/theme1.xml"))
                colors = xml.find(".//" + deco + "clrScheme")
                for color in colors if colors is not None else ():
                    leaf = next(iter(color), None)
                    if leaf is not None:
                        name = color.tag.split("}")[-1]
                        data["theme_colors"][name] = leaf.get("lastClr") or leaf.get("val")
                for role in ("majorFont", "minorFont"):
                    font = xml.find(".//" + deco + role)
                    if font is not None:
                        data["theme_fonts"][role] = {name: node.get("typeface", "")
                                                     for name in ("latin", "ea", "cs")
                                                     for node in [font.find(deco + name)] if node is not None}
            for path in sorted(z.namelist()):
                if re.fullmatch(r"ppt/slideLayouts/slideLayout\d+\.xml", path):
                    xml = ElementTree.fromstring(z.read(path))
                    slide = xml.find(presentation + "cSld")
                    name = (slide.get("name") if slide is not None else None) or xml.get("matchingName")
                    if name:
                        data["slide_layouts"].append(name)
    except (zipfile.BadZipFile, ElementTree.ParseError) as exc:
        raise DrafterError("cannot read PowerPoint metadata: %s" % exc, 1)
    return data


def _prepare_images(original, pages, width, facts):
    is_pack = facts["format"] == "pack"
    if is_pack:
        data = json.loads((original / "pack.json").read_text(encoding="utf-8"))
        facts.update({k: data[k] for k in ("slug", "track", "source", "commit", "license")})
        entries = data["pages"]
        facts["pages"] = []
    else:
        names = json.loads((original.parent / "image-names.json").read_text(encoding="utf-8"))
        entries = [{"file": "%03d%s" % (i, Path(name).suffix), "source_name": name}
                   for i, name in enumerate(names, 1)]
        facts["images"] = []
    for index, entry in enumerate(entries, 1):
        dest = pages / ("p%02d.png" % index)
        source = packs.checked_file(original, entry["file"])
        result = render.image_fit(source, dest, 1280 if is_pack else width, enlarge=not is_pack)
        record = dict(entry, file=dest.name,
                      size_px={"width": result["source_width"], "height": result["source_height"]},
                      prepared_size_px={"width": result["width"], "height": result["height"]})
        facts["pages" if is_pack else "images"].append(record)


def prep_refs(ws, name=None):
    refs = [name] if name else [r["name"] for r in list_refs(ws)]
    messages = []
    with file_lock(ws.runtime_dir / "references.lock", timeout=600):
        for ref in refs:
            dir, original = _ref(ws, ref)
            fmt = _format(original)
            if fmt == "other":
                messages.append("%s: agent analyzes directly" % ref)
                continue
            with tempfile.TemporaryDirectory(prefix=".prep-", dir=dir) as tmp:
                stage = Path(tmp)
                pages = stage / PAGES
                pages.mkdir()
                facts = {"format": fmt}
                note = ""
                if fmt == "pack" or original.name == "original.images":
                    try:
                        _prepare_images(original, pages, ws.width, facts)
                    except (OSError, ValueError, KeyError, TypeError) as exc:
                        raise DrafterError("invalid image reference: %s" % exc)
                elif fmt == "image":
                    dest = pages / "p01.png"
                    r = render.image_fit(original, dest, ws.width, enlarge=True)
                    facts.update(size_px={"width": r["source_width"], "height": r["source_height"]},
                                 prepared_size_px={"width": r["width"], "height": r["height"]})
                elif fmt == "pdf":
                    facts.update(_pdf_facts(original))
                    note = "; %s (%s)" % (PDF_NOTE, original.name)
                elif fmt == "html":
                    source = _html_entry(original)
                    root = original if original.is_dir() else dir
                    facts.update(render.reference_html(source, pages, ws.width, ws.height, root))
                else:
                    if original.suffix.lower() == ".pptx":
                        facts.update(_pptx_facts(original))
                    try:
                        pdf, converter = convert_presentation(original, stage)
                    except DrafterError as exc:
                        if facts.get("theme_colors") or facts.get("theme_fonts"):
                            write_json_atomic(dir / "facts.json", facts)  # theme facts still help (DESIGN §13)
                        raise exc
                    facts.update(_pdf_facts(pdf), converter=converter, pdf=CONVERTED)
                    replace(str(pdf), str(dir / CONVERTED))
                    note = "; %s (%s)" % (PDF_NOTE, CONVERTED)
                dst = dir / PAGES
                new = {p.name for p in pages.glob("*.png")}
                overview = dir / "overview.png"
                if len(new) >= 3:
                    ordered = sorted(pages.glob("*.png"), key=lambda p: int(p.stem[1:]))
                    render.image_sheet(ordered, stage / overview.name, overview=True)
                    facts["overview"] = overview.name
                if new or dst.is_dir():
                    dst.mkdir(exist_ok=True)
                for path in pages.glob("*.png"):
                    replace(str(path), str(dst / path.name))
                for path in (dst.glob("*.png") if dst.is_dir() else []):
                    if PAGE.fullmatch(path.stem) and path.name not in new:
                        path.unlink()
                if "overview" in facts:
                    replace(str(stage / overview.name), str(overview))
                elif overview.is_file():
                    overview.unlink()
                write_json_atomic(dir / "facts.json", facts)
            if fmt in ("pdf", "presentation"):
                messages.append("%s: facts.json (%s pages)%s" % (ref, facts.get("pages", "?"), note))
            else:
                messages.append("%s: %d prepared page(s)" % (ref, len(new)))
                counts = facts.get("sections")
                if counts and counts["visible"] < counts["total"]:
                    messages.append("%s: %d of %d sections visible: ask the user for images or a PDF."
                                    % (ref, counts["visible"], counts["total"]))
    return [r for r in list_refs(ws) if r["name"] in refs], messages


def crop_ref(ws, name, page, rects=None, grid=None, inset=0):
    if not PAGE.fullmatch(page):
        raise DrafterError("reference page must be a prepared page like p01")
    if rects and grid:
        raise DrafterError("use either --rect or --grid, not both")
    if not rects and not grid:
        raise DrafterError("ref crop requires --rect or --grid")
    if inset and not grid:
        raise DrafterError("--inset is only for --grid")
    if inset < 0:
        raise DrafterError("--inset must be >= 0")
    with file_lock(ws.runtime_dir / "references.lock", timeout=120):
        dir, _ = _ref(ws, name)
        source = dir / PAGES / (page + ".png")
        if not source.is_file():
            raise DrafterError("no prepared page %s; run ref prep first" % page)
        width, height = image_size(source)
        values = []
        if grid:
            match = re.fullmatch(r"(\d+)\s*[x×]\s*(\d+)", str(grid).strip(), re.I)
            if not match:
                raise DrafterError("--grid must be CxR (e.g. 3x2)")
            cols, rows = int(match.group(1)), int(match.group(2))
            if cols < 1 or rows < 1:
                raise DrafterError("--grid columns and rows must be >= 1")
            for row in range(rows):
                y0 = round(row * height / rows)
                y1 = round((row + 1) * height / rows)
                for col in range(cols):
                    x0 = round(col * width / cols)
                    x1 = round((col + 1) * width / cols)
                    x = x0 + inset
                    y = y0 + inset
                    w = (x1 - x0) - 2 * inset
                    h = (y1 - y0) - 2 * inset
                    if w <= 0 or h <= 0:
                        raise DrafterError("--inset %d is too large for %dx%d grid cell" % (inset, x1 - x0, y1 - y0))
                    values.append((x, y, w, h))
        else:
            for rect in rects:
                if not re.fullmatch(r"\d+,\d+,\d+,\d+", rect):
                    raise DrafterError("--rect needs four integers x,y,w,h")
                x, y, w, h = map(int, rect.split(","))
                if w <= 0 or h <= 0 or x + w > width or y + h > height:
                    raise DrafterError("crop %s is outside the %dx%d image" % (rect, width, height))
                values.append((x, y, w, h))
        with tempfile.TemporaryDirectory(prefix=".crop-", dir=source.parent) as tmp:
            paths = [Path(tmp) / ("%s-%d.png" % (page, i)) for i in range(1, len(values) + 1)]
            render.image_crop(source, values, paths)
            for path in paths:
                replace(str(path), str(source.parent / path.name))
    return [str(source.parent / path.name) for path in paths]


def ref_prompt(ws, name):
    dir, path = _ref(ws, name)
    values = {"workspace": ws.root, "ref_dir": dir, "original": path, "ref_name": name,
              "width": ws.width, "height": ws.height, "drafter_py": DRAFTER_PY, "skill_root": SKILL_ROOT}
    template = (ASSETS / "prompts/ref-analysis.md").read_text(encoding="utf-8")
    block = ""
    if _format(path) == "pack":
        data = json.loads((path / "pack.json").read_text(encoding="utf-8"))
        values.update(pack_dir=path, pack_name=data["display_name"], pack_track=data["track"])
        block = render_template(ASSETS / "prompts/ref-analysis-pack.md", values).strip()
    else:
        template = re.sub(r"(?m)^[ \t]*{{pack_block}}[ \t]*\n", "", template)
    return render_text(template, values).replace("{{pack_block}}", block)
