"""Workspace discovery, drafter.json, pages, attempts and meta.json (DESIGN §4)."""
from __future__ import annotations

import json
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import FORMAT_VERSION, SHARED_FORMAT
from .ids import SHEET_PREFIXES, attempt_sort_key, is_page_id, page_group, parse_attempt
from .util import DrafterError, file_lock, read_json, write_json_atomic

CONFIG = "drafter.json"
STATE = "state.json"

SIZE_PRESETS = {
    "16:9": (1920, 1080),
    "a4": (794, 1123),
    "a4-landscape": (1123, 794),
    "letter": (816, 1056),
}

DEFAULT_CHECKS = {
    "overflow": True,
    "single_page": True,
    "min_font_px": 16,
    "contrast": "warn",
    "word_break": "warn",
    "type3_fonts": True,
    "external_requests": True,
    "blur_effects": "warn",
}

LEVEL_CHECKS = ("blur_effects", "contrast", "word_break")  # "error" | "warn" | "off"
# Checks that older tools had. Their settings are ignored (and removed by `migrate`).
RETIRED_CHECKS = ("gradient_alpha",)  # WebKit PDF defect; Chrome keeps gradient alpha (d3.0)

# Older formats this tool still reads as is. `migrate` rewrites them to FORMAT_VERSION.
COMPATIBLE_FORMATS = (1, SHARED_FORMAT)

META_STATUSES = ("pending", "done", "failed", "needs-ui")

GALLERY_MODES = ("live", "file")  # DESIGN §12.7; missing = "live"


def parse_size(s: str) -> Tuple[int, int]:
    key = (s or "").strip().lower()
    if key in SIZE_PRESETS:
        return SIZE_PRESETS[key]
    m = re.match(r"^(\d{2,5})\s*[x×]\s*(\d{2,5})$", key)
    if not m:
        raise DrafterError("unknown size %r (use 16:9, a4, a4-landscape, letter or WxH in CSS px)" % s)
    return int(m.group(1)), int(m.group(2))


def find_root(start: Optional[Path] = None) -> Optional[Path]:
    cur = (start or Path.cwd()).resolve()
    if cur.is_file():
        cur = cur.parent
    for d in [cur] + list(cur.parents):
        if (d / CONFIG).is_file():
            return d
    return None


class Workspace:
    def __init__(self, root: Path, config: dict):
        self.root = root
        self.config = config

    # ---------- loading ----------
    @classmethod
    def load(cls, start: Optional[Path] = None, check_version: bool = True) -> "Workspace":
        root = find_root(start)
        if root is None:
            where = start or Path.cwd()
            raise DrafterError("no drafter.json found in %s or its parents (run `init` first)" % where)
        try:
            config = read_json(root / CONFIG)
        except json.JSONDecodeError as e:
            raise DrafterError("drafter.json is not valid JSON: %s" % e)
        ws = cls(root, config)
        if check_version:
            ws.check_version()
        ws.validate_config()
        return ws

    def check_version(self) -> None:
        v = self.config.get("format_version")
        if v != FORMAT_VERSION and v not in COMPATIBLE_FORMATS:
            if isinstance(v, int) and v > SHARED_FORMAT:
                raise DrafterError("workspace format_version %s is newer than this tool (%d); update pdf-drafter"
                                   % (v, SHARED_FORMAT))
            raise DrafterError("workspace format_version %r is not %d; run `migrate`" % (v, FORMAT_VERSION))

    @property
    def needs_migrate(self) -> bool:
        return self.config.get("format_version") == 1

    def validate_config(self) -> None:
        c = self.config
        size = c.get("size")
        if not (isinstance(size, dict) and isinstance(size.get("width"), int) and isinstance(size.get("height"), int)
                and size["width"] > 0 and size["height"] > 0):
            raise DrafterError("drafter.json: size must be {\"width\": int, \"height\": int}")
        if not isinstance(c.get("groups", {}), dict):
            raise DrafterError("drafter.json: groups must be an object")
        if not isinstance(c.get("decks", {}), dict):
            raise DrafterError("drafter.json: decks must be an object")
        for name in LEVEL_CHECKS:
            if self.checks.get(name) not in ("error", "warn", "off"):
                raise DrafterError("drafter.json: checks.%s must be \"error\", \"warn\" or \"off\"" % name)
        if c.get("visual_review", "user") not in ("user", "agent"):
            raise DrafterError("drafter.json: visual_review must be \"user\" or \"agent\"")
        if c.get("gallery_mode", "live") not in GALLERY_MODES:
            raise DrafterError("drafter.json: gallery_mode must be \"live\" or \"file\"")
        validate_round_defaults(c.get("round_defaults"))
        if self.checks.get("library", "warn") not in ("warn", "off"):
            raise DrafterError('drafter.json: checks.library must be "warn" or "off"')
        t3 = self.checks.get("type3_fonts", True)
        if type(t3) is not bool and t3 != "allow-outlines":
            raise DrafterError('drafter.json: checks.type3_fonts must be true, false or "allow-outlines"')
        if type(c.get("ui_visual_review", False)) is not bool:
            raise DrafterError("drafter.json: ui_visual_review must be a boolean")
        library = c.get("library", {})
        if not isinstance(library, dict) or type(library.get("enabled", False)) is not bool:
            raise DrafterError("drafter.json: library.enabled must be a boolean")
        if c.get("kind") not in (None, "library"):
            raise DrafterError('drafter.json: kind must be "library" when present')
        if type(library.get("record_usage", True)) is not bool:
            raise DrafterError("drafter.json: library.record_usage must be a boolean")
        if "default_theme" in library and not isinstance(library["default_theme"], str):
            raise DrafterError("drafter.json: library.default_theme must be a string")
        source = library.get("source")
        if source is not None:
            if not (isinstance(source, dict) and isinstance(source.get("name"), str) and source["name"]
                    and isinstance(source.get("release"), str) and source["release"]):
                raise DrafterError('drafter.json: library.source must be {"name": str, "release": str}')
            if c.get("kind") == "library":
                raise DrafterError("drafter.json: a library working folder cannot be pinned to another library")
            if not library.get("enabled"):
                raise DrafterError("drafter.json: library.source needs library.enabled")
        if (source is not None or c.get("kind") == "library") and c.get("format_version") != SHARED_FORMAT:
            raise DrafterError("drafter.json: pinned and library folders need format_version %d" % SHARED_FORMAT)

    @property
    def round_defaults(self) -> dict:
        """drafter.json round_defaults ({} when unset). DESIGN §12.6."""
        rd = self.config.get("round_defaults")
        return rd if isinstance(rd, dict) else {}

    def save_config(self) -> None:
        write_json_atomic(self.root / CONFIG, self.config)

    @contextmanager
    def edit_config(self):
        with file_lock(self.runtime_dir / "config.lock"):
            self.config = Workspace.load(self.root).config
            yield
            self.validate_config()
            self.save_config()

    # ---------- config accessors ----------
    @property
    def library_enabled(self) -> bool:
        return self.config.get("library", {}).get("enabled", False)

    @property
    def is_library(self) -> bool:
        """A global library working folder (d4.0): no pages, the original catalog."""
        return self.config.get("kind") == "library"

    @property
    def library_source(self) -> Optional[dict]:
        src = (self.config.get("library") or {}).get("source")
        return src if isinstance(src, dict) else None

    @property
    def is_pinned(self) -> bool:
        """A project that works with a read-only copy of one release of a global library."""
        return self.library_source is not None

    @property
    def library_default_theme(self) -> Optional[str]:
        """drafter.json library.default_theme (pinned projects); None otherwise."""
        if not self.is_pinned:
            return None
        v = (self.config.get("library") or {}).get("default_theme")
        return v if isinstance(v, str) and v else None

    @property
    def record_usage(self) -> bool:
        return (self.config.get("library") or {}).get("record_usage", True) is not False

    @property
    def requests_dir(self) -> Path:
        return self.root / "ui-requests" if self.is_pinned else self.library_dir / "requests"

    @property
    def ui_log_path(self) -> Path:
        return self.root / "ui-requests" / "UI_LOG.md" if self.is_pinned else self.library_dir / "UI_LOG.md"

    @property
    def library_dir(self) -> Path:
        return self.root / "library"

    def refuse_pinned(self, what: str) -> None:
        """Exit 2 with the library working folder to use instead (pinned projects only)."""
        if not self.is_pinned:
            return
        from .shared import library_root
        name = self.library_source["name"]
        path = library_root(name)
        raise DrafterError(
            "%s is not allowed here: library/ is a read-only copy of the shared library %s (release %s).\n"
            "Change the original in its working folder: %s\n"
            "Run the command there: <your command> --workspace \"%s\"" % (
                what, name, self.library_source["release"], path, path.as_posix()), 2)

    @property
    def sheets_dir(self) -> Path:
        return self.library_dir / "sheets"

    @property
    def width(self) -> int:
        return int(self.config["size"]["width"])

    @property
    def height(self) -> int:
        return int(self.config["size"]["height"])

    @property
    def title(self) -> str:
        return str(self.config.get("title") or self.root.name)

    @property
    def lang(self) -> str:
        return str(self.config.get("lang") or "en")

    @property
    def groups(self) -> Dict[str, str]:
        return dict(self.config.get("groups") or {})

    @property
    def exclude(self) -> List[str]:
        return list(self.config.get("exclude") or [])

    @property
    def read_files(self) -> List[str]:
        return list(self.config.get("read_files") or [])

    @property
    def checks(self) -> dict:
        merged = dict(DEFAULT_CHECKS)
        merged.update(self.config.get("checks") or {})
        for name in RETIRED_CHECKS:
            merged.pop(name, None)
        return merged

    @property
    def visual_review(self) -> str:
        return str(self.config.get("visual_review") or "user")

    @property
    def gallery_mode(self) -> str:
        """drafter.json gallery_mode: "live" (default) or "file". DESIGN §12.7."""
        return str(self.config.get("gallery_mode") or "live")

    @property
    def decks(self) -> Dict[str, dict]:
        return dict(self.config.get("decks") or {})

    # ---------- paths ----------
    @property
    def pages_dir(self) -> Path:
        return self.root / "pages"

    @property
    def gallery_dir(self) -> Path:
        return self.root / "_gallery"

    @property
    def runtime_dir(self) -> Path:
        """<root>/.drafter: machine-local runtime files (serve.json). Not versioned."""
        return self.root / ".drafter"

    def refuse_library_pages(self, what: str) -> None:
        if self.is_library:
            raise DrafterError("%s: a library working folder has no pages (only library sheets)" % what, 2)

    def is_sheet(self, page: str) -> bool:
        # An older workspace can already have a content page with a reserved prefix.
        return (self.library_enabled and page_group(page) in SHEET_PREFIXES
                and not (self.pages_dir / page).is_dir())

    def sheet_ids(self) -> List[str]:
        if not self.library_enabled or not self.sheets_dir.is_dir():
            return []
        return sorted(d.name for d in self.sheets_dir.iterdir()
                      if d.is_dir() and is_page_id(d.name) and self.is_sheet(d.name))

    def draft_ids(self, include_excluded: bool = True) -> List[str]:
        return self.page_ids(include_excluded) + [
            p for p in self.sheet_ids() if include_excluded or p not in self.exclude]

    def page_dir(self, page: str) -> Path:
        return (self.sheets_dir if self.is_sheet(page) else self.pages_dir) / page

    def attempts_dir(self, page: str) -> Path:
        return self.page_dir(page) / "attempts"

    def attempt_dir(self, page: str, attempt: str) -> Path:
        return self.attempts_dir(page) / attempt

    # ---------- discovery ----------
    def page_ids(self, include_excluded: bool = True) -> List[str]:
        if not self.pages_dir.is_dir():
            return []
        ids = [d.name for d in self.pages_dir.iterdir() if d.is_dir() and is_page_id(d.name)]
        ids.sort(key=lambda p: (self._group_order(page_group(p)), p))
        if not include_excluded:
            ids = [p for p in ids if p not in self.exclude]
        return ids

    def _group_order(self, g: str) -> int:
        keys = list(self.groups.keys())
        return keys.index(g) if g in keys else len(keys)

    def require_page(self, page: str) -> Path:
        if not is_page_id(page):
            raise DrafterError("invalid page ID %r (expected letters + two digits, e.g. s01)" % page)
        d = self.page_dir(page)
        if not d.is_dir():
            raise DrafterError("page %s does not exist (run `page add %s \"<title>\"`)" % (page, page))
        return d

    def attempt_ids(self, page: str) -> List[str]:
        d = self.attempts_dir(page)
        if not d.is_dir():
            return []
        ids = [a.name for a in d.iterdir() if a.is_dir() and parse_attempt(a.name)]
        ids.sort(key=attempt_sort_key)
        return ids

    def require_attempt(self, page: str, attempt: str) -> Path:
        self.require_page(page)
        if not parse_attempt(attempt):
            raise DrafterError("invalid attempt ID %r (expected rNN-x or rNN-x-variant)" % attempt)
        d = self.attempt_dir(page, attempt)
        if not d.is_dir():
            raise DrafterError("attempt %s/%s does not exist" % (page, attempt))
        return d

    def resolve_attempt_path(self, path: Path) -> Tuple[str, str]:
        """Map an attempt folder path to (page, attempt)."""
        p = path.resolve()
        for base in (self.pages_dir, self.sheets_dir):
            try:
                parts = p.relative_to(base.resolve()).parts
            except ValueError:
                continue
            if (len(parts) == 3 and is_page_id(parts[0]) and parts[1] == "attempts"
                    and parse_attempt(parts[2]) and self.attempt_dir(parts[0], parts[2]).resolve() == p):
                return parts[0], parts[2]
        raise DrafterError("%s is not a page or sheet attempt folder" % path)

    def page_title(self, page: str) -> str:
        from .brief import brief_title
        return brief_title(self.page_dir(page) / "BRIEF.md", page) or ""

    # ---------- meta ----------
    def read_meta(self, page: str, attempt: str) -> Tuple[dict, Optional[str]]:
        path = self.attempt_dir(page, attempt) / "meta.json"
        if not path.is_file():
            return {}, "meta.json missing"
        try:
            data = read_json(path)
        except (json.JSONDecodeError, OSError) as e:
            return {}, "meta.json unreadable: %s" % e
        if not isinstance(data, dict):
            return {}, "meta.json is not an object"
        return data, None

    def write_meta(self, page: str, attempt: str, meta: dict) -> None:
        write_json_atomic(self.attempt_dir(page, attempt) / "meta.json", meta)


def validate_round_defaults(rd) -> None:
    """round_defaults: {"slots": 1..26 (optional), "producers": {"a": "free text", ...} (optional)}."""
    if rd is None:
        return
    if not isinstance(rd, dict):
        raise DrafterError("drafter.json: round_defaults must be an object")
    slots = rd.get("slots")
    if slots is not None and (not isinstance(slots, int) or isinstance(slots, bool) or not 1 <= slots <= 26):
        raise DrafterError("drafter.json: round_defaults.slots must be an integer 1..26")
    prods = rd.get("producers")
    if prods is not None:
        if not isinstance(prods, dict):
            raise DrafterError("drafter.json: round_defaults.producers must be an object")
        for k, v in prods.items():
            if not (len(k) == 1 and "a" <= k <= "z") or not isinstance(v, str):
                raise DrafterError("drafter.json: round_defaults.producers keys must be slot letters a-z "
                                   "and values strings")


def validate_meta(meta: dict, page: str, attempt: str) -> List[str]:
    """Return a list of problems (empty = valid). DESIGN §4.4."""
    probs = []
    pa = parse_attempt(attempt)
    expect = {"page": page, "id": attempt}
    for k, v in expect.items():
        if meta.get(k) != v:
            probs.append("%s should be %r (found %r)" % (k, v, meta.get(k)))
    if pa:
        if meta.get("round") != pa.round:
            probs.append("round should be %d" % pa.round)
        if meta.get("slot") != pa.slot:
            probs.append("slot should be %r" % pa.slot)
        if meta.get("variant") != pa.variant:
            probs.append("variant should be %r" % pa.variant)
    for k in ("title", "summary", "created"):
        if not isinstance(meta.get(k, ""), str):
            probs.append("%s must be a string" % k)
    prod = meta.get("producer", {})
    if not isinstance(prod, dict) or any(not isinstance(prod.get(k, ""), str) for k in ("agent", "model", "effort")):
        probs.append("producer must be {agent, model, effort} strings")
    if meta.get("parent") is not None and not isinstance(meta.get("parent"), str):
        probs.append("parent must be a string or null")
    ap = meta.get("assigned_producer")
    if ap is not None and not isinstance(ap, str):
        probs.append("assigned_producer must be a string or null")
    if not isinstance(meta.get("refs", []), list):
        probs.append("refs must be a list")
    if meta.get("status") not in META_STATUSES:
        probs.append("status must be one of %s" % ", ".join(META_STATUSES))
    for key in ("theme", "library_rev"):
        if key in meta and not isinstance(meta[key], str):
            probs.append("%s must be a string" % key)
    for key in ("ui_requests", "targets"):
        if key in meta and (not isinstance(meta[key], list) or
                            any(not isinstance(value, str) for value in meta[key])):
            probs.append("%s must be a list of strings" % key)
    exc = meta.get("exceptions", [])
    if not isinstance(exc, list) or any(not isinstance(e, dict) or not e.get("check") for e in exc):
        probs.append("exceptions must be a list of {check, value?, selector?, reason}")
    return probs
