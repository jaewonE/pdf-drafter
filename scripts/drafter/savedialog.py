"""macOS save dialog for `serve` exports (DESIGN §12.3).

The dialog runs in its own `osascript` process, which calls `activate` on itself so the dialog
comes to the front. It does not talk to System Events or any other app, so no Automation
permission is needed.

PDF_DRAFTER_SAVE_PATH skips the dialog (tests, scripting):
  - a file path  -> used as the chosen path
  - a folder     -> the proposed name inside that folder
  - "-"          -> behaves like the user pressing Cancel
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Optional

from .util import DrafterError

ENV = "PDF_DRAFTER_SAVE_PATH"
CANCEL = "-"
DIALOG_TIMEOUT_S = 3600

SCRIPT = """on run argv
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


def default_folder() -> Path:
    for d in (Path.home() / "Downloads", Path.home() / "Desktop", Path.home()):
        if d.is_dir():
            return d
    return Path.home()


def ask_save_path(default_name: str, prompt: str = "Save as") -> Optional[Path]:
    """Path chosen by the user, or None if cancelled. The extension of default_name is enforced."""
    suffix = Path(default_name).suffix
    env = os.environ.get(ENV)
    if env is not None and env != "":
        if env == CANCEL:
            return None
        p = Path(env).expanduser()
        if p.is_dir():
            p = p / default_name
    else:
        try:
            proc = subprocess.run(["osascript", "-e", SCRIPT, prompt, default_name, str(default_folder())],
                                  capture_output=True, text=True, timeout=DIALOG_TIMEOUT_S)
        except FileNotFoundError:
            raise DrafterError("osascript not found (the save dialog needs macOS)")
        except subprocess.TimeoutExpired:
            return None
        if proc.returncode != 0:
            err = (proc.stderr or "").strip()
            if "-128" in err:
                return None
            raise DrafterError("save dialog failed: %s" % (err[-500:] or "osascript exit %d" % proc.returncode))
        out = proc.stdout.strip()
        if not out:
            return None
        p = Path(out)
    if suffix and p.suffix.lower() != suffix.lower():
        p = p.with_name(p.name + suffix)
    return p
