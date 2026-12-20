"""Global shared libraries (d4.0, DESIGN §18): create, adopt, release, use, update, edit marks, usage examples.

Layout: <home>/libraries/<name>/ is an ordinary library working folder ("kind": "library") with
releases/<rev>/ (finished versions) and usage/ (past pages that used it). A project is "pinned" to one
release: its library/ is a copy of releases/<rev>/ and nobody edits it.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import SHARED_FORMAT, css
from .util import (DrafterError, EXIT_CHECK, EXIT_USAGE, file_lock, now_iso, read_json, replace, rel_posix, stamp,
                   unique_stamp, write_json_atomic, write_text_atomic)
from .workspace import CONFIG, DEFAULT_CHECKS, Workspace, parse_size

NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
IGNORED_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}
RELEASE_EXCLUDE_TOP = {".history", "sheets", "requests", "UI_LOG.md", "usage", "releases"}
MANIFEST = "release.json"
EDIT_MARK = "edit.json"


# ---------- locations ----------

def shared_home() -> Path:
    """PDF_DRAFTER_HOME or ~/.pdf-drafter. Never created by read-only commands."""
    env = os.environ.get("PDF_DRAFTER_HOME")
    return Path(env).expanduser() if env else Path.home() / ".pdf-drafter"


def libraries_dir() -> Path:
    return shared_home() / "libraries"


def check_name(name: str) -> str:
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise DrafterError("library name must be kebab-case (lowercase letters, digits, hyphens): %r" % (name,))
    return name


def library_root(name: str) -> Path:
    return libraries_dir() / check_name(name)


def library_name(ws: Workspace) -> str:
    if ws.is_pinned:
        return ws.library_source["name"]
    return ws.root.name


def _ignored(rel: str) -> bool:
    return Path(rel).name in IGNORED_FILES


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_files(root: Path, exclude_top=()) -> List[str]:
    """Relative POSIX paths of every file under root (sorted), skipping OS litter."""
    out = []
    for dirpath, dirnames, filenames in os.walk(str(root)):
        rel_dir = Path(dirpath).relative_to(root)
        if rel_dir == Path("."):
            dirnames[:] = [d for d in dirnames if d not in exclude_top]
            filenames = [f for f in filenames if f not in exclude_top]
        for f in filenames:
            rel = (rel_dir / f).as_posix()
            if not _ignored(rel):
                out.append(rel)
    return sorted(out)


def _prompt_file(rel: str) -> bool:
    return rel.endswith("PROMPT.md")


def release_files(library_dir: Path) -> List[str]:
    return [r for r in tree_files(library_dir, RELEASE_EXCLUDE_TOP) if not _prompt_file(r)
            and not r.startswith("previews/") and r != MANIFEST]


# ---------- releases ----------

def read_manifest(release_dir: Path) -> dict:
    path = release_dir / MANIFEST
    try:
        data = read_json(path)
    except (OSError, ValueError):
        raise DrafterError("%s is missing or not valid JSON" % path, EXIT_CHECK)
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict) or not isinstance(data.get("release"), str):
        raise DrafterError("%s is not a release manifest" % path, EXIT_CHECK)
    return data


def list_releases(lib_root: Path) -> List[dict]:
    """Manifests of every complete release, oldest first (by created, then name)."""
    base = lib_root / "releases"
    out = []
    if base.is_dir():
        for d in base.iterdir():
            if d.is_dir() and not d.name.startswith("."):
                try:
                    m = read_manifest(d)
                except DrafterError:
                    continue
                out.append(m)
    out.sort(key=lambda m: (str(m.get("created") or ""), m["release"]))
    return out


def latest_release(lib_root: Path) -> Optional[str]:
    rels = list_releases(lib_root)
    return rels[-1]["release"] if rels else None


def verify_tree(directory: Path, manifest: dict) -> dict:
    """Compare a folder with a manifest: {changed, missing, extra} (relative paths)."""
    expected = manifest["files"]
    actual = [r for r in tree_files(directory) if r != MANIFEST]
    changed, missing = [], []
    for rel, digest in expected.items():
        p = directory / rel
        if not p.is_file():
            missing.append(rel)
        elif sha256_file(p) != digest:
            changed.append(rel)
    extra = [r for r in actual if r not in expected]
    return {"changed": sorted(changed), "missing": sorted(missing), "extra": sorted(extra)}


def _problems(diff: dict) -> bool:
    return bool(diff["changed"] or diff["missing"] or diff["extra"])


def _hash_all(directory: Path, rels: List[str]) -> Dict[str, str]:
    return {r: sha256_file(directory / r) for r in rels}


def _copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(src), str(dst))


def _titles_for_previews(ws: Workspace, catalog: dict) -> List[dict]:
    names = {i["id"]: i["name"] for i in catalog["items"]}
    names.update((t, t) for t in catalog["themes"])
    from .sheets import BASE
    out = []
    for sheet in ws.sheet_ids():
        png = ws.attempt_dir(sheet, BASE) / "out" / "page.png"
        meta, _ = ws.read_meta(sheet, BASE)
        ids = meta.get("sheet_items") or []
        if not png.is_file() or not ids:
            continue
        from .ids import page_group
        out.append({"sheet": sheet, "group": page_group(sheet), "title": meta.get("title") or sheet,
                    "items": [{"id": i, "name": names.get(i, "")} for i in ids], "_png": png})
    return out


def _snapshot_reasons(ws: Workspace, since: Optional[str]) -> List[str]:
    """`- snapshot: <reason>` lines of UI_LOG.md newer than `since` (ISO time)."""
    path = ws.ui_log_path
    if not path.is_file():
        return []
    lim = _parse_time(since) if since else None
    out, cur = [], None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^## (\S+) · rev ", line)
        if m:
            cur = _parse_time(m.group(1))
            continue
        if line.startswith("- snapshot: ") and cur is not None and (lim is None or cur > lim):
            out.append(line[len("- snapshot: "):].strip())
    return out


def _parse_time(text) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(text))
    except (TypeError, ValueError):
        return None


def release_library(ws: Workspace, note: str = "", by: str = "direct", take_over: bool = False) -> dict:
    """`lib release`: check, then copy the finished state of the current rev to releases/<rev>/."""
    from .library import check_catalog, generate, load_catalog
    if not ws.is_library:
        raise DrafterError("lib release runs in a shared library working folder (see `lib create`)", EXIT_USAGE)
    with edit_guard(ws, by, take_over, "release", write=False):
        with file_lock(ws.runtime_dir / "config.lock", timeout=120):
            catalog = load_catalog(ws)
            warnings, info = [], []
            errors = check_catalog(ws, catalog, warnings, info)
            if errors:
                raise DrafterError("lib check failed; fix these, then release again:\n  " + "\n  ".join(errors),
                                   EXIT_CHECK, {"errors": errors})
            generate(ws, catalog)
            rev = catalog["rev"]
            rel_dir = ws.root / "releases" / rev
            files = release_files(ws.library_dir)
            hashes = _hash_all(ws.library_dir, files)
            if rel_dir.is_dir():
                old = read_manifest(rel_dir)
                if {k: v for k, v in old["files"].items() if not k.startswith("previews/")} != hashes:
                    raise DrafterError(
                        "release %s already exists with different content: run `lib snapshot --reason \"<why>\"` "
                        "first (it starts a new rev), then release" % rev, EXIT_CHECK)
                clear_edit_mark(ws)
                return {"release": rev, "created": False, "path": str(rel_dir), "warnings": warnings,
                        "note": "release %s already exists with the same content; nothing to do" % rev}
            previous = list_releases(ws.root)
            prev = previous[-1] if previous else None
            previews = _titles_for_previews(ws, catalog)
            tmp = ws.root / "releases" / (".tmp-%s-%d" % (stamp(), os.getpid()))
            shutil.rmtree(str(tmp), ignore_errors=True)
            try:
                for rel in files:
                    _copy_file(ws.library_dir / rel, tmp / rel)
                prev_entries = []
                for p in previews:
                    dst = tmp / "previews" / (p["sheet"] + ".png")
                    _copy_file(p.pop("_png"), dst)
                    prev_entries.append(dict(p, png="previews/%s.png" % p["sheet"]))
                all_hashes = dict(hashes)
                for e in prev_entries:
                    all_hashes[e["png"]] = sha256_file(tmp / e["png"])
                manifest = {"format_version": 1, "name": library_name(ws), "release": rev, "created": now_iso(),
                            "size": {"width": ws.width, "height": ws.height}, "lang": ws.lang,
                            "note": (note or "").strip(), "previous": prev["release"] if prev else None,
                            "reasons": _snapshot_reasons(ws, prev.get("created") if prev else None),
                            "files": dict(sorted(all_hashes.items())), "previews": prev_entries}
                write_json_atomic(tmp / MANIFEST, manifest)
                replace(str(tmp), str(rel_dir))
            except BaseException:
                shutil.rmtree(str(tmp), ignore_errors=True)
                raise
            clear_edit_mark(ws)
    return {"release": rev, "created": True, "path": str(rel_dir), "warnings": warnings, "note": manifest["note"],
            "previous": manifest["previous"], "files": len(files), "previews": len(prev_entries)}


# ---------- edit mark ----------

def _mark_path(ws: Workspace) -> Path:
    return ws.runtime_dir / EDIT_MARK


def read_edit_mark(ws: Workspace) -> Optional[dict]:
    if not ws.is_library:
        return None
    try:
        data = read_json(_mark_path(ws))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def clear_edit_mark(ws: Workspace) -> None:
    with contextlib.suppress(OSError):
        _mark_path(ws).unlink()


@contextlib.contextmanager
def edit_guard(ws: Workspace, by: str, take_over: bool, reason: str, write: bool = True):
    """Library folders only: refuse another owner's edit mark; leave this owner's mark after success."""
    if not ws.is_library:
        yield
        return
    by = (by or "direct").strip() or "direct"
    with file_lock(ws.runtime_dir / "edit.lock"):
        mark = read_edit_mark(ws)
        took = None
        if mark and mark.get("by") != by:
            if not take_over:
                raise DrafterError(
                    "this library is being edited by %s since %s (%s).\nWait for the release, or continue their "
                    "abandoned edit with --take-over (only after checking that session is gone)." % (
                        mark.get("by"), mark.get("since"), mark.get("reason") or "no reason given"), EXIT_USAGE,
                    {"editing": mark})
            took = mark
        yield
        if write:
            if took is not None or mark is None or mark.get("by") != by:
                write_json_atomic(_mark_path(ws), {"by": by, "since": now_iso(), "reason": reason})
            if took is not None:
                from .library import load_catalog, log_entry
                log_entry(ws, load_catalog(ws), "- take-over: edit mark of %s (since %s, %s) taken over by %s" % (
                    took.get("by"), took.get("since"), took.get("reason"), by))


# ---------- list / create ----------

def _library_summary(path: Path) -> dict:
    cfg = read_json(path / CONFIG)
    if cfg.get("kind") != "library":
        raise DrafterError("not a library working folder")
    cat = read_json(path / "library" / "library.json")
    rels = list_releases(path)
    counts: Dict[str, int] = {}
    for it in cat.get("items", []):
        counts[it.get("kind", "?")] = counts.get(it.get("kind", "?"), 0) + 1
    mark = None
    with contextlib.suppress(OSError, ValueError):
        mark = read_json(path / ".drafter" / EDIT_MARK)
    return {"name": path.name, "path": str(path), "title": cfg.get("title") or path.name,
            "size": cfg.get("size"), "latest": rels[-1]["release"] if rels else None, "releases": len(rels),
            "themes": list((cat.get("themes") or {}).keys()), "counts": counts, "editing": mark}


def list_libraries() -> dict:
    base = libraries_dir()
    libs, warnings = [], []
    if base.is_dir():
        for d in sorted(base.iterdir()):
            if not d.is_dir() or d.name.startswith("."):
                continue
            try:
                libs.append(_library_summary(d))
            except Exception as e:  # noqa: BLE001 - one broken folder must not hide the others
                warnings.append("%s: %s" % (d.name, e))
    return {"home": str(shared_home()), "libraries": libs, "warnings": warnings}


def _new_config(name: str, title: str, size: dict, lang: str) -> dict:
    return {"format_version": SHARED_FORMAT, "kind": "library", "title": title, "size": size, "lang": lang,
            "groups": {}, "exclude": [], "read_files": [], "checks": dict(DEFAULT_CHECKS),
            "visual_review": "user", "decks": {}, "library": {"enabled": True}, "gallery_mode": "live"}


def create_library(name: str, size: str, title: Optional[str], lang: str, theme: Optional[str] = None) -> dict:
    from . import state as st_mod
    from .library import scaffold
    check_name(name)
    if lang not in ("en", "ko"):
        raise DrafterError("--lang must be en or ko")
    w, h = parse_size(size)
    root = library_root(name)
    if root.exists():
        raise DrafterError("shared library %s already exists: %s" % (name, root))
    root.parent.mkdir(parents=True, exist_ok=True)
    tmp = root.parent / (".new-%s-%s" % (name, stamp()))
    try:
        tmp.mkdir()
        cfg = _new_config(name, title or name, {"width": w, "height": h}, lang)
        ws = Workspace(tmp, cfg)
        (tmp / "references").mkdir()
        write_json_atomic(tmp / "state.json", st_mod.empty_state())
        scaffold(ws, theme or name)
        write_json_atomic(tmp / CONFIG, cfg)
        replace(str(tmp), str(root))
    except BaseException:
        shutil.rmtree(str(tmp), ignore_errors=True)
        raise
    return {"name": name, "path": str(root), "size": cfg["size"], "lang": lang}


# ---------- adopt ----------

def adopt_library(name: str, source: Workspace) -> dict:
    """Copy a local library (and references) into the global home. The source is not touched."""
    from . import state as st_mod
    from .library import check_catalog, load_catalog
    check_name(name)
    if source.is_pinned or source.is_library:
        raise DrafterError("%s already uses a shared library; adopt a project with its own local library" % source.root)
    if not source.library_enabled or not (source.library_dir / "library.json").is_file():
        raise DrafterError("%s has no local design library" % source.root)
    root = library_root(name)
    if root.exists():
        raise DrafterError("shared library %s already exists: %s" % (name, root))
    catalog = load_catalog(source)
    outside = []
    for rel in catalog.get("required_files", []):
        try:
            inside = (source.root / rel).resolve().is_relative_to(source.library_dir.resolve())
        except (OSError, ValueError):
            inside = False
        if not inside:
            outside.append(rel)
    if outside:
        raise DrafterError("catalog required_files outside library/ cannot move to a shared library: "
                           + ", ".join(outside))
    root.parent.mkdir(parents=True, exist_ok=True)
    tmp = root.parent / (".new-%s-%s" % (name, stamp()))
    try:
        tmp.mkdir()
        # library/ without requests/, prompt files; .history, sheets and UI_LOG.md are kept (the original's memory)
        for rel in tree_files(source.library_dir, ("requests",)):
            if _prompt_file(rel):
                continue
            _copy_file(source.library_dir / rel, tmp / "library" / rel)
        (tmp / "library" / "requests").mkdir(exist_ok=True)
        if (source.root / "references").is_dir():
            for rel in tree_files(source.root / "references"):
                _copy_file(source.root / "references" / rel, tmp / "references" / rel)
        (tmp / "references").mkdir(exist_ok=True)
        # The title is the library's own name: a shared library carries no project names (library.md §11).
        cfg = _new_config(name, name, dict(source.config["size"]), source.lang)
        for key in ("checks", "ui_agent", "ui_visual_review", "round_defaults", "gallery_mode"):
            if key in source.config:
                cfg[key] = json.loads(json.dumps(source.config[key]))
        st = st_mod.empty_state()
        sheet_ids = set(source.sheet_ids())
        src_state = st_mod.load(source.root)
        st["selections"] = {k: v for k, v in src_state["selections"].items() if k in sheet_ids}
        st["superseded"] = {k: v for k, v in src_state["superseded"].items() if k in sheet_ids}
        write_json_atomic(tmp / "state.json", st)
        write_json_atomic(tmp / CONFIG, cfg)
        replace(str(tmp), str(root))
    except BaseException:
        shutil.rmtree(str(tmp), ignore_errors=True)
        raise
    res = {"name": name, "path": str(root), "released": None, "errors": [], "warnings": []}
    ws = Workspace.load(root)
    errors = check_catalog(ws, load_catalog(ws), res["warnings"])
    if errors:
        res["errors"] = errors
        return res
    rel = release_library(ws, note="adopted from %s" % source.root.name)
    res["released"] = rel["release"]
    return res


# ---------- use / update ----------

def _project_check(ws: Workspace, what: str) -> None:
    if ws.is_library:
        raise DrafterError("%s runs in a project, not in a library working folder" % what, EXIT_USAGE)


def _resolve_release(name: str, release: Optional[str]) -> Tuple[Path, dict, Path]:
    lib_root = library_root(name)
    if not lib_root.is_dir():
        raise DrafterError("shared library %s not found on this computer (%s). `lib list` shows what exists." % (
            name, lib_root), EXIT_USAGE)
    rel = release or latest_release(lib_root)
    if not rel:
        raise DrafterError("shared library %s has no release yet (run `lib release` there)" % name, EXIT_USAGE)
    rel_dir = lib_root / "releases" / rel
    if not rel_dir.is_dir():
        have = [m["release"] for m in list_releases(lib_root)]
        raise DrafterError("release %s of %s does not exist (have: %s)" % (rel, name, ", ".join(have) or "none"),
                           EXIT_USAGE)
    return lib_root, read_manifest(rel_dir), rel_dir


def _fetch_copy(rel_dir: Path, manifest: dict, tmp: Path) -> None:
    """Copy a release into tmp (every file) and verify the hashes there."""
    for rel in tree_files(rel_dir):
        _copy_file(rel_dir / rel, tmp / rel)
    diff = verify_tree(tmp, manifest)
    if _problems(diff):
        raise DrafterError("release %s is damaged (changed: %s; missing: %s; extra: %s); nothing was changed" % (
            manifest["release"], diff["changed"], diff["missing"], diff["extra"]), EXIT_CHECK)


def _used_names(ws: Workspace) -> dict:
    """Themes, templates and components used by the selected pages."""
    from . import state as st_mod
    from .sheets import fragment_facts
    st = st_mod.load(ws.root)
    used = {"themes": {}, "templates": {}, "components": {}}
    for page in ws.page_ids():
        aid = st_mod.selected(st, page)
        if not aid or not ws.attempt_dir(page, aid).is_dir():
            continue
        meta, _ = ws.read_meta(page, aid)
        if meta.get("theme"):
            used["themes"].setdefault(meta["theme"], []).append(page)
        html = ws.attempt_dir(page, aid) / "index.html"
        if html.is_file():
            facts = fragment_facts(html.read_text(encoding="utf-8", errors="replace"))
            for n in facts.templates:
                used["templates"].setdefault(n, []).append(page)
            for n in facts.components:
                used["components"].setdefault(n, []).append(page)
    return used


def _missing_warnings(ws: Workspace, catalog: dict) -> List[str]:
    used = _used_names(ws)
    names = {"templates": {i["name"] for i in catalog["items"] if i["kind"] == "template"},
             "components": {i["name"] for i in catalog["items"] if i["kind"] == "component"},
             "themes": set(catalog["themes"])}
    out = []
    for kind, label in (("themes", "theme"), ("templates", "template"), ("components", "component")):
        for n, pages in sorted(used[kind].items()):
            if n not in names[kind]:
                out.append("selected pages use %s %r, which this library does not have: %s" % (
                    label, n, ", ".join(sorted(set(pages)))))
    return out


def _differing_pages(ws: Workspace, rev: str) -> List[dict]:
    from .library import library_outdated
    items = library_outdated(ws)
    return [dict(i, current_rev=rev) for i in items]


def _swap_library(ws: Workspace, tmp_lib: Path, new_config: dict, keep_old: bool, backup_dir: Optional[Path],
                  before_commit=None) -> Optional[Path]:
    """Replace ws.root/library with tmp_lib and write drafter.json; restore everything on failure.
    The old folder is renamed to backup_dir (keep_old) or deleted after success."""
    lib = ws.library_dir
    old_cfg = read_json(ws.root / CONFIG)
    trash = backup_dir
    if trash is None:
        trash = ws.runtime_dir / ("library-old-" + stamp())
    moved = False
    try:
        if lib.exists():
            trash.parent.mkdir(parents=True, exist_ok=True)
            replace(str(lib), str(trash))
            moved = True
        replace(str(tmp_lib), str(lib))
        if before_commit:
            before_commit()
        write_json_atomic(ws.root / CONFIG, new_config)
    except BaseException:
        with contextlib.suppress(OSError):
            if lib.exists():
                shutil.rmtree(str(lib))
        if moved:
            with contextlib.suppress(OSError):
                replace(str(trash), str(lib))
        with contextlib.suppress(OSError):
            write_json_atomic(ws.root / CONFIG, old_cfg)
        raise
    if not keep_old and moved:
        shutil.rmtree(str(trash), ignore_errors=True)
    return trash if (keep_old and moved) else None


def use_library(ws: Workspace, name: str, release: Optional[str] = None) -> dict:
    from .library import load_catalog
    _project_check(ws, "lib use")
    lib_root, manifest, rel_dir = _resolve_release(name, release)
    size = manifest.get("size") or {}
    if size.get("width") != ws.width or size.get("height") != ws.height:
        raise DrafterError("page size differs: this project is %dx%d, library %s is %sx%s" % (
            ws.width, ws.height, name, size.get("width"), size.get("height")), EXIT_USAGE)
    rev = manifest["release"]
    with file_lock(ws.runtime_dir / "config.lock", timeout=120):
        cfg = read_json(ws.root / CONFIG)
        old_cat = None
        with contextlib.suppress(Exception):
            old_cat = load_catalog(Workspace(ws.root, cfg)) if (ws.library_dir / "library.json").is_file() else None
        tmp_root = ws.runtime_dir / ("use-" + stamp())
        shutil.rmtree(str(tmp_root), ignore_errors=True)
        try:
            _fetch_copy(rel_dir, manifest, tmp_root / "library")
            new_cat = read_json(tmp_root / "library" / "library.json")
            lib_cfg = cfg.setdefault("library", {})
            was_pinned = ws.is_pinned
            candidate = lib_cfg.get("default_theme") if was_pinned else (old_cat or {}).get("default_theme")
            if was_pinned and candidate and candidate not in new_cat["themes"]:
                candidate = None
            if candidate not in new_cat["themes"]:
                candidate = new_cat.get("default_theme")
            lib_cfg.update({"enabled": True, "source": {"name": name, "release": rev}, "default_theme": candidate})
            cfg["format_version"] = SHARED_FORMAT
            backup = ws.runtime_dir / "library-backup" / stamp()
            if backup.exists():
                backup = ws.runtime_dir / "library-backup" / unique_stamp(backup.parent)

            def carry_requests():
                src = backup
                dst = ws.root / "ui-requests"
                if (src / "requests").is_dir() or (src / "UI_LOG.md").is_file():
                    dst.mkdir(parents=True, exist_ok=True)
                if (src / "requests").is_dir():
                    for f in (src / "requests").iterdir():
                        if f.is_file() and not (dst / f.name).exists():
                            shutil.copy2(str(f), str(dst / f.name))
                if (src / "UI_LOG.md").is_file() and not (dst / "UI_LOG.md").exists():
                    shutil.copy2(str(src / "UI_LOG.md"), str(dst / "UI_LOG.md"))

            kept = _swap_library(ws, tmp_root / "library", cfg, True, backup, carry_requests)
        finally:
            shutil.rmtree(str(tmp_root), ignore_errors=True)
    new_ws = Workspace.load(ws.root)
    return {"name": name, "release": rev, "backup": str(kept) if kept else None,
            "default_theme": cfg["library"]["default_theme"],
            "warnings": _missing_warnings(new_ws, new_cat),
            "differing_pages": _differing_pages(new_ws, rev)}


# ----- additions-only judgement (conservative: unsure = change) -----

def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", css.uncomment(text)).strip()


def _decls(body: str) -> Dict[str, str]:
    return {k: re.sub(r"\s+", " ", v) for k, v in css.declarations(body)}


ATTR_VALUE = re.compile(r"""\[\s*[\w-]+\s*(?:[~|^$*]?=)\s*(?:"([^"]*)"|'([^']*)'|([^\]\s]+))""")


def _selector_tokens(selector: str) -> Tuple[set, set]:
    classes = css.selector_classes(selector)
    values = {a or b or c for a, b, c in ATTR_VALUE.findall(selector)}
    return classes, values


def _css_vocab(text: str) -> Tuple[set, set]:
    classes, values = set(), set()
    for rule in css.rules(text):
        for sel in css.selectors(rule):
            c, v = _selector_tokens(sel)
            classes |= c
            values |= v
    return classes, values


def _flat_rules(text: str) -> List[Tuple[str, str, object]]:
    return [(_norm(r.selector), _norm(r.body), r) for r in css.rules(text)]


CONDITIONAL = re.compile(r":(?:not|is|where|has|matches|-webkit-any|-moz-any)\(", re.I)


def _css_additions_only(old: str, new: str, vocab: Tuple[set, set], theme: bool,
                        fresh: bool = False, old_src: Optional[set] = None) -> Optional[str]:
    """None when `new` only adds to `old`; otherwise why not. fresh: `new` is a file the old release lacked."""
    try:
        old_rules, new_rules = _flat_rules(old), _flat_rules(new)
    except ValueError as e:
        return "CSS could not be read (%s)" % e
    if fresh:
        old_rules = []
    for imp in re.findall(r"@import\s+[^;]+;", css.uncomment(old)):
        if _norm(imp) not in {_norm(x) for x in re.findall(r"@import\s+[^;]+;", css.uncomment(new))}:
            return "an @import was removed or changed"
    pool = list(new_rules)
    last_pos = -1
    positions = {}
    for sel, body, _ in old_rules:
        hit = next((i for i, (s2, b2, _) in enumerate(pool) if s2 == sel and b2 == body), None)
        if hit is None:
            old_d = _decls(body) if not sel.startswith("@media") else None
            if theme and old_d is not None:
                hit = next((i for i, (s2, b2, _) in enumerate(pool)
                            if s2 == sel and not s2.startswith("@")
                            and all(_decls(b2).get(k) == v for k, v in old_d.items())), None)
        if hit is None:
            return "rule changed or removed: %s" % sel[:80]
        # position in the new file: old rules must keep their relative order
        idx = [i for i, (s2, b2, _) in enumerate(new_rules) if s2 == pool[hit][0] and b2 == pool[hit][1]]
        used = positions.setdefault((pool[hit][0], pool[hit][1]), [])
        pos = next((i for i in idx if i not in used), idx[0])
        used.append(pos)
        if pos < last_pos:
            return "rule order changed: %s" % sel[:80]
        last_pos = pos
        pool.pop(hit)
    old_families = {}
    for sel, body, _ in old_rules:
        if sel == "@font-face":
            d = _decls(body)
            old_families.setdefault(d.get("font-family"), set()).add(d.get("src"))
    for fam, srcs in (old_src or {}).items():  # families of the old release when the file is new
        old_families.setdefault(fam, set()).update(srcs)
    old_names = {s for s, _, _ in old_rules}
    for sel, body, rule in pool:
        if theme:
            return "new rule in a theme file: %s" % sel[:80]
        if sel == "@font-face":
            d = _decls(body)
            if d.get("font-family") in old_families and d.get("src") not in old_families[d.get("font-family")]:
                return "@font-face added for an existing family with another src"
        elif sel.startswith(("@keyframes", "@-webkit-keyframes", "@property", "@counter-style")):
            if sel in old_names:
                return "%s redefined" % sel
        elif sel.startswith("@") and not sel.startswith(("@media", "@supports", "@container", "@layer")):
            return "at-rule added: %s" % sel[:60]
        else:
            sels = list(css.selectors(rule))
            if not sels:
                return "rule without a selector: %s" % sel[:60]
            for s in sels:
                if CONDITIONAL.search(s):
                    return "added rule uses :not/:is/:where/:has, which can reach existing elements: %s" % s[:80]
                c, v = _selector_tokens(s)
                if not ((c - vocab[0]) or (v - vocab[1])):
                    return "added rule reuses existing classes: %s" % s[:80]
    return None


def _json_contained(old, new, top=False) -> Optional[str]:
    """new keeps everything in old (lists may grow; `rev` is free)."""
    if isinstance(old, dict):
        if not isinstance(new, dict):
            return "type changed"
        for k, v in old.items():
            if top and k == "rev":
                continue
            if k not in new:
                return "%s removed" % k
            why = _json_contained(v, new[k])
            if why:
                return "%s: %s" % (k, why)
        return None
    if isinstance(old, list):
        if not isinstance(new, list):
            return "type changed"
        if old and all(isinstance(x, dict) and "id" in x for x in old):
            by = {x.get("id"): x for x in new if isinstance(x, dict)}
            for x in old:
                if x["id"] not in by:
                    return "item %s removed" % x["id"]
                why = _json_contained(x, by[x["id"]])
                if why:
                    return "item %s changed (%s)" % (x["id"], why)
            return None
        pool = list(new)
        for x in old:
            if x not in pool:
                return "list entry removed or changed: %r" % (x,)
            pool.remove(x)
        return None
    return None if old == new else "value changed"


def additions_only(old_dir: Path, old_manifest: dict, new_dir: Path, new_manifest: dict) -> Tuple[bool, List[str]]:
    reasons: List[str] = []
    of, nf = old_manifest["files"], new_manifest["files"]
    vocab = [set(), set()]
    for rel in of:
        if rel.endswith(".css"):
            with contextlib.suppress(Exception):
                c, v = _css_vocab((old_dir / rel).read_text(encoding="utf-8"))
                vocab[0] |= c
                vocab[1] |= v
    fams: dict = {}
    for rel in of:
        if rel.endswith(".css"):
            with contextlib.suppress(Exception):
                for sel, body, _ in _flat_rules((old_dir / rel).read_text(encoding="utf-8")):
                    if sel == "@font-face":
                        d = _decls(body)
                        fams.setdefault(d.get("font-family"), set()).add(d.get("src"))
    for rel in nf:
        if rel.endswith(".css") and rel not in of:
            why = _css_additions_only("", (new_dir / rel).read_text(encoding="utf-8"), tuple(vocab),
                                      False, fresh=True, old_src=fams)
            if why:
                reasons.append("new file %s: %s" % (rel, why))
    for rel, digest in of.items():
        if rel.startswith("previews/"):
            continue
        if rel not in nf:
            reasons.append("file removed: %s" % rel)
            continue
        if nf[rel] == digest:
            continue
        if rel == "library.json":
            try:
                why = _json_contained(read_json(old_dir / rel), read_json(new_dir / rel), top=True)
            except (OSError, ValueError):
                why = "unreadable"
            if why:
                reasons.append("library.json: %s" % why)
        elif rel == "LIBRARY.md":
            continue
        elif rel.endswith(".css"):
            why = _css_additions_only((old_dir / rel).read_text(encoding="utf-8"),
                                      (new_dir / rel).read_text(encoding="utf-8"), tuple(vocab),
                                      rel.startswith("themes/"))
            if why:
                reasons.append("%s: %s" % (rel, why))
        else:
            reasons.append("file changed: %s" % rel)
    return not reasons, reasons


def _catalog_diff(old: dict, new: dict, old_files: dict, new_files: dict) -> dict:
    oi = {i["id"]: i for i in old.get("items", [])}
    ni = {i["id"]: i for i in new.get("items", [])}
    added = sorted(set(ni) - set(oi))
    removed = sorted(set(oi) - set(ni))
    changed = []
    for i in sorted(set(oi) & set(ni)):
        ex_o, ex_n = oi[i].get("example"), ni[i].get("example")
        if oi[i] != ni[i] or (ex_o and old_files.get(ex_o) != new_files.get(ex_n)):
            changed.append(i)
    # a CSS change can alter an item without touching its catalog entry
    ot, nt = old.get("themes", {}), new.get("themes", {})
    t_added = sorted(set(nt) - set(ot))
    t_removed = sorted(set(ot) - set(nt))
    t_changed = [t for t in sorted(set(ot) & set(nt))
                 if ot[t] != nt[t] or old_files.get(ot[t].get("file")) != new_files.get(nt[t].get("file"))]
    names = {i["id"]: i["name"] for i in list(oi.values()) + list(ni.values())}
    return {"added": added, "changed": changed, "removed": removed, "themes_added": t_added,
            "themes_changed": t_changed, "themes_removed": t_removed, "names": names}


def update_library(ws: Workspace, to: Optional[str] = None, allow_changes: bool = False) -> dict:
    from .sheets import round_active
    if not ws.is_pinned:
        raise DrafterError("lib update runs in a project that uses a shared library (`lib use <name>`)", EXIT_USAGE)
    src = ws.library_source
    name, cur = src["name"], src["release"]
    lib_root, manifest, rel_dir = _resolve_release(name, to)
    rev = manifest["release"]
    old_manifest = read_manifest(ws.library_dir)
    if rev == cur and not _problems(verify_tree(ws.library_dir, old_manifest)):
        return {"name": name, "from": cur, "to": rev, "changed": False,
                "message": "already at release %s" % cur, "differing_pages": []}
    size = manifest.get("size") or {}
    if size.get("width") != ws.width or size.get("height") != ws.height:
        raise DrafterError("page size differs: release %s is %sx%s" % (rev, size.get("width"), size.get("height")),
                           EXIT_USAGE)
    ok_add, why = additions_only(ws.library_dir, old_manifest, rel_dir, manifest)
    active = round_active(ws)
    if active and not ok_add and not allow_changes:
        raise DrafterError(
            "a round is running and release %s also changes or removes existing library parts:\n  %s\n"
            "Do not force it unless the user agreed; then use --allow-changes." % (rev, "\n  ".join(why)),
            EXIT_CHECK, {"changes": why})
    with file_lock(ws.runtime_dir / "config.lock", timeout=120):
        cfg = read_json(ws.root / CONFIG)
        tmp_root = ws.runtime_dir / ("use-" + stamp())
        shutil.rmtree(str(tmp_root), ignore_errors=True)
        try:
            _fetch_copy(rel_dir, manifest, tmp_root / "library")
            new_cat = read_json(tmp_root / "library" / "library.json")
            old_cat = read_json(ws.library_dir / "library.json")
            diff = _catalog_diff(old_cat, new_cat, old_manifest["files"], manifest["files"])
            lib_cfg = cfg["library"]
            lib_cfg["source"] = {"name": name, "release": rev}
            if lib_cfg.get("default_theme") and lib_cfg["default_theme"] not in new_cat["themes"]:
                lib_cfg["default_theme"] = new_cat.get("default_theme")
            tampered = _problems(verify_tree(ws.library_dir, old_manifest))
            backup = None
            if tampered:  # keep a hand-edited copy instead of deleting it silently
                backup = ws.runtime_dir / "library-backup" / stamp()
                if backup.exists():
                    backup = backup.parent / unique_stamp(backup.parent)
            kept = _swap_library(ws, tmp_root / "library", cfg, tampered, backup)
        finally:
            shutil.rmtree(str(tmp_root), ignore_errors=True)
    between = _between(lib_root, old_manifest, manifest)
    new_ws = Workspace.load(ws.root)
    extra = ["the old library/ copy had been changed by hand; it was kept in %s" % kept] if kept else []
    return {"name": name, "from": cur, "to": rev, "changed": True, "backup": str(kept) if kept else None, "diff": diff, "additions_only": ok_add,
            "change_reasons": why, "round_active": active, "between": between,
            "warnings": extra + _missing_warnings(new_ws, new_cat),
            "differing_pages": _differing_pages(new_ws, rev)}


def _between(lib_root: Path, old: dict, new: dict) -> List[dict]:
    rels = list_releases(lib_root)
    key = lambda m: (str(m.get("created") or ""), m["release"])  # noqa: E731
    lo, hi = sorted([key(old), key(new)])
    out = [{"release": m["release"], "note": m.get("note") or "", "reasons": m.get("reasons") or []}
           for m in rels if lo < key(m) <= hi]
    if key(new) < key(old):
        out.reverse()
    return out


def update_lines(r: dict) -> List[str]:
    if not r.get("changed"):
        return [r["message"]]
    d = r["diff"]
    names = d["names"]

    def fmt(ids):
        return ", ".join("%s %s" % (i, names.get(i, "")) for i in ids)
    lines = ["updated %s: release %s → %s" % (r["name"], r["from"], r["to"])]
    for label, key in (("added", "added"), ("changed", "changed"), ("removed", "removed")):
        if d[key]:
            lines.append("  items %s: %s" % (label, fmt(d[key])))
    for label, key in (("added", "themes_added"), ("changed", "themes_changed"), ("removed", "themes_removed")):
        if d[key]:
            lines.append("  themes %s: %s" % (label, ", ".join(d[key])))
    if not any(d[k] for k in d if k != "names"):
        lines.append("  no catalog item or theme changed")
    lines.append("  additions only: %s" % ("yes" if r["additions_only"] else "no (%s)" % "; ".join(r["change_reasons"][:3])))
    for b in r["between"]:
        lines.append("  release %s: %s" % (b["release"], b["note"] or "(no note)"))
        lines += ["    - " + x for x in b["reasons"]]
    for p in r["differing_pages"]:
        lines.append("  selected %s %s was built with %s (now %s); not rebuilt" % (
            p["page"], p["attempt"], p.get("library_rev") or "no recorded release", p["current_rev"]))
    lines += ["  warn: " + w for w in r["warnings"]]
    return lines


# ---------- check (pinned) ----------

def check_pinned(ws: Workspace) -> Tuple[List[str], List[str], List[str]]:
    from .library import check_theme_files, load_catalog
    errors, warnings, info = [], [], []
    src = ws.library_source
    try:
        manifest = read_manifest(ws.library_dir)
    except DrafterError as e:
        return ["library/release.json: %s" % e.message], warnings, info
    diff = verify_tree(ws.library_dir, manifest)
    for label, key in (("changed", "changed"), ("missing", "missing"), ("not in the release", "extra")):
        for rel in diff[key]:
            errors.append("library/%s: %s" % (rel, label))
    if manifest["release"] != src["release"]:
        errors.append("library/release.json is release %s but drafter.json pins %s" % (manifest["release"],
                                                                                         src["release"]))
    if errors:
        errors.append("restore the copy with: lib use %s --release %s (a wanted change belongs in the original: "
                      "see lib prompt)" % (src["name"], src["release"]))
    catalog = load_catalog(ws)
    check_theme_files(ws, catalog, errors, warnings, info)
    return errors, warnings, info


def newer_release(ws: Workspace) -> Optional[str]:
    """Latest release of the pinned library when it differs from the pin (None when unknown or the same)."""
    if not ws.is_pinned:
        return None
    try:
        root = library_root(ws.library_source["name"])
        if not root.is_dir():
            return None
        latest = latest_release(root)
    except (DrafterError, OSError):
        return None
    return latest if latest and latest != ws.library_source["release"] else None


# ---------- usage examples ----------

class _Facts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.template = None
        self.components: List[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("data-template") and self.template is None:
            self.template = a["data-template"]
        c = a.get("data-component")
        if c and c not in self.components:
            self.components.append(c)


def usage_dir(lib_root: Path) -> Path:
    return lib_root / "usage"


def read_usage(lib_root: Path) -> List[dict]:
    """Active usage records, oldest first (removed ones are filtered out)."""
    path = usage_dir(lib_root) / "usage.jsonl"
    recs, removed = [], set()
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            if "removed" in obj:
                removed.add(str(obj["removed"]))
            elif obj.get("id"):
                recs.append(obj)
    return [r for r in recs if r["id"] not in removed]


def _all_usage_ids(path: Path) -> List[int]:
    ids = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            v = obj.get("removed") if isinstance(obj, dict) and "removed" in obj else (
                obj.get("id") if isinstance(obj, dict) else None)
            if isinstance(v, str) and v.isdigit():
                ids.append(int(v))
    return ids


def known_revs(lib_root: Path) -> set:
    """Revisions that belong to a library: releases, history folders, history catalogs, the current rev."""
    revs = {m["release"] for m in list_releases(lib_root)}
    lib = lib_root / "library"
    hist = lib / ".history"
    if hist.is_dir():
        for d in hist.iterdir():
            if d.is_dir():
                revs.add(d.name)
                with contextlib.suppress(OSError, ValueError, AttributeError):
                    r = read_json(d / "library.json").get("rev")
                    if isinstance(r, str):
                        revs.add(r)
    with contextlib.suppress(OSError, ValueError, AttributeError):
        r = read_json(lib / "library.json").get("rev")
        if isinstance(r, str):
            revs.add(r)
    return revs


def record_usage(ws: Workspace, page: str, attempt: str) -> dict:
    """Record one selected page draft as a usage example in the pinned library. Raises DrafterError."""
    from .build import read_build
    if not ws.is_pinned:
        raise DrafterError("usage is recorded only for projects that use a shared library")
    if ws.is_sheet(page):
        raise DrafterError("%s is a library sheet" % page)
    root = library_root(ws.library_source["name"])
    if not root.is_dir():
        raise DrafterError("shared library %s is not on this computer" % ws.library_source["name"])
    adir = ws.attempt_dir(page, attempt)
    build = read_build(ws, page, attempt)
    if not build:
        raise DrafterError("%s/%s has no build" % (page, attempt))
    if not build.get("ok"):
        raise DrafterError("%s/%s last build failed" % (page, attempt))
    meta, _ = ws.read_meta(page, attempt)
    release = meta.get("library_rev")
    if not release:
        raise DrafterError("%s/%s has no library_rev (build it with the library)" % (page, attempt))
    if str(release) not in known_revs(root):
        raise DrafterError("%s/%s was built with library revision %s, which is not a revision of %s "
                           "(another library?)" % (page, attempt, release, ws.library_source["name"]))
    png = adir / "out" / "page.png"
    html = adir / "index.html"
    if not png.is_file() or not html.is_file():
        raise DrafterError("%s/%s has no out/page.png or index.html" % (page, attempt))
    facts = _Facts()
    facts.feed(html.read_text(encoding="utf-8", errors="replace"))
    udir = usage_dir(root)
    with file_lock(udir / ".usage.lock"):
        index = udir / "usage.jsonl"
        key = (str(ws.root), page, attempt, release)
        for r in read_usage(root):
            if (r.get("path"), r.get("page"), r.get("attempt"), r.get("release")) == key:
                return {"recorded": False, "id": r["id"], "message": "already recorded as #%s" % r["id"]}
        number = max(_all_usage_ids(index) + [0]) + 1
        uid = "%04d" % number
        tmp = udir / (".tmp-" + uid)
        shutil.rmtree(str(tmp), ignore_errors=True)
        try:
            tmp.mkdir(parents=True)
            shutil.copy2(str(png), str(tmp / "page.png"))
            shutil.copy2(str(html), str(tmp / "index.html"))
            css_src = adir / "page.css"
            if css_src.is_file():
                shutil.copy2(str(css_src), str(tmp / "page.css"))
            else:
                (tmp / "page.css").write_text("", encoding="utf-8")
            replace(str(tmp), str(udir / uid))
        except BaseException:
            shutil.rmtree(str(tmp), ignore_errors=True)
            raise
        rec = {"id": uid, "at": now_iso(), "project": ws.title, "path": str(ws.root), "page": page,
               "attempt": attempt, "title": ws.page_title(page) or meta.get("title") or "",
               "attempt_title": meta.get("title") or "", "release": release, "theme": meta.get("theme"),
               "template": facts.template, "components": facts.components}
        with open(str(index), "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
    return {"recorded": True, "id": uid, "record": rec}


def record_selected_usage(ws: Workspace, page: str, attempt: str) -> List[str]:
    """Called after `select`: never raises, returns warnings."""
    if not ws.is_pinned or ws.is_sheet(page) or not ws.record_usage:
        return []
    try:
        record_usage(ws, page, attempt)
        return []
    except DrafterError as e:
        return ["usage example not recorded: %s" % e.message]
    except Exception as e:  # noqa: BLE001 - a selection must not fail because of this
        return ["usage example not recorded: %s: %s" % (type(e).__name__, e)]


def remove_usage(ws: Workspace, number) -> dict:
    root = usage_library_root(ws)
    s = str(number).strip()
    if not s.isdigit():
        raise DrafterError("usage ID must be a number (got %r)" % number)
    uid = "%04d" % int(s)
    udir = usage_dir(root)
    with file_lock(udir / ".usage.lock"):
        if uid not in {r["id"] for r in read_usage(root)}:
            raise DrafterError("usage example #%s does not exist (or was removed)" % uid)
        shutil.rmtree(str(udir / uid), ignore_errors=True)
        with open(str(udir / "usage.jsonl"), "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"removed": uid, "at": now_iso()}) + "\n")
            f.flush()
            os.fsync(f.fileno())
    return {"removed": uid}


def usage_library_root(ws: Workspace) -> Path:
    """The library working folder whose usage records this folder shows."""
    if ws.is_library:
        return ws.root
    if ws.is_pinned:
        root = library_root(ws.library_source["name"])
        if not root.is_dir():
            raise DrafterError("shared library %s is not on this computer (%s)" % (ws.library_source["name"], root))
        return root
    raise DrafterError("this folder has no shared library (usage examples belong to a shared library)")


ITEM_ID = re.compile(r"[A-Z]\d{2}")


def usage_query(ws: Workspace, item: Optional[str] = None, project: Optional[str] = None) -> List[dict]:
    root = usage_library_root(ws)
    recs = read_usage(root)
    if item:
        names = set()
        cat = None
        with contextlib.suppress(Exception):
            cat = read_json(root / "library" / "library.json")
        found = False
        for it in (cat or {}).get("items", []):
            if item in (it.get("id"), it.get("name")):
                found = True
                if it.get("kind") in ("component", "template"):
                    names.add((it["kind"], it["name"]))
        if not found:
            if ITEM_ID.fullmatch(item):
                raise DrafterError("unknown library item %s" % item)
            names = {("component", item), ("template", item)}
        recs = [r for r in recs if any(
            (k == "component" and n in (r.get("components") or [])) or (k == "template" and n == r.get("template"))
            for k, n in names)]
    if project:
        p = project.lower()
        recs = [r for r in recs if p in str(r.get("project", "")).lower() or p in str(r.get("path", "")).lower()]
    return list(reversed(recs))


def usage_add(ws: Workspace, pages: List[str], selected: bool) -> dict:
    from . import state as st_mod
    if not ws.is_pinned:
        raise DrafterError("lib usage add runs in a project that uses a shared library", EXIT_USAGE)
    if not ws.record_usage:
        raise DrafterError("library.record_usage is false in this project; turn it on first: "
                           "config set library.record_usage true", EXIT_USAGE)
    st = st_mod.load(ws.root)
    if selected:
        pages = [p for p in ws.page_ids() if st_mod.selected(st, p)]
    if not pages:
        raise DrafterError("give page IDs or --selected (no selected pages found)" if selected
                           else "give page IDs or --selected", EXIT_USAGE)
    results, warnings = [], []
    for p in pages:
        aid = st_mod.selected(st, p)
        if not aid:
            warnings.append("%s has no selected draft" % p)
            continue
        try:
            r = record_usage(ws, p, aid)
            results.append(dict(r, page=p, attempt=aid))
        except DrafterError as e:
            warnings.append("%s/%s: %s" % (p, aid, e.message))
    return {"results": [{k: v for k, v in r.items() if k != "record"} for r in results], "warnings": warnings,
            "recorded": sum(1 for r in results if r["recorded"])}
