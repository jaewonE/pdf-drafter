"""Shared helpers: errors, time, atomic JSON, file locks, skill paths, OS differences."""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Optional

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
SKILL_ROOT = SCRIPTS_DIR.parent
ASSETS = SKILL_ROOT / "assets"
DRAFTER_PY = SCRIPTS_DIR / "drafter.py"
CHECK_JS = ASSETS / "check.js"
IS_WINDOWS = sys.platform.startswith("win")


def python_command() -> str:
    """The running interpreter for printed commands: forward slashes, double quotes (DESIGN §14.2)."""
    return '"%s"' % str(sys.executable).replace("\\", "/")


def drafter_command() -> str:
    """`"<python>" "<drafter.py>"`, ready to paste into a POSIX shell, PowerShell or cmd."""
    return '%s "%s"' % (python_command(), DRAFTER_PY.as_posix())

EXIT_OK = 0
EXIT_CHECK = 1
EXIT_USAGE = 2
EXIT_TIMEOUT = 3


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
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        replace(tmp, str(path))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def write_json_atomic(path: Path, obj: Any) -> None:
    write_text_atomic(path, dumps(obj))


def replace(src: str, dst: str, windows: Optional[bool] = None, wait: float = 2.0) -> None:
    """os.replace; on Windows retry briefly while another process (editor, viewer, antivirus) holds dst."""
    windows = IS_WINDOWS if windows is None else windows
    deadline = time.monotonic() + wait
    while True:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if not windows or time.monotonic() > deadline:
                raise
            time.sleep(0.05)


def _lock_fd(fd: int) -> None:
    if IS_WINDOWS:
        import msvcrt
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)  # one byte; works on an empty file
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock_fd(fd: int) -> None:
    if IS_WINDOWS:
        import msvcrt
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextlib.contextmanager
def file_lock(path: Path, timeout: float = 30.0) -> Iterator[None]:
    """Exclusive lock on `path` (POSIX flock, Windows msvcrt.locking); safe across processes and threads."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o644)
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                _lock_fd(fd)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise DrafterError("timed out waiting for lock %s" % path, 2)
                time.sleep(0.02)
        yield
    finally:
        with contextlib.suppress(OSError):
            _unlock_fd(fd)
        os.close(fd)


def open_url(url: str) -> None:
    """Open a URL in the user's default browser (never the headless render browser)."""
    import webbrowser
    webbrowser.open(url)


def open_path(path: Path, platform: Optional[str] = None) -> None:
    """Open a local file with its default app: Windows os.startfile, macOS `open`, else the browser."""
    platform = platform or sys.platform
    if platform.startswith("win"):
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
    else:
        open_url(Path(path).resolve().as_uri())


def console_utf8() -> None:
    """Print UTF-8 on every console (Windows code pages would break Korean text)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError, OSError):
            pass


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
