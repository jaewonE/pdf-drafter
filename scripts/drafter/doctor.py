"""doctor (requirements) and migrate (workspace format)."""
from __future__ import annotations

import platform
import shutil
import sys
from pathlib import Path
from typing import List

from . import FORMAT_VERSION
from . import render as rnd
from .util import DrafterError, read_json, stamp, write_json_atomic
from .workspace import CONFIG, find_root

QFILTER = Path("/System/Library/Filters/Reduce File Size.qfilter")


def doctor(compile_helper: bool = True) -> dict:
    checks: List[dict] = []

    def add(name: str, ok: bool, detail: str, fix: str = "", required: bool = True) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail, "fix": fix if not ok else "", "required": required})

    is_mac = sys.platform == "darwin"
    ver = platform.mac_ver()[0] if is_mac else ""
    major = int(ver.split(".")[0]) if ver else 0
    add("macOS 11+", is_mac and major >= 11, ("macOS %s" % ver) if is_mac else sys.platform,
        "pdf-drafter needs macOS 11 or later")
    add("python3 >= 3.9", sys.version_info >= (3, 9), "%s (%s)" % (platform.python_version(), sys.executable),
        "install Xcode Command Line Tools: xcode-select --install")
    swiftc = rnd.find_swiftc() if is_mac else None
    add("swiftc", bool(swiftc), swiftc or "not found", "xcode-select --install")
    sips = shutil.which("sips")
    add("sips", bool(sips), sips or "not found", "sips ships with macOS", required=False)
    add("Quartz filter (Reduce File Size)", QFILTER.exists(), str(QFILTER),
        "deck build --compress uses its own filter settings; this is informational", required=False)
    if compile_helper and swiftc:
        try:
            binp = rnd.ensure_helper()
            res = rnd.run_helper(["version"])
            add("drafter-render helper", bool(res.get("ok")), str(binp), "see error above")
        except DrafterError as e:
            add("drafter-render helper", False, e.message.splitlines()[0],
                "check the Swift toolchain (xcode-select --install, or sudo xcode-select -r)")
    ok = all(c["ok"] for c in checks if c["required"])
    return {"ok": ok, "checks": checks, "cache": str(rnd.cache_root())}


MIGRATIONS = {}  # {from_version: function(config, state) -> (config, state)}; none yet for v1


def migrate(start: Path) -> dict:
    root = find_root(start)
    if root is None:
        raise DrafterError("no drafter.json found")
    cfg = read_json(root / CONFIG)
    v = cfg.get("format_version")
    if v == FORMAT_VERSION:
        return {"root": str(root), "from": v, "to": v, "changed": False, "backup": None}
    if isinstance(v, int) and v > FORMAT_VERSION:
        raise DrafterError("workspace format %d is newer than this tool (%d); update pdf-drafter" % (v, FORMAT_VERSION))
    if v not in MIGRATIONS:
        raise DrafterError("no migration from format_version %r to %d" % (v, FORMAT_VERSION))
    backup = root / ".migrate-backup" / stamp()
    backup.mkdir(parents=True)
    st_path = root / "state.json"
    shutil.copy2(str(root / CONFIG), str(backup / CONFIG))
    st = read_json(st_path) if st_path.is_file() else {}
    if st_path.is_file():
        shutil.copy2(str(st_path), str(backup / "state.json"))
    while v != FORMAT_VERSION:
        cfg, st, v = MIGRATIONS[v](cfg, st)
    write_json_atomic(root / CONFIG, cfg)
    write_json_atomic(st_path, st)
    return {"root": str(root), "to": FORMAT_VERSION, "changed": True, "backup": str(backup)}
