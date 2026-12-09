"""Compile and call the Swift helper drafter-render (DESIGN §3, §6).

The binary is built on first use with `swiftc -O` into
~/Library/Caches/pdf-drafter/<sha256(source)[:12]>/drafter-render. A changed source gets a new
hash and is recompiled. PDF_DRAFTER_CACHE overrides the cache folder (used by tests).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional

from .util import SWIFT_SOURCE, DrafterError, file_lock


def cache_root() -> Path:
    env = os.environ.get("PDF_DRAFTER_CACHE")
    if env:
        return Path(env).expanduser()
    return Path.home() / "Library" / "Caches" / "pdf-drafter"


def source_hash() -> str:
    return hashlib.sha256(SWIFT_SOURCE.read_bytes()).hexdigest()[:12]


def binary_path() -> Path:
    return cache_root() / source_hash() / "drafter-render"


def find_swiftc() -> Optional[str]:
    try:
        out = subprocess.run(["xcrun", "--find", "swiftc"], capture_output=True, text=True, timeout=60)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return shutil.which("swiftc")


def ensure_helper(verbose: bool = False) -> Path:
    """Return the compiled helper, compiling it if needed (safe across concurrent builds)."""
    binp = binary_path()
    if binp.is_file() and os.access(str(binp), os.X_OK):
        _touch(binp)
        return binp
    swiftc = find_swiftc()
    if not swiftc:
        raise DrafterError("swiftc not found. Install Xcode Command Line Tools: xcode-select --install")
    binp.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(binp.parent / ".compile.lock", timeout=600):
        if binp.is_file():
            return binp
        if verbose:
            print("compiling WebKit helper (first use, ~10 s) …", flush=True)
        fd, tmp = tempfile.mkstemp(prefix="drafter-render.", dir=str(binp.parent))
        os.close(fd)
        try:
            # The full Xcode toolchain needs an SDK when invoked by absolute path.
            command = [swiftc, "-O", "-o", tmp, str(SWIFT_SOURCE)]
            if shutil.which("xcrun"):
                sdk = subprocess.run(["xcrun", "--sdk", "macosx", "--show-sdk-path"],
                                     capture_output=True, text=True, timeout=60)
                if sdk.returncode == 0 and sdk.stdout.strip():
                    command[1:1] = ["-sdk", sdk.stdout.strip()]
            proc = subprocess.run(command,
                                  capture_output=True, text=True, timeout=600)
            if proc.returncode != 0:
                raise DrafterError("compiling drafter-render.swift failed:\n" + (proc.stderr or proc.stdout)[-4000:])
            os.chmod(tmp, 0o755)
            os.replace(tmp, str(binp))
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    prune_old_helpers(keep=binp.parent.name)
    return binp


STALE_DAYS = 30


def _touch(path: Path) -> None:
    """Record use, so other installed skill versions do not prune a helper still in use."""
    try:
        os.utime(str(path), None)
    except OSError:
        pass


def prune_old_helpers(keep: str, stale_days: int = STALE_DAYS) -> List[str]:
    """Delete helper builds of other source versions unused for `stale_days` days."""
    import re
    import time
    removed: List[str] = []
    root = cache_root()
    if not root.is_dir():
        return removed
    limit = time.time() - stale_days * 86400
    for d in root.iterdir():
        if d.name == keep or not d.is_dir() or not re.fullmatch(r"[0-9a-f]{12}", d.name):
            continue
        b = d / "drafter-render"
        try:
            last = b.stat().st_mtime if b.exists() else d.stat().st_mtime
        except OSError:
            continue
        if last < limit:
            shutil.rmtree(str(d), ignore_errors=True)
            removed.append(d.name)
    return removed


def run_helper(args: List[str], timeout: float = 120) -> dict:
    binp = ensure_helper()
    try:
        proc = subprocess.run([str(binp)] + args, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise DrafterError("drafter-render %s timed out" % args[0], 1)
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip().startswith("{")]
    if not lines:
        raise DrafterError("drafter-render %s produced no result (exit %d): %s"
                           % (args[0], proc.returncode, (proc.stderr or "").strip()[-2000:]), 1)
    try:
        data = json.loads(lines[-1])
    except json.JSONDecodeError:
        raise DrafterError("drafter-render %s returned invalid JSON" % args[0], 1)
    data["_exit"] = proc.returncode
    return data


def render(html: Path, out_pdf: Path, out_png: Optional[Path], width: int, height: int, root: Path,
           check_js: Optional[Path], opts: dict, timeout: int = 30, out_png2x: Optional[Path] = None) -> dict:
    args = ["render", "--html", str(html), "--out", str(out_pdf), "--width", str(width), "--height", str(height),
            "--root", str(root), "--timeout", str(timeout), "--opts", json.dumps(opts)]
    if out_png is not None:
        args += ["--png", str(out_png)]
    if out_png2x is not None:
        args += ["--png2x", str(out_png2x)]
    if check_js is not None:
        args += ["--check", str(check_js)]
    return run_helper(args, timeout=timeout + 30)


def raster(pdf: Path, out_png: Path, width: int) -> dict:
    return run_helper(["raster", str(pdf), "--out", str(out_png), "--width", str(width)])


def inspect(pdf: Path) -> dict:
    return run_helper(["inspect", str(pdf)])


def merge(out: Path, pdfs: List[Path]) -> dict:
    return run_helper(["merge", "--out", str(out)] + [str(p) for p in pdfs], timeout=600)


def compress(src: Path, dst: Path, quality: float = 0.7, dpi: int = 144, max_size: int = 2400) -> dict:
    return run_helper(["compress", str(src), str(dst), "--quality", str(quality), "--dpi", str(dpi),
                       "--max-size", str(max_size)], timeout=600)
