"""Read external style catalogs and snapshot their data without running pack code."""
from __future__ import annotations

from difflib import get_close_matches
import json
from pathlib import Path
import re
import shutil
import subprocess

from .library import NAME
from .shared import shared_home
from .util import DrafterError, file_lock, write_json_atomic

TRACKS = ("ppt", "deck", "web")
FILES = ("prompt.md", "tokens.json", "meta.yaml")


def line(value):
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", "", " ".join(str(value).splitlines()))


def checked_file(root, relative):
    if not isinstance(relative, str):
        raise ValueError("invalid path")
    path = Path(relative)
    if path.anchor or ".." in path.parts:
        raise ValueError("unsafe path: " + relative)
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("outside source: " + relative)
    if not resolved.is_file():
        raise ValueError("missing file: " + relative)
    return resolved


def _catalog(root):
    data = json.loads(checked_file(root, "catalog.json").read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 2 or not isinstance(data.get("packs"), list):
        raise ValueError("expected catalog.json version 2 with a packs list")
    return data["packs"]


def _sources():
    path = shared_home() / "packs.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        sources = data["sources"]
        if data["format_version"] != 1 or not isinstance(sources, list) or not all(
                isinstance(s, str) and Path(s).is_absolute() for s in sources):
            raise ValueError("invalid registry")
        return sources
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise DrafterError("invalid packs.json: " + line(exc))


def _entry(root, item):
    if not isinstance(item, dict):
        raise ValueError("expected object")
    for key in ("slug", "track", "display_name", "summary", "status"):
        if not isinstance(item.get(key), str) or not line(item[key]).strip():
            raise ValueError("missing or invalid " + key)
    slug = item["slug"]
    if not NAME.fullmatch(slug) or item["track"] not in TRACKS:
        raise ValueError("invalid slug or track")
    if not isinstance(item.get("axes"), dict) or not item["axes"]:
        raise ValueError("missing axes")
    pages = item.get("pages")
    if not isinstance(pages, list) or not pages:
        raise ValueError("missing pages")
    folder = Path("design-packs") / slug
    files = {name: checked_file(root, str(folder / name)) for name in FILES}
    images = []
    for page in pages:
        if not isinstance(page, dict) or not page.get("img"):
            raise ValueError("missing pages[].img")
        first = checked_file(root, page["img"])
        paths = page.get("imgs", [page["img"]])
        if not isinstance(paths, list) or not paths:
            raise ValueError("invalid imgs")
        for relative in paths:
            image = checked_file(root, relative)
            if image.suffix.lower() != ".webp":
                raise ValueError("expected WebP image")
            images.append({"file": str(image), "id": line(page.get("id", "")),
                           "label": line(page.get("label", ""))})
        if images[-len(paths)]["file"] != str(first):
            raise ValueError("img must be the first image")
    preview = item.get("preview")
    if item.get("template"):
        template = Path(item["template"])
        if template.anchor or ".." in template.parts or not (root / template).resolve().is_relative_to(root):
            raise ValueError("unsafe template path")
    license_path = root / "LICENSE"
    return {"slug": slug, "track": item["track"], "display_name": line(item["display_name"]),
            "summary": line(item["summary"]), "family": line(item.get("family", "")),
            "axes": {line(k): line(v) for k, v in item["axes"].items()},
            "source": str(root), "preview": str(checked_file(root, preview)) if preview else None,
            "pages": images, "page_count": len(pages), "files": files,
            "license": checked_file(root, "LICENSE") if license_path.exists() or license_path.is_symlink() else None}


def _read():
    found, sources, warnings = {}, [], []
    for source in _sources():
        root = Path(source)
        info = {"path": source, "exists": root.is_dir(), "count": 0}
        sources.append(info)
        try:
            if root.resolve() != root:
                raise ValueError("source path changed")
            items = _catalog(root)
        except (OSError, ValueError, RuntimeError, RecursionError) as exc:
            warnings.append(line("%s: %s" % (root, exc)))
            continue
        for item in items:
            if isinstance(item, dict) and item.get("status") and item["status"] != "pass":
                continue
            try:
                pack = _entry(root, item)
            except (OSError, ValueError, TypeError, RuntimeError) as exc:
                warnings.append(line("%s: %s: %s" % (root, item.get("slug") if isinstance(item, dict) else item, exc)))
                continue
            info["count"] += 1
            slug = pack["slug"]
            if slug in found:
                warnings.append(line("duplicate %s in %s; using %s" % (slug, root, found[slug]["source"])))
            else:
                found[slug] = pack
    return found, sources, warnings


def _commit(root):
    if not (root / ".git").exists() or (root / ".git").is_symlink():
        return None
    try:
        result = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "HEAD"],
                                capture_output=True, timeout=3)
        value = result.stdout.strip()
        if result.returncode == 0 and re.fullmatch(b"[0-9a-f]{40}|[0-9a-f]{64}", value):
            return value.decode("ascii")
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def lookup(slug):
    found, _, warnings = _read()
    if slug not in found:
        matches = get_close_matches(slug, found, n=3) or list(found)[:3]
        message = "unknown pack: " + line(slug)
        if matches:
            message += "; try " + ", ".join(matches)
        raise DrafterError(message, data={"warnings": warnings})
    pack = found[slug]
    pack["commit"] = _commit(Path(pack["source"]))
    return pack, warnings


def snapshot(pack, dest):
    pages = dest / "pages"
    pages.mkdir(parents=True)
    for name, path in pack["files"].items():
        shutil.copyfile(path, dest / name)
    if pack["license"]:
        shutil.copyfile(pack["license"], dest / "LICENSE")
    data = {key: pack[key] for key in ("slug", "track", "display_name", "summary", "axes", "source", "commit")}
    data.update(format_version=1, license="LICENSE" if pack["license"] else None, pages=[])
    for index, page in enumerate(pack["pages"], 1):
        name = "pages/p%02d.webp" % index
        shutil.copyfile(page["file"], dest / name)
        data["pages"].append(dict(page, file=name))
    write_json_atomic(dest / "pack.json", data)


def _change(action, folder):
    root = Path(folder).expanduser().resolve()
    path = shared_home() / "packs.json"
    if action == "add":
        try:
            _catalog(root)
        except (OSError, ValueError, RuntimeError) as exc:
            raise DrafterError("invalid catalog: " + line(exc))
    with file_lock(path.with_suffix(".lock")):
        sources = _sources()
        if action == "add" and str(root) in sources:
            message = "already registered"
        else:
            if action == "add":
                sources.append(str(root))
                message = "registered"
            elif str(root) in sources:
                sources.remove(str(root))
                message = "removed"
            else:
                raise DrafterError("source is not registered")
            write_json_atomic(path, {"format_version": 1, "sources": sources})
    return {"sources": sources}, [message + " " + line(root)], 0


def _fonts(path):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for index, value in enumerate(lines):
        if value.strip() == "fonts:":
            result = []
            for row in lines[index + 1:]:
                if row and not row[0].isspace():
                    break
                result.append(re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", row))
            return result
    return []


def command(args):
    if args.action == "source" and args.operation != "list":
        return _change(args.operation, args.folder)
    if args.action == "show":
        pack, warnings = lookup(args.slug)
        try:
            pack["fonts"] = _fonts(pack.pop("files")["meta.yaml"])
        except OSError as exc:
            raise DrafterError("cannot read fonts: " + line(exc))
        pack["license"] = str(pack["license"]) if pack["license"] else None
        lines = [pack["display_name"], pack["summary"], line(pack["axes"]),
                 "%s · %s" % (line(pack["source"]), pack["commit"] or "-"),
                 "preview: " + line(pack["preview"]), "%d pages" % pack["page_count"]]
        lines.extend("%s %s %s" % (p["id"], p["label"], line(p["file"])) for p in pack["pages"])
        data = {"pack": pack}
        lines.extend(pack["fonts"])
    else:
        found, sources, warnings = _read()
        if args.action == "source":
            data = {"sources": sources}
            lines = ["%s · %s · %d packs" % (line(s["path"]), "present" if s["exists"] else "missing",
                                            s["count"]) for s in sources]
        else:
            rows = []
            for pack in found.values():
                if args.track and args.track != pack["track"]:
                    continue
                search = " ".join(str(pack[k]) for k in ("display_name", "summary", "axes", "family")).casefold()
                if all(word in search for word in args.text.casefold().split()):
                    rows.append({k: pack[k] for k in ("slug", "display_name", "track", "axes", "summary", "family")})
            data = {"packs": rows}
            lines = ["%s · %s · %s · %s · %s" % (p["slug"], p["display_name"], p["track"],
                                                 p["axes"], p["summary"]) for p in rows]
        if not sources:
            lines = ["Register a source with pack source add <folder>"]
            data["message"] = lines[0]
    data["warnings"] = warnings
    return data, lines + ["warning: " + w for w in warnings], 0
