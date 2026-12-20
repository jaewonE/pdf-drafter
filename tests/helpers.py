"""Test helpers: temporary workspaces and a CLI runner (subprocess, --json)."""
from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List, Optional, Tuple

# d4.0: no test may touch the real ~/.pdf-drafter. Every process (and subprocess) started by the
# tests inherits this throw-away home; tests that need their own set PDF_DRAFTER_HOME again.
_TEST_HOME = tempfile.mkdtemp(prefix="drafter-home-")
os.environ["PDF_DRAFTER_HOME"] = _TEST_HOME
atexit.register(shutil.rmtree, _TEST_HOME, ignore_errors=True)

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
DRAFTER_PY = SCRIPTS / "drafter.py"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def run(cwd: Path, *args: str, as_json: bool = True, timeout: float = 300) -> Tuple[int, dict, str]:
    cmd = [sys.executable, str(DRAFTER_PY)] + list(args) + (["--json"] if as_json else [])
    p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
    data = {}
    if as_json:
        try:
            data = json.loads(p.stdout)
        except ValueError:
            data = {"_raw": p.stdout}
    return p.returncode, data, p.stdout + p.stderr


def can_render() -> bool:
    """A Chromium browser is installed (and PDF_DRAFTER_SKIP_RENDER is not set)."""
    if os.environ.get("PDF_DRAFTER_SKIP_RENDER"):
        return False
    from drafter.cdp import BrowserNotFound, find_browser
    try:
        find_browser()
        return True
    except BrowserNotFound:
        return False


GOOD_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<link rel="stylesheet" href="../../../../shared/styles/tokens.css">
<link rel="stylesheet" href="../../../../shared/styles/base.css">
<link rel="stylesheet" href="page.css"></head>
<body><section class="page"><h1>Hello pdf-drafter</h1><p>Body paragraph text.</p>
<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">
<rect width="200" height="100" fill="#2f5bea"/><text x="10" y="50" font-size="24" fill="#fff">SVG</text></svg>
</section></body></html>
"""


class WorkspaceCase(unittest.TestCase):
    """Creates a fresh workspace (16:9) with page s01 in a temp folder."""

    size = "16:9"
    use_library = True

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="drafter-test-")).resolve()
        self.ws = self.tmp / "ws"
        self.ws.mkdir()
        code, data, out = run(self.ws, "init", "--size", self.size, "--title", "Test")
        self.assertEqual(code, 0, out)
        if not self.use_library:
            config = self.ws / "drafter.json"
            content = json.loads(config.read_text(encoding="utf-8"))
            content.pop("library")
            config.write_text(json.dumps(content), encoding="utf-8")
            shutil.rmtree(self.ws / "library")
        code, data, out = run(self.ws, "page", "add", "s01", "Cover")
        self.assertEqual(code, 0, out)

    def tearDown(self) -> None:
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def cli(self, *args: str, expect: Optional[int] = 0) -> dict:
        code, data, out = run(self.ws, *args)
        if expect is not None:
            self.assertEqual(code, expect, "%s -> %d\n%s" % (" ".join(args), code, out))
        return data

    def attempt(self, page: str, aid: str) -> Path:
        return self.ws / "pages" / page / "attempts" / aid

    def read(self, rel: str) -> str:
        return (self.ws / rel).read_text(encoding="utf-8")

    def state(self) -> dict:
        return json.loads(self.read("state.json"))

    def meta(self, page: str, aid: str) -> dict:
        return json.loads((self.attempt(page, aid) / "meta.json").read_text(encoding="utf-8"))

    def write_attempt(self, page: str, aid: str, html: str, css: str = "") -> None:
        d = self.attempt(page, aid)
        (d / "index.html").write_text(html, encoding="utf-8")
        (d / "page.css").write_text(css, encoding="utf-8")

    def fill_meta(self, page: str, aid: str, **kw: object) -> None:
        m = self.meta(page, aid)
        m.update(kw)
        (self.attempt(page, aid) / "meta.json").write_text(json.dumps(m), encoding="utf-8")


def files_under(root: Path) -> List[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
