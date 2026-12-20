"""doctor (requirements) and migrate (workspace format)."""
from __future__ import annotations

import platform
import shutil
import sys
from pathlib import Path
from typing import List

from . import FORMAT_VERSION, SHARED_FORMAT
from .util import DrafterError, read_json, stamp, write_json_atomic
from .workspace import CONFIG, find_root


def _os_check(plat: str, mac_ver: str, win_ver: str) -> dict:
    if plat == "darwin":
        major = int(mac_ver.split(".")[0]) if mac_ver.split(".")[0].isdigit() else 0
        return {"name": "macOS 11+", "ok": major >= 11, "detail": "macOS %s" % (mac_ver or "?"),
                "fix": "pdf-drafter needs macOS 11 or later", "required": True}
    if plat.startswith("win"):
        build = win_ver.split(".")
        major = int(build[0]) if build and build[0].isdigit() else 0
        return {"name": "Windows 10/11", "ok": major >= 10, "detail": "Windows %s" % (win_ver or "?"),
                "fix": "pdf-drafter needs Windows 10 or 11", "required": True}
    return {"name": "OS", "ok": True, "detail": "%s (not tested; macOS and Windows are supported)" % plat,
            "fix": "", "required": False}


def python_fix(plat: str) -> str:
    if plat == "darwin":
        return "install Python 3.9+: xcode-select --install (Command Line Tools include python3)"
    if plat.startswith("win"):
        return "install Python 3.9+ from https://www.python.org/downloads/ and run commands with `py -3`"
    return "install Python 3.9 or later"


def doctor(launch: bool = True) -> dict:
    from . import pdf
    from . import render as rnd
    from .cdp import BrowserNotFound, find_browser
    from .convert import detect_converters
    checks: List[dict] = []

    def add(name: str, ok: bool, detail: str, fix: str = "", required: bool = True) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail, "fix": fix if not ok else "", "required": required})

    plat = sys.platform
    c = _os_check(plat, platform.mac_ver()[0] if plat == "darwin" else "",
                  platform.version() if plat.startswith("win") else "")
    add(c["name"], c["ok"], c["detail"], c["fix"], c["required"])
    add("Python >= 3.9", sys.version_info >= (3, 9), "%s (%s)" % (platform.python_version(), sys.executable),
        python_fix(plat))
    try:
        engine, exe = find_browser()
        add("browser (Chrome/Edge/Chromium)", True, "%s: %s" % (engine, exe))
        if launch:
            try:
                info = rnd.browser_info()
                add("headless render test", True, "%s %s" % (info["engine"], info["engine_version"]))
            except DrafterError as e:
                add("headless render test", False, e.message.splitlines()[0],
                    "see troubleshooting.md (browser does not start)")
    except BrowserNotFound as e:
        add("browser (Chrome/Edge/Chromium)", False, "not found", str(e))
    try:
        add("bundled pypdf", True, "pypdf %s (%s)" % (pdf.pypdf_version(), Path(sys.modules["pypdf"].__file__).parent))
    except Exception as e:  # noqa: BLE001 - report any import problem
        add("bundled pypdf", False, "%s: %s" % (type(e).__name__, e), "reinstall the skill (scripts/drafter/_vendor/)")
    conv = detect_converters()
    add("presentation converter (optional)", bool(conv), ", ".join(n for n, _ in conv) or "none",
        "only needed for .pptx/.ppt/.key references: PowerPoint, Keynote (macOS) or LibreOffice; "
        "otherwise export the presentation to PDF", required=False)
    if plat == "darwin":
        sips = shutil.which("sips") or ("/usr/bin/sips" if Path("/usr/bin/sips").is_file() else None)
        add("sips (HEIC references, optional)", bool(sips), sips or "not found", "sips ships with macOS",
            required=False)
    ok = all(c["ok"] for c in checks if c["required"])
    return {"ok": ok, "checks": checks, "cache": str(rnd.cache_root())}


# ---------- migrate ----------

def _migrate_1_to_2(cfg: dict, st: dict, root: Path, backup: Path) -> tuple:
    """d3.0: drop the WebKit-only gradient_alpha check and the lossy compress options."""
    changes: List[str] = []
    checks = cfg.get("checks")
    if isinstance(checks, dict) and "gradient_alpha" in checks:
        checks.pop("gradient_alpha")
        changes.append("drafter.json: removed checks.gradient_alpha")
    for name, deck in (cfg.get("decks") or {}).items():
        if isinstance(deck, dict):
            for key in ("quality", "dpi", "compress_quality", "compress_dpi"):
                if key in deck:
                    deck.pop(key)
                    changes.append("drafter.json: removed decks.%s.%s" % (name, key))
    import json
    for meta_path in sorted(list(root.glob("pages/*/attempts/*/meta.json"))
                            + list(root.glob("library/sheets/*/attempts/*/meta.json"))):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        exc = meta.get("exceptions")
        if isinstance(exc, list) and any(isinstance(e, dict) and e.get("check") == "gradient_alpha" for e in exc):
            rel = meta_path.relative_to(root)
            dst = backup / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(meta_path), str(dst))
            meta["exceptions"] = [e for e in exc if not (isinstance(e, dict) and e.get("check") == "gradient_alpha")]
            write_json_atomic(meta_path, meta)
            changes.append("%s: removed gradient_alpha exception(s)" % rel.as_posix())
    cfg["format_version"] = 2
    if isinstance(st, dict) and "format_version" in st:
        st["format_version"] = 2
    return cfg, st, 2, changes


MIGRATIONS = {1: _migrate_1_to_2}  # {from_version: f(config, state, root, backup) -> (config, state, to, changes)}


def migrate(start: Path) -> dict:
    root = find_root(start)
    if root is None:
        raise DrafterError("no drafter.json found")
    cfg = read_json(root / CONFIG)
    v = cfg.get("format_version")
    if v in (FORMAT_VERSION, SHARED_FORMAT):
        return {"root": str(root), "from": v, "to": v, "changed": False, "backup": None, "changes": []}
    if isinstance(v, int) and v > SHARED_FORMAT:
        raise DrafterError("workspace format %d is newer than this tool (%d); update pdf-drafter" % (v, SHARED_FORMAT))
    if v not in MIGRATIONS:
        raise DrafterError("no migration from format_version %r to %d" % (v, FORMAT_VERSION))
    start_v = v
    backup = root / ".migrate-backup" / stamp()
    backup.mkdir(parents=True)
    st_path = root / "state.json"
    shutil.copy2(str(root / CONFIG), str(backup / CONFIG))
    st = read_json(st_path) if st_path.is_file() else {}
    if st_path.is_file():
        shutil.copy2(str(st_path), str(backup / "state.json"))
    changes: List[str] = []
    while v != FORMAT_VERSION:
        cfg, st, v, ch = MIGRATIONS[v](cfg, st, root, backup)
        changes += ch
    write_json_atomic(root / CONFIG, cfg)
    if st_path.is_file():
        write_json_atomic(st_path, st)
    return {"root": str(root), "from": start_v, "to": FORMAT_VERSION, "changed": True, "backup": str(backup),
            "changes": changes}
