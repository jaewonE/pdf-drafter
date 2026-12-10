"""Gallery data contract (DESIGN §7.1) and the serve API."""
from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from helpers import WorkspaceCase


def load_data_js(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    prefix = "window.DRAFTER = "
    assert text.startswith(prefix)
    return json.loads(text[len(prefix):].rstrip().rstrip(";"))


class GalleryDataTest(WorkspaceCase):
    def setUp(self) -> None:
        super().setUp()
        self.cli("round", "new", "s01", "--slots", "2")
        self.cli("round", "new", "s01", "--slots", "1", "--parent", "r01-b")
        self.cli("select", "s01", "r02-a", "--note", "chosen")
        self.cli("feedback", "add", "s01", "r01-a", "bigger title")
        (self.attempt("s01", "r01-a") / "REPORT.md").write_text("# report\nok")
        self.cli("inplace", "s01", "r01-a", "--reason", "x")

    def test_contract(self) -> None:
        r = self.cli("gallery")
        data = load_data_js(Path(r["data"]))
        for k in ("tool_version", "generated", "workspace", "skill", "mode", "decks", "pages"):
            self.assertIn(k, data)
        self.assertEqual(data["mode"], "static")
        self.assertEqual(set(data["workspace"]), {"title", "root", "size", "lang", "groups", "gallery_mode"})
        self.assertEqual(data["workspace"]["gallery_mode"], "live")  # missing in drafter.json -> live
        self.assertTrue(Path(data["skill"]["drafter_py"]).is_file())
        self.assertEqual(data["decks"][0]["name"], "main")
        self.assertIsNone(data["decks"][0]["latest"])
        page = data["pages"][0]
        for k in ("id", "group", "title", "brief", "selected", "selection_note", "lineage", "superseded",
                  "open_feedback", "latest", "rounds"):
            self.assertIn(k, page)
        self.assertEqual(page["selected"], "r02-a")
        self.assertEqual(page["selection_note"], "chosen")
        self.assertEqual(page["lineage"], ["r01-b", "r02-a"])
        self.assertEqual(page["open_feedback"], 1)
        self.assertEqual(page["brief"], "../pages/s01/BRIEF.md")
        self.assertEqual([r["round"] for r in page["rounds"]], [1, 2])
        self.assertEqual(page["rounds"][1]["parent_summary"], "r01-b")
        atts = {a["id"]: a for r in page["rounds"] for a in r["attempts"]}
        self.assertEqual(sorted(atts), ["r01-a", "r01-b", "r02-a"])  # .history not included
        a = atts["r01-a"]
        for k in ("id", "round", "slot", "variant", "parent", "refs", "children", "title", "summary", "producer",
                  "created", "status", "build", "files", "report_text", "feedback"):
            self.assertIn(k, a)
        self.assertEqual(set(a["files"]), {"html", "standalone", "image", "image_hd", "pdf", "report"})
        self.assertEqual(a["files"]["html"], "../pages/s01/attempts/r01-a/index.html")
        self.assertIsNone(a["files"]["image"])
        self.assertEqual(a["files"]["report"], "../pages/s01/attempts/r01-a/REPORT.md")
        self.assertIn("# report", a["report_text"])
        self.assertEqual(a["feedback"][0]["text"], "bigger title")
        self.assertEqual(atts["r01-b"]["children"], ["r02-a"])

    def test_checks_and_producer_in_data(self) -> None:
        self.fill_meta("s01", "r01-a", assigned_producer="Codex high",
                       resolved_producer={"ok": True, "model_id": "gpt-x", "effort": "high"},
                       theme="default", library_rev="20261210T000000")
        out = self.attempt("s01", "r01-a") / "out"
        out.mkdir(exist_ok=True)
        small = [{"selector": "p.a%d" % i, "px": 12, "text": "tiny"} for i in range(7)]
        (out / "build.json").write_text(json.dumps({
            "ok": False, "errors": ["overflow"], "warnings": ["type3_fonts", "min_font_px"], "checks": {
                "meta": {"status": "pass", "items": []},
                "blur_effects": {"status": "off", "items": []},
                "type3_fonts": {"status": "warn", "items": [{"detail": "Type 3 font x"}], "message": "use a file"},
                "min_font_px": {"status": "warn", "items": small, "message": "below 16px"},
                "overflow": {"status": "fail", "items": [{"selector": "div", "kind": "clipped"}]},
            }}), encoding="utf-8")
        data = load_data_js(Path(self.cli("gallery")["data"]))
        a = {a["id"]: a for r in data["pages"][0]["rounds"] for a in r["attempts"]}["r01-a"]
        self.assertEqual(a["assigned_producer"], "Codex high")
        self.assertEqual(a["resolved_producer"]["model_id"], "gpt-x")
        self.assertEqual((a["theme"], a["library_rev"]), ("default", "20261210T000000"))
        checks = a["build"]["checks"]
        self.assertEqual([(c["name"], c["status"]) for c in checks],
                         [("overflow", "fail"), ("min_font_px", "warn"), ("type3_fonts", "warn")])
        self.assertEqual(checks[0]["items"], ["div · clipped"])
        self.assertEqual((len(checks[1]["items"]), checks[1]["more"]), (5, 2))
        self.assertEqual(checks[1]["items"][0], "p.a0 · 12px · 'tiny'")
        self.assertEqual(checks[2]["message"], "use a file")

    def test_excluded_page_hidden(self) -> None:
        self.cli("page", "add", "s02", "Hidden")
        cfg = json.loads(self.read("drafter.json"))
        cfg["exclude"] = ["s02"]
        (self.ws / "drafter.json").write_text(json.dumps(cfg))
        r = self.cli("gallery")
        ids = [p["id"] for p in load_data_js(Path(r["data"]))["pages"]]
        self.assertEqual(ids, ["s01"])

    def test_gallery_mode(self) -> None:
        cfg = json.loads(self.read("drafter.json"))
        cfg["gallery_mode"] = "file"
        (self.ws / "drafter.json").write_text(json.dumps(cfg))
        r = self.cli("gallery")
        self.assertEqual(load_data_js(Path(r["data"]))["workspace"]["gallery_mode"], "file")
        for bad in ("static", 1, None):  # only a missing key defaults to live
            cfg["gallery_mode"] = bad
            (self.ws / "drafter.json").write_text(json.dumps(cfg))
            data = self.cli("status", expect=2)
            self.assertIn("gallery_mode", data["error"])

    def test_dev_folder_not_copied(self) -> None:
        self.cli("gallery")
        self.assertFalse((self.ws / "_gallery" / "dev").exists())


class ServeTest(WorkspaceCase):
    def setUp(self) -> None:
        super().setUp()
        self.cli("round", "new", "s01", "--slots", "2")
        self.cli("gallery")
        from drafter.serve import make_server
        from drafter.workspace import Workspace
        idx = self.ws / "_gallery" / "index.html"
        if not idx.exists():  # gallery UI is optional for this test
            idx.write_text("<!doctype html><html><head><title>g</title></head><body></body></html>")
        self.srv = make_server(Workspace.load(self.ws), 0, token="tok123")
        self.base = "http://127.0.0.1:%d" % self.srv.port
        self.thread = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def req(self, path: str, body=None, token: str = "tok123", headers=None, method=None):
        h = {"X-Drafter-Token": token} if token else {}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None

        opener = urllib.request.build_opener(NoRedirect)
        try:
            with opener.open(r, timeout=10) as resp:
                return resp.status, resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def test_index_redirect_and_token_meta(self) -> None:
        code, _, headers = self.req("/", token="")
        self.assertEqual(code, 302)
        self.assertEqual(headers["Location"], "/_gallery/")
        code, body, _ = self.req("/_gallery/", token="")
        self.assertEqual(code, 200)
        self.assertIn(b'<meta name="drafter-token" content="tok123">', body)
        self.assertLess(body.index(b"<head"), body.index(b"drafter-token"))

    def test_data_live(self) -> None:
        code, body, _ = self.req("/api/data")
        self.assertEqual(code, 200)
        data = json.loads(body)
        self.assertEqual(data["mode"], "live")
        self.assertIn("pages", data)
        code, body, _ = self.req("/_gallery/data.js", token="")
        self.assertEqual(code, 200)
        self.assertIn(b'"mode": "live"', body)
        code, body, _ = self.req("/api/data", token="wrong")
        self.assertEqual(code, 403)
        self.assertFalse(json.loads(body)["ok"])

    def test_ping_without_token(self) -> None:
        code, body, _ = self.req("/api/ping", token="")
        self.assertEqual(code, 200, body)
        d = json.loads(body)
        self.assertEqual(d, {"ok": True, "workspace_root": str(self.ws), "title": "Test", "version": d["version"],
                             "pid": d["pid"]})
        self.assertTrue(d["version"])
        code, _, _ = self.req("/api/ping", token="", headers={"Host": "evil.example:80"})
        self.assertEqual(code, 403)
        code, _, _ = self.req("/.drafter/serve.json", token="")
        self.assertEqual(code, 404)

    def test_write_api(self) -> None:
        code, body, _ = self.req("/api/select", {"page": "s01", "attempt": "r01-b", "note": "pick"})
        self.assertEqual(code, 200, body)
        self.assertTrue(json.loads(body)["ok"])
        self.assertEqual(self.state()["selections"]["s01"]["attempt"], "r01-b")
        code, body, _ = self.req("/api/feedback", {"page": "s01", "attempt": "r01-a", "text": "move logo"})
        self.assertEqual(code, 200, body)
        fid = json.loads(body)["feedback"]["id"]
        code, body, _ = self.req("/api/feedback/dismiss", {"id": fid})
        self.assertEqual(code, 200, body)
        code, body, _ = self.req("/api/unselect", {"page": "s01"})
        self.assertEqual(code, 200, body)
        st = self.state()
        self.assertNotIn("s01", st["selections"])
        self.assertEqual(st["feedback"][0]["status"], "dismissed")
        # data.js refreshed after writes
        self.assertIn("move logo", (self.ws / "_gallery" / "data.js").read_text(encoding="utf-8"))

    def test_write_api_errors(self) -> None:
        code, body, _ = self.req("/api/select", {"page": "s01", "attempt": "r01-b"}, token="")
        self.assertEqual(code, 403)
        code, body, _ = self.req("/api/select", {"page": "s01", "attempt": "r09-z"})
        self.assertEqual(code, 400)
        self.assertFalse(json.loads(body)["ok"])
        code, body, _ = self.req("/api/select", {"page": "s01"})
        self.assertEqual(code, 400)
        code, body, _ = self.req("/api/nope", {})
        self.assertEqual(code, 404)
        code, body, _ = self.req("/api/select", {"page": "s01", "attempt": "r01-a"},
                                 headers={"Origin": "http://evil.example"})
        self.assertEqual(code, 403)
        code, body, _ = self.req("/api/data", headers={"Host": "evil.example:80"})
        self.assertEqual(code, 403)

    def test_export_api_without_dialog(self) -> None:
        """No dialog is shown in tests: PDF_DRAFTER_SAVE_PATH="-" acts as Cancel."""
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"PDF_DRAFTER_SAVE_PATH": "-"}):
            code, body, _ = self.req("/api/export", {"kind": "bogus"})
            self.assertEqual(code, 400)
            code, body, _ = self.req("/api/export", {"kind": "pdf"})  # nothing selected yet
            self.assertEqual(code, 400)
            res = json.loads(body)
            self.assertFalse(res["ok"])
            self.assertEqual(res["missing"], ["s01"])
            code, body, _ = self.req("/api/export", {"kind": "zip_selected"}, token="")
            self.assertEqual(code, 403)
            self.cli("select", "s01", "r01-a")
            code, body, _ = self.req("/api/export", {"kind": "zip_selected"})
            self.assertEqual(code, 200, body)
            self.assertEqual(json.loads(body), {"ok": False, "cancelled": True})
            # zip_all needs a built attempt; checked before any dialog
            code, body, _ = self.req("/api/export", {"kind": "zip_all"})
            self.assertEqual(code, 400)

    def test_save_path_env(self) -> None:
        import os
        from unittest import mock
        from drafter.savedialog import ask_save_path
        with mock.patch.dict(os.environ, {"PDF_DRAFTER_SAVE_PATH": str(self.tmp)}):
            self.assertEqual(ask_save_path("a.zip"), self.tmp / "a.zip")
        with mock.patch.dict(os.environ, {"PDF_DRAFTER_SAVE_PATH": str(self.tmp / "out")}):
            self.assertEqual(ask_save_path("a.zip"), self.tmp / "out.zip")
        with mock.patch.dict(os.environ, {"PDF_DRAFTER_SAVE_PATH": "-"}):
            self.assertIsNone(ask_save_path("a.pdf"))

    def test_disconnect_errors_are_quiet(self) -> None:
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            for exc in (BrokenPipeError(32, "Broken pipe"), ConnectionResetError(54, "reset")):
                try:
                    raise exc
                except OSError:
                    self.srv.handle_error(None, ("127.0.0.1", 1))
        self.assertEqual(buf.getvalue(), "")
        with contextlib.redirect_stderr(buf):
            try:
                raise ValueError("boom")
            except ValueError:
                self.srv.handle_error(None, ("127.0.0.1", 1))
        self.assertIn("ValueError: boom", buf.getvalue())
        self.assertNotIn("Traceback", buf.getvalue())

    def test_static_files_and_hidden_paths(self) -> None:
        code, body, _ = self.req("/pages/s01/BRIEF.md", token="")
        self.assertEqual(code, 200)
        self.cli("inplace", "s01", "r01-a", "--reason", "x")
        hist = self.cli("history", "s01", "r01-a")["history"][0]["snapshot"]
        for path in ("/" + hist + "/index.html", "/pages/s01/attempts/.history/", "/../../etc/passwd",
                     "/%2e%2e/%2e%2e/etc/passwd", "/pages/s01/attempts/.round.lock", "/nope.txt"):
            code, body, _ = self.req(path, token="")
            self.assertEqual(code, 404, path)


if __name__ == "__main__":
    unittest.main()


class ServeProcessTest(WorkspaceCase):
    """Real `serve` processes: serve.json, reuse, two workspaces, --status/--stop (DESIGN §12.7)."""

    def setUp(self) -> None:
        super().setUp()
        self.procs = []
        self.ws2 = self.tmp / "ws2"
        self.ws2.mkdir()
        from helpers import run
        code, _, out = run(self.ws2, "init", "--title", "Second")
        self.assertEqual(code, 0, out)

    def tearDown(self) -> None:
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.communicate(timeout=10)
        super().tearDown()

    def start(self, ws: Path, port: int):
        import subprocess
        import sys
        import time
        from helpers import DRAFTER_PY
        p = subprocess.Popen([sys.executable, str(DRAFTER_PY), "serve", "--port", str(port)], cwd=str(ws),
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.procs.append(p)
        f = ws / ".drafter" / "serve.json"
        for _ in range(200):
            if f.is_file():
                rec = json.loads(f.read_text())
                if rec.get("pid") == p.pid:
                    return p, rec
            self.assertIsNone(p.poll(), "serve exited early")
            time.sleep(0.05)
        self.fail("serve.json not written")

    @staticmethod
    def free_port() -> int:
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def test_two_workspaces_reuse_status_stop(self) -> None:
        from helpers import run
        port = self.free_port()
        p1, rec1 = self.start(self.ws, port)
        self.assertEqual(rec1["port"], port)
        self.assertEqual(rec1["url"], "http://127.0.0.1:%d/" % port)
        self.assertEqual(rec1["workspace_root"], str(self.ws))
        self.assertEqual(len(rec1["token_sha256"]), 64)
        for k in ("pid", "started"):
            self.assertIn(k, rec1)
        # a second workspace on the same first port gets another port
        p2, rec2 = self.start(self.ws2, port)
        self.assertNotEqual(rec2["port"], rec1["port"])
        with urllib.request.urlopen(rec2["url"] + "api/ping", timeout=5) as r:
            self.assertEqual(json.loads(r.read())["workspace_root"], str(self.ws2))
        # the same workspace again: reuse, exit 0 quickly, no new server
        code, data, out = run(self.ws, "serve", "--port", str(self.free_port()), timeout=20)
        self.assertEqual(code, 0, out)
        self.assertEqual(data["reused"], True)
        self.assertEqual(data["url"], rec1["url"])
        self.assertEqual(data["pid"], p1.pid)
        code, _, out = run(self.ws, "serve", as_json=False, timeout=20)
        self.assertEqual(code, 0, out)
        self.assertIn(rec1["url"], out)
        self.assertEqual(json.loads((self.ws / ".drafter" / "serve.json").read_text())["pid"], p1.pid)
        # status (also from a subfolder)
        code, data, out = run(self.ws / "pages", "serve", "--status")
        self.assertEqual(code, 0, out)
        self.assertEqual((data["running"], data["url"], data["pid"]), (True, rec1["url"], p1.pid))
        code, _, out = run(self.ws, "serve", "--status", as_json=False)
        self.assertEqual(out.strip(), rec1["url"])
        code, _, out = run(self.ws, "serve", "--status", "--stop")
        self.assertEqual(code, 2, out)
        # stop ws: process exits cleanly, serve.json removed, ws2 untouched
        code, data, out = run(self.ws, "serve", "--stop", timeout=30)
        self.assertEqual(code, 0, out)
        self.assertTrue(data["stopped"])
        p1.communicate(timeout=10)
        self.assertEqual(p1.returncode, 0)
        self.assertFalse((self.ws / ".drafter" / "serve.json").exists())
        code, data, out = run(self.ws, "serve", "--status")
        self.assertEqual(code, 1, out)
        self.assertFalse(data["running"])
        code, data, out = run(self.ws, "serve", "--stop")
        self.assertEqual(code, 1, out)
        self.assertIsNone(p2.poll())
        code, data, _ = run(self.ws2, "serve", "--status")
        self.assertEqual((code, data["url"]), (0, rec2["url"]))
        code, _, out = run(self.ws2, "serve", "--stop", timeout=30)
        self.assertEqual(code, 0, out)
        p2.communicate(timeout=10)
        self.assertFalse((self.ws2 / ".drafter" / "serve.json").exists())

    def test_concurrent_start_same_workspace(self) -> None:
        """Two `serve` started at once: one serves, the other reuses it and exits 0."""
        import subprocess
        import sys
        import time
        from helpers import DRAFTER_PY, run
        port = self.free_port()
        ps = [subprocess.Popen([sys.executable, str(DRAFTER_PY), "serve", "--port", str(port), "--json"],
                               cwd=str(self.ws), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
              for _ in range(2)]
        self.procs.extend(ps)
        deadline = time.monotonic() + 30
        while all(p.poll() is None for p in ps) and time.monotonic() < deadline:
            time.sleep(0.05)
        done = [p for p in ps if p.poll() is not None]
        self.assertEqual(len(done), 1, "exactly one serve should have exited (reused)")
        out, _ = done[0].communicate(timeout=5)
        self.assertEqual(done[0].returncode, 0)
        self.assertTrue(json.loads(out)["reused"])
        live = [p for p in ps if p is not done[0]][0]
        code, data, out = run(self.ws, "serve", "--status")
        self.assertEqual((code, data["pid"]), (0, live.pid), out)
        code, _, out = run(self.ws, "serve", "--stop", timeout=30)
        self.assertEqual(code, 0, out)

    def test_stale_serve_file(self) -> None:
        """A dead pid, or a live process that is not this workspace's server, is not reused."""
        import os
        from helpers import run
        d = self.ws / ".drafter"
        d.mkdir(exist_ok=True)
        f = d / "serve.json"
        port = self.free_port()
        f.write_text(json.dumps({"pid": 999999, "port": port, "url": "http://127.0.0.1:%d/" % port}))
        code, data, _ = run(self.ws, "serve", "--status")
        self.assertEqual(code, 1)
        self.assertFalse(f.exists())  # stale record cleaned up
        # ws2's live server recorded in ws's serve.json: pid alive, but ping names another root
        p2, rec2 = self.start(self.ws2, self.free_port())
        f.write_text(json.dumps(rec2))
        code, _, _ = run(self.ws, "serve", "--stop")
        self.assertEqual(code, 1)
        self.assertIsNone(p2.poll())  # not killed
        # our own pid (alive, nothing listening on the port): not reused either
        f.write_text(json.dumps({"pid": os.getpid(), "port": self.free_port(), "url": "x"}))
        code, _, _ = run(self.ws, "serve", "--status")
        self.assertEqual(code, 1)


class ServeInterruptTest(WorkspaceCase):
    def test_ctrl_c_exits_quietly(self) -> None:
        """Ctrl+C while a browser holds open and reset connections: exit 0, no traceback."""
        import signal
        import socket
        import subprocess
        import sys
        import time
        from helpers import DRAFTER_PY
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        p = subprocess.Popen([sys.executable, str(DRAFTER_PY), "serve", "--port", str(port)], cwd=str(self.ws),
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen("http://127.0.0.1:%d/_gallery/data.js" % port, timeout=1).read()
                    break
                except Exception:
                    time.sleep(0.1)
            held = []
            for _ in range(3):
                c = socket.create_connection(("127.0.0.1", port))
                c.sendall(b"GET /_gallery/data.js HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n\r\n" % port)
                held.append(c)
            c = socket.create_connection(("127.0.0.1", port))
            c.sendall(b"GET /_gallery/data.js HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n\r\n" % port)
            c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
            c.close()
            time.sleep(0.5)
            p.send_signal(signal.SIGINT)
            out, err = p.communicate(timeout=20)
        finally:
            if p.poll() is None:
                p.kill()
            for c in locals().get("held", []):
                c.close()
        self.assertEqual(p.returncode, 0, err)
        self.assertIn(b"stopped", out)
        self.assertNotIn(b"Traceback", err)
        self.assertEqual(err.strip(), b"")
