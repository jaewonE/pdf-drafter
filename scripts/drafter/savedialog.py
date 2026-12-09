"""Save dialog for `serve` exports (DESIGN §12.3, §14.2).

macOS:   its own `osascript` process, which calls `activate` on itself so the dialog comes to the
         front. It does not talk to System Events or any other app (no Automation permission).
Windows: PowerShell (-STA) with System.Windows.Forms.SaveFileDialog owned by a hidden top-most
         form, so it opens in front of the browser.
Elsewhere, or when the dialog cannot start, DialogUnavailable is raised and the gallery falls back
to a browser download (serve.py).

PDF_DRAFTER_SAVE_PATH skips the dialog (tests, scripting):
  - a file path  -> used as the chosen path
  - a folder     -> the proposed name inside that folder
  - "-"          -> behaves like the user pressing Cancel
  - "download"   -> behaves like a system without a dialog (browser download)
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from .util import DrafterError

ENV = "PDF_DRAFTER_SAVE_PATH"
CANCEL = "-"
DOWNLOAD = "download"
DIALOG_TIMEOUT_S = 3600


class DialogUnavailable(DrafterError):
    """No save dialog on this system (or it failed to start): use the browser download instead."""


MAC_SCRIPT = """on run argv
    activate
    set loc to POSIX file (item 3 of argv)
    try
        set f to choose file name with prompt (item 1 of argv) default name (item 2 of argv) default location loc
    on error number -128
        return ""
    end try
    return POSIX path of f
end run
"""

# Arguments arrive through environment variables (no quoting problems with spaces or Korean text).
WIN_SCRIPT = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$owner.ShowInTaskbar = $false
$owner.WindowState = 'Minimized'
$owner.Show()
$owner.Activate()
$d = New-Object System.Windows.Forms.SaveFileDialog
$d.Title = $env:PDF_DRAFTER_DLG_PROMPT
$d.FileName = $env:PDF_DRAFTER_DLG_NAME
$d.InitialDirectory = $env:PDF_DRAFTER_DLG_DIR
$ext = [System.IO.Path]::GetExtension($env:PDF_DRAFTER_DLG_NAME)
if ($ext) { $d.Filter = ($ext.TrimStart('.').ToUpper() + ' (*' + $ext + ')|*' + $ext); $d.DefaultExt = $ext.TrimStart('.') }
$d.OverwritePrompt = $true
if ($d.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Out.Write($d.FileName) }
$owner.Close()
"""


def default_folder() -> Path:
    for d in (Path.home() / "Downloads", Path.home() / "Desktop", Path.home()):
        if d.is_dir():
            return d
    return Path.home()


def windows_command() -> List[str]:
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass",
            "-Command", WIN_SCRIPT]


def _ask_mac(default_name: str, prompt: str) -> Optional[str]:
    try:
        proc = subprocess.run(["osascript", "-e", MAC_SCRIPT, prompt, default_name, str(default_folder())],
                              capture_output=True, encoding="utf-8", errors="replace", timeout=DIALOG_TIMEOUT_S)
    except FileNotFoundError:
        raise DialogUnavailable("osascript not found")
    except subprocess.TimeoutExpired:
        return None
    if proc.returncode != 0:
        err = (proc.stderr or "").strip()
        if "-128" in err:
            return None
        raise DialogUnavailable("save dialog failed: %s" % (err[-500:] or "osascript exit %d" % proc.returncode))
    return proc.stdout.strip()


def _ask_windows(default_name: str, prompt: str) -> Optional[str]:
    env = dict(os.environ, PDF_DRAFTER_DLG_PROMPT=prompt, PDF_DRAFTER_DLG_NAME=default_name,
               PDF_DRAFTER_DLG_DIR=str(default_folder()))
    try:
        proc = subprocess.run(windows_command(), capture_output=True, encoding="utf-8", errors="replace",
                              timeout=DIALOG_TIMEOUT_S, env=env, creationflags=0x08000000)
    except (FileNotFoundError, OSError) as exc:
        raise DialogUnavailable("PowerShell is not available: %s" % exc)
    except subprocess.TimeoutExpired:
        return None
    if proc.returncode != 0:
        raise DialogUnavailable("save dialog failed: %s" % ((proc.stderr or "").strip()[-500:]
                                                            or "powershell exit %d" % proc.returncode))
    return proc.stdout.strip()


def ask_save_path(default_name: str, prompt: str = "Save as", platform: Optional[str] = None) -> Optional[Path]:
    """Path chosen by the user, or None if cancelled. The extension of default_name is enforced.
    Raises DialogUnavailable when no dialog can be shown."""
    platform = platform or sys.platform
    suffix = Path(default_name).suffix
    env = os.environ.get(ENV)
    if env is not None and env != "":
        if env == CANCEL:
            return None
        if env == DOWNLOAD:
            raise DialogUnavailable("save dialog disabled by %s" % ENV)
        p = Path(env).expanduser()
        if p.is_dir():
            p = p / default_name
    else:
        if platform == "darwin":
            out = _ask_mac(default_name, prompt)
        elif platform.startswith("win"):
            out = _ask_windows(default_name, prompt)
        else:
            raise DialogUnavailable("no save dialog on %s" % platform)
        if not out:
            return None
        p = Path(out)
    if suffix and p.suffix.lower() != suffix.lower():
        p = p.with_name(p.name + suffix)
    return p
