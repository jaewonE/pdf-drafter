"""Shared helpers: errors, time, atomic JSON, file locks, skill paths."""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Optional

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
SKILL_ROOT = SCRIPTS_DIR.parent
ASSETS = SKILL_ROOT / "assets"
DRAFTER_PY = SCRIPTS_DIR / "drafter.py"
SWIFT_SOURCE = SCRIPTS_DIR / "render" / "drafter-render.swift"
CHECK_JS = ASSETS / "check.js"

EXIT_OK = 0
EXIT_CHECK = 1
EXIT_USAGE = 2


class DrafterError(Exception):
    """An error reported to the user. code: 1 = check/operation failed, 2 = usage or environment."""

    def __init__(self, message: str, code: int = EXIT_USAGE, data: Optional[dict] = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.data = data or {}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def stamp() -> str:
    """Compact local timestamp used in folder and file names: 20261208T130501."""
    return datetime.now().strftime("%Y%m%dT%H%M%S")


def unique_stamp(parent: Path, suffix: str = "") -> str:
    """A timestamp not yet used as a child name of `parent` (adds -2, -3 … on collision)."""
    base = stamp()
    name = base
    n = 2
    while (parent / (name + suffix)).exists():
        name = "%s-%d" % (base, n)
        n += 1
    return name


def read_json(path: Path, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        if default is not None:
            return default
        raise


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def _read_umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask


# Read once at import: os.umask() is process-wide, so toggling it later would race with serve threads.
_UMASK = _read_umask()


def fix_mode(path: str) -> None:
    """mkstemp creates 0600 files; give them normal permissions (0666 minus umask)."""
    os.chmod(path, 0o666 & ~_UMASK)


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        fix_mode(tmp)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, str(path))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def write_json_atomic(path: Path, obj: Any) -> None:
    write_text_atomic(path, dumps(obj))


@contextlib.contextmanager
def file_lock(path: Path, timeout: float = 30.0) -> Iterator[None]:
    """Exclusive advisory lock (fcntl.flock) on `path`; safe across processes and threads."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o644)
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise DrafterError("timed out waiting for lock %s" % path, 2)
                time.sleep(0.02)
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def copy_attempt_sources(src: Path, dst: Path) -> list:
    """Copy the editable sources of an attempt (index.html, page.css, assets/)."""
    copied = []
    for name in ("index.html", "page.css"):
        if (src / name).is_file():
            shutil.copy2(str(src / name), str(dst / name))
            copied.append(name)
    if (src / "assets").is_dir():
        shutil.copytree(str(src / "assets"), str(dst / "assets"))
        copied.append("assets/")
    return copied


def rel_posix(path: Path, start: Path) -> str:
    return Path(os.path.relpath(str(path), str(start))).as_posix()


def human_bytes(n: Optional[int]) -> str:
    if n is None:
        return "-"
    if n < 1024:
        return "%d B" % n
    if n < 1024 * 1024:
        return "%.0f KB" % (n / 1024)
    return "%.2f MB" % (n / 1024 / 1024)
