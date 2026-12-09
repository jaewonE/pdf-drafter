"""OS branches (DESIGN §14.2) tested with mocks: Windows locking, replace retry, newlines, cache folder,
browser and converter discovery, process cleanup, PowerShell calls, save dialog fallback, opening files,
printed commands. Real Windows runs are listed in notes/WINDOWS_VERIFICATION.md."""
from __future__ import annotations

import os
import struct
import sys
import tempfile
import types
import unittest
import zlib
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401  (adds scripts/ to sys.path)
from drafter import cdp, convert, imageinfo, render, savedialog, util
from drafter.util import DrafterError


class FakeMsvcrt(types.ModuleType):
    LK_NBLCK, LK_UNLCK = 2, 0

    def __init__(self):
        super().__init__("msvcrt")
        self.held = set()
        self.calls = []

    def locking(self, fd, mode, n):
        self.calls.append((mode, n))
        key = os.fstat(fd).st_ino
        if mode == self.LK_NBLCK:
            if key in self.held:
                raise OSError("locked")
            self.held.add(key)
        else:
            self.held.discard(key)


class LockTest(unittest.TestCase):
    def test_windows_lock_uses_msvcrt(self):
        fake = FakeMsvcrt()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules, {"msvcrt": fake}), \
                mock.patch.object(util, "IS_WINDOWS", True):
            path = Path(tmp) / "x.lock"
            with util.file_lock(path):
                with self.assertRaises(DrafterError):
                    with util.file_lock(path, timeout=0.1):
                        pass
            with util.file_lock(path, timeout=0.1):  # released
                pass
        self.assertIn((fake.LK_NBLCK, 1), fake.calls)
        self.assertIn((fake.LK_UNLCK, 1), fake.calls)


class ReplaceTest(unittest.TestCase):
    def test_retries_permission_error_on_windows(self):
        calls = []

        def flaky(a, b):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError("in use")

        with mock.patch.object(util.os, "replace", flaky):
            util.replace("a", "b", windows=True)
        self.assertEqual(len(calls), 3)

    def test_no_retry_elsewhere(self):
        with mock.patch.object(util.os, "replace", side_effect=PermissionError("x")):
            with self.assertRaises(PermissionError):
                util.replace("a", "b", windows=False)


class TextTest(unittest.TestCase):
    def test_lf_newlines_and_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.md"
            util.write_text_atomic(p, "한글\nline\n")
            self.assertEqual(p.read_bytes(), "한글\nline\n".encode("utf-8"))

    def test_console_reconfigure(self):
        class S:
            def __init__(self):
                self.args = None

            def reconfigure(self, **kw):
                self.args = kw
        out, err = S(), S()
        with mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            util.console_utf8()
        self.assertEqual(out.args, {"encoding": "utf-8", "errors": "replace"})

    def test_python_command_and_template(self):
        from drafter.brief import render_template
        with mock.patch.object(sys, "executable", "C:\\Program Files\\Python39\\python.exe"):
            self.assertEqual(util.python_command(), '"C:/Program Files/Python39/python.exe"')
            with tempfile.TemporaryDirectory() as tmp:
                t = Path(tmp) / "t.md"
                t.write_text('{{python}} "{{drafter_py}}" build', encoding="utf-8")
                text = render_template(t, {"drafter_py": Path("/skill/scripts/drafter.py")})
        self.assertEqual(text, '"C:/Program Files/Python39/python.exe" "/skill/scripts/drafter.py" build')


class CacheTest(unittest.TestCase):
    def test_locations(self):
        env = {k: v for k, v in os.environ.items() if k != "PDF_DRAFTER_CACHE"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch.object(render.sys, "platform", "win32"), \
                    mock.patch.dict(os.environ, {"LOCALAPPDATA": "C:\\Users\\u\\AppData\\Local"}):
                self.assertEqual(render.cache_root(), Path("C:\\Users\\u\\AppData\\Local") / "pdf-drafter")
            with mock.patch.object(render.sys, "platform", "darwin"):
                self.assertEqual(render.cache_root(), Path.home() / "Library" / "Caches" / "pdf-drafter")
            with mock.patch.object(render.sys, "platform", "linux"), mock.patch.dict(os.environ, {"XDG_CACHE_HOME": "/x"}):
                self.assertEqual(render.cache_root(), Path("/x/pdf-drafter"))
        with mock.patch.dict(os.environ, {"PDF_DRAFTER_CACHE": "/c"}):
            self.assertEqual(render.cache_root(), Path("/c"))


class BrowserDiscoveryTest(unittest.TestCase):
    ENV = {"PROGRAMFILES": "C:\\Program Files", "PROGRAMFILES(X86)": "C:\\Program Files (x86)",
           "LOCALAPPDATA": "C:\\Users\\u\\AppData\\Local"}
    EDGE = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe"
    CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"

    def find(self, present, env=None):
        with mock.patch.object(cdp.shutil, "which", return_value=None):
            return cdp.find_browser("win32", env or self.ENV, exists=lambda p: p in present)

    def test_windows_order(self):
        self.assertEqual(self.find({self.EDGE}), ("edge", self.EDGE))
        self.assertEqual(self.find({self.EDGE, self.CHROME}), ("chrome", self.CHROME))

    def test_env_override_and_missing(self):
        env = dict(self.ENV, PDF_DRAFTER_BROWSER="D:\\b\\chrome.exe")
        self.assertEqual(self.find({"D:\\b\\chrome.exe"}, env), ("chrome", "D:\\b\\chrome.exe"))
        with self.assertRaisesRegex(cdp.BrowserNotFound, "does not exist"):
            self.find(set(), dict(self.ENV, PDF_DRAFTER_BROWSER="D:\\none.exe"))
        with self.assertRaisesRegex(cdp.BrowserNotFound, "Edge"):
            self.find(set())

    def test_mac_order(self):
        chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        edge = "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"
        with mock.patch.object(cdp.shutil, "which", return_value=None):
            self.assertEqual(cdp.find_browser("darwin", {}, exists=lambda p: p == edge), ("edge", edge))
            self.assertEqual(cdp.find_browser("darwin", {}, exists=lambda p: p in (edge, chrome)), ("chrome", chrome))

    def test_launch_args(self):
        args = cdp.launch_args("chrome", "/tmp/p")
        for a in ("--headless=new", "--remote-debugging-port=0", "--user-data-dir=/tmp/p", "--no-first-run",
                  "--disable-extensions", "--disable-background-networking", "--proxy-server=http://127.0.0.1:9"):
            self.assertIn(a, args)

    def test_kill_tree_windows_uses_taskkill(self):
        proc = mock.Mock(pid=1234)
        proc.poll.return_value = None
        with mock.patch.object(cdp.subprocess, "run") as run:
            cdp.kill_tree(proc, platform="win32")
        self.assertEqual(run.call_args[0][0], ["taskkill", "/PID", "1234", "/T", "/F"])


class ConverterTest(unittest.TestCase):
    def test_windows_detection_order(self):
        found = convert.detect_converters("win32", ".pptx", has_powerpoint=lambda: True,
                                          find_soffice=lambda p: "C:\\LO\\soffice.exe")
        self.assertEqual(found, [("PowerPoint", "com"), ("LibreOffice", "C:\\LO\\soffice.exe")])
        key = convert.detect_converters("win32", ".key", has_powerpoint=lambda: True, find_soffice=lambda p: None)
        self.assertEqual(key, [])

    def test_mac_detection_order(self):
        found = convert.detect_converters("darwin", ".pptx", app_path=lambda b, a: "/Applications/" + a,
                                          find_soffice=lambda p: None)
        self.assertEqual([f[0] for f in found], ["PowerPoint", "Keynote"])
        key = convert.detect_converters("darwin", ".key", app_path=lambda b, a: "/Applications/" + a,
                                        find_soffice=lambda p: None)
        self.assertEqual([f[0] for f in key], ["Keynote"])

    def test_find_soffice_program_files(self):
        env = {"PROGRAMFILES": "C:\\Program Files"}
        p = convert.find_soffice("win32", env, which=lambda n: None,
                                 exists=lambda p: p == "C:\\Program Files\\LibreOffice\\program\\soffice.exe")
        self.assertEqual(p, "C:\\Program Files\\LibreOffice\\program\\soffice.exe")

    def test_powershell_args_and_no_converter(self):
        args = convert.powershell_args(Path("C:/t/convert.ps1"), Path("C:/t/a b.pptx"), Path("C:/t/out.pdf"))
        self.assertEqual(args[:7], ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                                    "Bypass", "-File", str(Path("C:/t/convert.ps1"))])
        self.assertIn(str(Path("C:/t/a b.pptx")), args)  # one argument, no shell quoting
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.pptx"
            src.write_bytes(b"x")
            with self.assertRaisesRegex(DrafterError, "PowerPoint or LibreOffice") as e:
                convert.convert_presentation(src, Path(tmp), platform="win32", converters=[])
            self.assertEqual(e.exception.code, 2)

    def test_com_conversion_runs_powershell(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.pptx"
            src.write_bytes(b"x")
            stage = Path(tmp) / "stage"
            stage.mkdir()

            def fake_run(args, label, timeout=0):
                self.assertEqual(args[0], "powershell.exe")
                (stage / "converted.pdf").write_bytes(b"%PDF-1.4")
                return ""
            with mock.patch.object(convert, "_run", fake_run):
                pdf, label = convert.convert_presentation(src, stage, platform="win32",
                                                          converters=[("PowerPoint", "com")])
            self.assertEqual(label, "PowerPoint")
            self.assertIn("SaveAs($Target, 32)", (stage / "convert.ps1").read_text(encoding="utf-8"))


class SaveDialogTest(unittest.TestCase):
    def test_unavailable_on_linux(self):
        with mock.patch.dict(os.environ, {savedialog.ENV: ""}):
            with self.assertRaises(savedialog.DialogUnavailable):
                savedialog.ask_save_path("deck.pdf", platform="linux")

    def test_windows_dialog(self):
        ok = mock.Mock(returncode=0, stdout="C:\\Users\\u\\Downloads\\덱\n", stderr="")
        with mock.patch.dict(os.environ, {savedialog.ENV: ""}), \
                mock.patch.object(savedialog.subprocess, "run", return_value=ok) as run:
            p = savedialog.ask_save_path("deck.pdf", platform="win32")
        self.assertEqual(p.name.endswith(".pdf"), True)
        args, kw = run.call_args
        self.assertIn("-STA", args[0])
        self.assertEqual(kw["env"]["PDF_DRAFTER_DLG_NAME"], "deck.pdf")
        self.assertEqual(kw["encoding"], "utf-8")

    def test_windows_failure_falls_back(self):
        bad = mock.Mock(returncode=1, stdout="", stderr="no forms")
        with mock.patch.dict(os.environ, {savedialog.ENV: ""}), \
                mock.patch.object(savedialog.subprocess, "run", return_value=bad):
            with self.assertRaises(savedialog.DialogUnavailable):
                savedialog.ask_save_path("deck.pdf", platform="win32")
        cancel = mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.dict(os.environ, {savedialog.ENV: ""}), \
                mock.patch.object(savedialog.subprocess, "run", return_value=cancel):
            self.assertIsNone(savedialog.ask_save_path("deck.pdf", platform="win32"))


class OpenTest(unittest.TestCase):
    def test_open_path(self):
        with mock.patch.object(util.os, "startfile", create=True) as sf:
            util.open_path(Path("C:/w/_gallery/index.html"), platform="win32")
        sf.assert_called_once()
        with mock.patch.object(util.subprocess, "run") as run:
            util.open_path(Path("/w/index.html"), platform="darwin")
        self.assertEqual(run.call_args[0][0][0], "open")
        with mock.patch("webbrowser.open") as wb:
            util.open_url("http://127.0.0.1:8765/")
        wb.assert_called_once_with("http://127.0.0.1:8765/")


class SmallPartsTest(unittest.TestCase):
    def test_font_match(self):
        used = [{"familyName": "Pretendard", "postScriptName": "Pretendard-Regular"}]
        self.assertTrue(render._font_match("pretendard", used))
        self.assertTrue(render._font_match("'Pretendard-Regular'", used))
        self.assertFalse(render._font_match("Noto Sans KR", used))

    def test_image_headers(self):
        def png(w, h):
            ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
            return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
        with tempfile.TemporaryDirectory() as tmp:
            cases = {"a.png": (png(300, 200), (300, 200)),
                     "a.gif": (b"GIF89a" + struct.pack("<HH", 40, 30) + b"\0" * 20, (40, 30)),
                     "a.bmp": (b"BM" + b"\0" * 16 + struct.pack("<ii", 64, -48) + b"\0" * 20, (64, 48)),
                     "a.jpg": (b"\xff\xd8\xff\xe0" + struct.pack(">H", 4) + b"\0\0" + b"\xff\xc0"
                               + struct.pack(">HBHH", 11, 8, 120, 160) + b"\0" * 8, (160, 120)),
                     "a.webp": (b"RIFF\0\0\0\0WEBPVP8X" + b"\0" * 8 + (99).to_bytes(3, "little")
                                + (49).to_bytes(3, "little"), (100, 50))}
            for name, (data, size) in cases.items():
                p = Path(tmp) / name
                p.write_bytes(data)
                self.assertEqual(imageinfo.read_size(p), size, name)

    def test_heic_on_windows_asks_for_conversion(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "photo.heic"
            p.write_bytes(b"x")
            with mock.patch.object(render.sys, "platform", "win32"):
                with self.assertRaisesRegex(DrafterError, "Convert photo.heic to PNG or JPEG") as e:
                    with render._decodable(p):
                        pass
            self.assertEqual(e.exception.code, 2)

    def test_safe_export_name(self):
        from drafter.export import _safe_name
        self.assertEqual(_safe_name('a/b:c*?"<>|'), "a_b_c")
        self.assertEqual(_safe_name("CON"), "_CON")


if __name__ == "__main__":
    unittest.main()
