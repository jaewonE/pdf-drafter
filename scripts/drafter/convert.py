"""Presentation -> PDF converters for references (DESIGN §13, §14.2).

macOS:   Microsoft PowerPoint -> Keynote (AppleScript via osascript) -> LibreOffice `soffice`.
Windows: Microsoft PowerPoint (COM through PowerShell) -> LibreOffice `soffice.exe`.
`.key` needs Keynote (macOS) or LibreOffice. No converter -> exit 2 asking for a PDF export.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .util import DrafterError, replace, write_text_atomic

NO_CONVERTER = ("No PowerPoint, Keynote or LibreOffice converter is installed. "
                "Please export the presentation to PDF and add that PDF as a reference.")
NO_CONVERTER_WIN = ("No PowerPoint or LibreOffice converter is installed. "
                    "Please export the presentation to PDF and add that PDF as a reference.")
TIMEOUT_S = 240

POWERPOINT_MAC = '''on run argv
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
KEYNOTE_MAC = '''on run argv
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
# PowerPoint COM: open read-only and windowless, save as PDF (32 = ppSaveAsPDF), close, and quit
# only an instance this script started (a PowerPoint the user has open stays open).
POWERPOINT_WIN = r'''param([string]$Source, [string]$Target)
$ErrorActionPreference = "Stop"
$running = @(Get-Process -Name POWERPNT -ErrorAction SilentlyContinue).Count -gt 0
$app = New-Object -ComObject PowerPoint.Application
try {
  $deck = $app.Presentations.Open($Source, -1, 0, 0)
  try { $deck.SaveAs($Target, 32) } finally { $deck.Close() }
} finally {
  if (-not $running) { $app.Quit() }
  [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app)
}
'''

MAC_APPS = {"PowerPoint": ("com.microsoft.Powerpoint", "Microsoft PowerPoint.app"),
            "Keynote": ("com.apple.iWork.Keynote", "Keynote.app")}


def _run(args, label: str, timeout: float = TIMEOUT_S) -> str:
    try:
        proc = subprocess.run([str(x) for x in args], capture_output=True, encoding="utf-8", errors="replace",
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DrafterError("%s failed: %s" % (label, exc))
    if proc.returncode:
        raise DrafterError("%s failed: %s" % (label, (proc.stderr or proc.stdout).strip()[-1600:]))
    return proc.stdout


def mac_app_path(bundle_id: str, app_name: str, run: Callable = subprocess.run,
                 exists: Callable[[str], bool] = os.path.isdir) -> Optional[str]:
    """Spotlight lookup by bundle id (like NSWorkspace), then the usual Applications folders."""
    try:
        proc = run(["/usr/bin/mdfind", "kMDItemCFBundleIdentifier == '%s'" % bundle_id], capture_output=True,
                   encoding="utf-8", errors="replace", timeout=20)
        for line in (proc.stdout or "").splitlines():
            if line.strip().endswith(".app") and exists(line.strip()):
                return line.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    for base in ("/Applications", str(Path.home() / "Applications")):
        p = os.path.join(base, app_name)
        if exists(p):
            return p
    return None


def find_soffice(platform: Optional[str] = None, env: Optional[Dict[str, str]] = None,
                 which: Callable[[str], Optional[str]] = shutil.which,
                 exists: Callable[[str], bool] = os.path.isfile) -> Optional[str]:
    platform = platform or sys.platform
    env = os.environ if env is None else env
    found = which("soffice")
    if found:
        return found
    if platform == "darwin":
        p = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
        return p if exists(p) else None
    if platform.startswith("win"):
        for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "ProgramW6432"):
            base = env.get(key)
            if base:
                p = base.rstrip("\\/") + "\\LibreOffice\\program\\soffice.exe"
                if exists(p):
                    return p
        return which("soffice.exe")
    return which("libreoffice")


def windows_powerpoint(run: Callable = subprocess.run) -> bool:
    """PowerPoint is registered for COM (HKCR\\PowerPoint.Application)."""
    try:
        import winreg  # type: ignore
    except ImportError:
        return False
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"PowerPoint.Application\CLSID"))
        return True
    except OSError:
        return False


def detect_converters(platform: Optional[str] = None, suffix: str = ".pptx", **kw) -> List[Tuple[str, str]]:
    """[(label, how)] in the order they are tried for a file with `suffix`."""
    platform = platform or sys.platform
    out: List[Tuple[str, str]] = []
    if platform == "darwin":
        app_path = kw.get("app_path", mac_app_path)
        for label in ("PowerPoint", "Keynote"):
            if label == "PowerPoint" and suffix == ".key":
                continue
            bundle, app = MAC_APPS[label]
            if app_path(bundle, app):
                out.append((label, "applescript"))
    elif platform.startswith("win"):
        has_ppt = kw.get("has_powerpoint", windows_powerpoint)
        if suffix != ".key" and has_ppt():
            out.append(("PowerPoint", "com"))
    soffice = kw.get("find_soffice", find_soffice)(platform)
    if soffice:
        out.append(("LibreOffice", soffice))
    return out


def powershell_args(script: Path, source: Path, target: Path) -> List[str]:
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script),
            "-Source", str(source), "-Target", str(target)]


def convert_presentation(original: Path, stage: Path, platform: Optional[str] = None,
                         converters: Optional[List[Tuple[str, str]]] = None) -> Tuple[Path, str]:
    """Convert a copy of `original` to stage/converted.pdf. Returns (pdf, converter label)."""
    platform = platform or sys.platform
    suffix = original.suffix.lower()
    opts = converters if converters is not None else detect_converters(platform, suffix)
    if not opts:
        raise DrafterError(NO_CONVERTER_WIN if platform.startswith("win") else NO_CONVERTER)
    errors = []
    target = stage / "converted.pdf"
    # Open a disposable copy so conversion never saves or closes a user's already-open original.
    from uuid import uuid4
    source = stage / ("reference-" + uuid4().hex + original.suffix)
    if original.is_dir():
        shutil.copytree(str(original), str(source))
    else:
        shutil.copy2(str(original), str(source))
    for label, how in opts:
        try:
            if label == "LibreOffice":
                _run([how, "-env:UserInstallation=" + (stage / "lo-profile").as_uri(),
                      "--headless", "--convert-to", "pdf", "--outdir", stage, source], label)
                converted = stage / source.with_suffix(".pdf").name
                if converted.is_file():
                    replace(str(converted), str(target))
            elif how == "com":
                script = stage / "convert.ps1"
                write_text_atomic(script, POWERPOINT_WIN)
                _run(powershell_args(script, source.resolve(), target.resolve()), label)
            else:
                script = stage / "convert.applescript"
                write_text_atomic(script, POWERPOINT_MAC if label == "PowerPoint" else KEYNOTE_MAC)
                _run(["/usr/bin/osascript", script, source, target, source.name], label)
            if target.is_file():
                return target, label
            errors.append(label + " did not produce a PDF")
        except DrafterError as exc:
            errors.append(exc.message)
        if target.exists():
            target.unlink()
    raise DrafterError("Presentation conversion failed. Please export it to PDF. " + " / ".join(errors))
