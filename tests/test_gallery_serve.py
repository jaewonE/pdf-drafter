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
        self.assertEqual(set(data["workspace"]), {"title", "root", "size", "lang", "groups"})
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
        self.assertEqual(set(a["files"]), {"html", "image", "pdf", "report"})
        self.assertEqual(a["files"]["html"], "../pages/s01/attempts/r01-a/index.html")
        self.assertIsNone(a["files"]["image"])
        self.assertEqual(a["files"]["report"], "../pages/s01/attempts/r01-a/REPORT.md")
        self.assertIn("# report", a["report_text"])
        self.assertEqual(a["feedback"][0]["text"], "bigger title")
        self.assertEqual(atts["r01-b"]["children"], ["r02-a"])

    def test_excluded_page_hidden(self) -> None:
        self.cli("page", "add", "s02", "Hidden")
        cfg = json.loads(self.read("drafter.json"))
        cfg["exclude"] = ["s02"]
        (self.ws / "drafter.json").write_text(json.dumps(cfg))
        r = self.cli("gallery")
        ids = [p["id"] for p in load_data_js(Path(r["data"]))["pages"]]
        self.assertEqual(ids, ["s01"])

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
