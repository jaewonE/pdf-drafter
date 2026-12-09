"""Collect immutable style references and prepare local page images and facts."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unicodedata
from urllib.parse import urlsplit
from uuid import uuid4
from xml.etree import ElementTree
import zipfile

from . import render
from .brief import render_template
from .library import NAME
from .util import ASSETS, DRAFTER_PY, SKILL_ROOT, DrafterError, file_lock, write_json_atomic, write_text_atomic

IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif", ".gif", ".tif", ".tiff", ".bmp", ".avif"}
SLIDES = {".ppt", ".pptx", ".key"}
HTML = {".html", ".htm"}
PAGE = re.compile(r"p\d{2,}")
PAGES = "pages"
NO_CONVERTER = ("No PowerPoint, Keynote or LibreOffice converter is installed. "
                "Please export the presentation to PDF and add that PDF as a reference.")


def _reference_root(ws):
    return ws.root / "references"


def _original(dir):
    if (dir / "original.html").is_file():
        return dir / "original.html"
    return next(iter(sorted(dir.glob("original.*"))), None)


def _format(path):
    if path.suffix.lower() in IMAGE:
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
                       "status": "prepared" if facts and pages else "direct" if fmt == "other" else "added"})
    return result


def add_refs(ws, inputs, name=None):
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
                if url:
                    write_text_atomic(stage / "original.url", url + "\n")
                elif source.is_dir() and source.suffix.lower() not in SLIDES:
                    is_html = any(p.is_file() and p.suffix.lower() in HTML for p in source.iterdir())
                    shutil.copytree(source, stage / ("original.folder" if is_html else "original.dir"), symlinks=True)
                elif source.is_dir():
                    shutil.copytree(source, stage / ("original" + source.suffix.lower()), symlinks=True)
                else:
                    shutil.copy2(source, stage / ("original" + (source.suffix.lower() or ".file")))
                os.replace(stage, target)
            added.append(target.name)
    return [r for r in list_refs(ws) if r["name"] in added]


def _run(args, label, timeout=120):
    try:
        proc = subprocess.run([str(x) for x in args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DrafterError("%s failed: %s" % (label, exc))
    if proc.returncode:
        raise DrafterError("%s failed: %s" % (label, (proc.stderr or proc.stdout).strip()[-1600:]))
    return proc.stdout


def image_size(path):
    result = _run(["/usr/bin/sips", "-g", "pixelWidth", "-g", "pixelHeight", path], "read image size")
    w = re.search(r"pixelWidth:\s*(\d+)", result)
    h = re.search(r"pixelHeight:\s*(\d+)", result)
    if not w or not h:
        raise DrafterError("could not read image size: %s" % path)
    return int(w[1]), int(h[1])


def _pdf_pages(ws, original, pages):
    info = render.inspect(original)
    if not info.get("ok") or not info.get("pages"):
        raise DrafterError("cannot inspect reference PDF: %s" % info.get("error", original), 1)
    for number in range(1, info["pages"] + 1):
        dest = pages / ("p%02d.png" % number)
        result = render.run_helper(["raster", str(original), "--out", str(dest), "--width", str(ws.width),
                                    "--page", str(number)])
        if not result.get("ok"):
            raise DrafterError(result.get("error", "cannot rasterize PDF page %d" % number), 1)
    return {"page_sizes_pt": info["page_sizes_pt"],
            "fonts": sorted({f["name"] for f in info["fonts"] if f.get("embedded")})}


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


POWERPOINT = '''on run argv
  set sourceFile to POSIX file (item 1 of argv)
  set targetFile to item 2 of argv
  set sourceName to item 3 of argv
  tell application id "com.microsoft.Powerpoint"
    open sourceFile
    set deck to missing value
    repeat with candidate in presentations
      if (full name of candidate) ends with sourceName then
        set deck to contents of candidate
        exit repeat
      end if
    end repeat
    if deck is missing value then error "PowerPoint could not identify its conversion copy."
    try
      save deck in targetFile as save as PDF
    on error messageText number errorNumber
      close deck saving no
      error messageText number errorNumber
    end try
    close deck saving no
  end tell
end run
'''
KEYNOTE = '''on run argv
  set sourceFile to POSIX file (item 1 of argv)
  set targetFile to POSIX file (item 2 of argv)
  tell application id "com.apple.iWork.Keynote"
    set deck to open sourceFile
    try
      export deck to targetFile as PDF
    on error messageText number errorNumber
      close deck saving no
      error messageText number errorNumber
    end try
    close deck saving no
  end tell
end run
'''


def _convert_presentation(original, stage):
    opts = []
    for label, identifier, script in (("PowerPoint", "com.microsoft.Powerpoint", POWERPOINT),
                                      ("Keynote", "com.apple.iWork.Keynote", KEYNOTE)):
        if label == "PowerPoint" and original.suffix.lower() == ".key":
            continue
        if render.run_helper(["app-path", identifier]).get("path"):
            opts.append((label, script))
    soffice = shutil.which("soffice")
    bundled = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    if soffice or bundled.is_file():
        opts.append(("LibreOffice", soffice or str(bundled)))
    if not opts:
        raise DrafterError(NO_CONVERTER)
    errors = []
    target = stage / "converted.pdf"
    # Open a disposable copy so conversion never saves or closes a user's
    # already-open original.
    source = stage / ("reference-" + uuid4().hex + original.suffix)
    if original.is_dir():
        shutil.copytree(original, source)
    else:
        shutil.copy2(original, source)
    for label, command in opts:
        try:
            if label == "LibreOffice":
                _run([command, "-env:UserInstallation=" + (stage / "lo-profile").as_uri(),
                      "--headless", "--convert-to", "pdf", "--outdir", stage, source], label, 240)
                converted = stage / source.with_suffix(".pdf").name
                if converted.is_file():
                    os.replace(converted, target)
            else:
                script = stage / "convert.applescript"
                write_text_atomic(script, command)
                _run(["/usr/bin/osascript", script, source, target, source.name], label, 240)
            if target.is_file():
                return target, label
            errors.append(label + " did not produce a PDF")
        except DrafterError as exc:
            errors.append(exc.message)
        target.unlink(missing_ok=True)
    raise DrafterError("Presentation conversion failed. Please export it to PDF. " + " / ".join(errors))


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
                if fmt == "image":
                    dest = pages / "p01.png"
                    width, height = image_size(original)
                    _run(["/usr/bin/sips", "-s", "format", "png", "--resampleWidth", str(ws.width), original,
                          "--out", dest], "prepare image")
                    w, h = image_size(dest)
                    facts.update(size_px={"width": width, "height": height}, prepared_size_px={"width": w, "height": h})
                elif fmt == "pdf":
                    facts.update(_pdf_pages(ws, original, pages))
                elif fmt == "html":
                    source = _html_entry(original)
                    root = original if original.is_dir() else dir
                    result = render.run_helper(["render", "--html", str(source), "--out", str(pages),
                                                "--width", str(ws.width), "--height", str(ws.height),
                                                "--root", str(root), "--reference", str(ASSETS / "reference.js"),
                                                "--timeout", "90"], timeout=120)
                    if not result.get("ok"):
                        raise DrafterError(result.get("error", "could not render HTML reference"), 1)
                    facts.update({k: v for k, v in result.items() if k not in ("ok", "_exit")})
                else:
                    if original.suffix.lower() == ".pptx":
                        facts.update(_pptx_facts(original))
                    pdf, converter = _convert_presentation(original, stage)
                    facts.update(_pdf_pages(ws, pdf, pages), converter=converter)
                dst = dir / PAGES
                dst.mkdir(exist_ok=True)
                new = {p.name for p in pages.glob("*.png")}
                for path in pages.glob("*.png"):
                    os.replace(path, dst / path.name)
                for path in dst.glob("*.png"):
                    if PAGE.fullmatch(path.stem) and path.name not in new:
                        path.unlink()
                write_json_atomic(dir / "facts.json", facts)
            messages.append("%s: %d prepared page(s)" % (ref, len(new)))
    return [r for r in list_refs(ws) if r["name"] in refs], messages


def crop_ref(ws, name, page, rects):
    if not PAGE.fullmatch(page):
        raise DrafterError("reference page must be a prepared page like p01")
    with file_lock(ws.runtime_dir / "references.lock", timeout=120):
        dir, _ = _ref(ws, name)
        source = dir / PAGES / (page + ".png")
        if not source.is_file():
            raise DrafterError("no prepared page %s; run ref prep first" % page)
        width, height = image_size(source)
        values = []
        for rect in rects:
            if not re.fullmatch(r"\d+,\d+,\d+,\d+", rect):
                raise DrafterError("--rect needs four integers x,y,w,h")
            x, y, w, h = map(int, rect.split(","))
            if w <= 0 or h <= 0 or x + w > width or y + h > height:
                raise DrafterError("crop %s is outside the %dx%d image" % (rect, width, height))
            values.append((x, y, w, h))
        paths = []
        with tempfile.TemporaryDirectory(prefix=".crop-", dir=source.parent) as tmp:
            for i, (x, y, w, h) in enumerate(values, start=1):
                path = Path(tmp) / ("%s-%d.png" % (page, i))
                _run(["/usr/bin/sips", "-c", h, w, "--cropOffset", y, x, source, "--out", path], "crop image")
                paths.append(path)
            for path in paths:
                os.replace(path, source.parent / path.name)
    return [str(source.parent / path.name) for path in paths]


def ref_prompt(ws, name):
    dir, path = _ref(ws, name)
    return render_template(ASSETS / "prompts/ref-analysis.md",
                           {"workspace": ws.root, "ref_dir": dir, "original": path, "ref_name": name,
                            "width": ws.width, "height": ws.height, "drafter_py": DRAFTER_PY, "skill_root": SKILL_ROOT})
