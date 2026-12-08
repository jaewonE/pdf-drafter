"""serve: 127.0.0.1-only gallery server with a token-protected write API (DESIGN §7.1).

GET  /                      -> 302 /_gallery/
GET  /_gallery/ (index.html) -> gallery with <meta name="drafter-token"> injected
GET  /_gallery/data.js       -> fresh data with mode "live"
GET  /api/data               -> the data object (mode "live")
POST /api/select {page, attempt, note} | /api/unselect {page}
POST /api/feedback {page, attempt, text} | /api/feedback/dismiss {id}
All /api/* calls need header X-Drafter-Token. Paths outside the workspace and any path segment
starting with "." (.history, .git, locks) return 404.
"""
from __future__ import annotations

import hmac
import json
import mimetypes
import re
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple
from urllib.parse import unquote, urlsplit

from . import actions
from .gallery import build_data, data_js, write_gallery
from .util import DrafterError
from .workspace import Workspace

MAX_BODY = 1024 * 1024
HEAD_RE = re.compile(r"<head\b[^>]*>", re.I)


class DrafterServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # a busy port must fail so we try the next one

    def __init__(self, addr: Tuple[str, int], ws: Workspace, token: str):
        self.ws = ws
        self.token = token
        self.write_lock = threading.Lock()
        super().__init__(addr, Handler)

    def handle_error(self, request, client_address) -> None:
        """Browsers drop and reset connections (tab closed, reload, Ctrl+C): stay quiet about those."""
        import sys
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionError, TimeoutError, socket.timeout)):
            return
        sys.stderr.write("pdf-drafter serve: error handling %s %s: %s: %s\n"
                         % (client_address[0], client_address[1], type(exc).__name__, exc))

    @property
    def port(self) -> int:
        return self.server_address[1]


def _json_body(h: "Handler") -> dict:
    n = int(h.headers.get("Content-Length") or 0)
    if n <= 0:
        return {}
    if n > MAX_BODY:
        raise DrafterError("request body too large")
    raw = h.rfile.read(n)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise DrafterError("request body is not valid JSON")
    if not isinstance(data, dict):
        raise DrafterError("request body must be a JSON object")
    return data


def _str(d: dict, k: str, required: bool = True) -> Optional[str]:
    v = d.get(k)
    if v is None or v == "":
        if required:
            raise DrafterError("missing field %r" % k)
        return None
    if not isinstance(v, str):
        raise DrafterError("field %r must be a string" % k)
    return v


POST_ROUTES: Dict[str, Callable[[Workspace, dict], dict]] = {
    "/api/select": lambda ws, d: actions.do_select(ws, _str(d, "page"), _str(d, "attempt"), _str(d, "note", False)),
    "/api/unselect": lambda ws, d: actions.do_unselect(ws, _str(d, "page")),
    "/api/feedback": lambda ws, d: actions.do_feedback_add(ws, _str(d, "page"), _str(d, "attempt"), _str(d, "text")),
    "/api/feedback/dismiss": lambda ws, d: actions.do_feedback_dismiss(ws, _str(d, "id")),
}


class Handler(BaseHTTPRequestHandler):
    server: DrafterServer
    server_version = "pdf-drafter"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:  # quiet by default
        pass

    # ---------- responses ----------
    def _send(self, code: int, body: bytes, ctype: str, extra: Optional[Dict[str, str]] = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, obj: dict) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _err(self, code: int, msg: str) -> None:
        self._json(code, {"ok": False, "error": msg})

    # ---------- guards ----------
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        port = self.server.port
        return host in ("127.0.0.1:%d" % port, "localhost:%d" % port)

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        port = self.server.port
        return origin.lower() in ("http://127.0.0.1:%d" % port, "http://localhost:%d" % port)

    def _token_ok(self) -> bool:
        got = self.headers.get("X-Drafter-Token") or ""
        return hmac.compare_digest(got.encode(), self.server.token.encode())

    def _resolve(self, url_path: str) -> Optional[Path]:
        root = self.server.ws.root.resolve()
        parts = [p for p in unquote(url_path).split("/") if p]
        if any(p.startswith(".") or "\\" in p or "\x00" in p for p in parts):
            return None
        p = (root.joinpath(*parts)).resolve() if parts else root
        try:
            p.relative_to(root)
        except ValueError:
            return None
        return p

    # ---------- methods ----------
    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        if not self._host_ok():
            return self._err(403, "bad host")
        path = urlsplit(self.path).path
        if path == "/":
            return self._send(302, b"", "text/plain", {"Location": "/_gallery/"})
        if path.startswith("/api/"):
            if not self._token_ok():
                return self._err(403, "missing or wrong X-Drafter-Token")
            if path == "/api/data":
                try:
                    return self._json(200, build_data(self.server.ws, mode="live"))
                except Exception as e:
                    return self._err(500, str(e))
            return self._err(404, "unknown endpoint")
        if path in ("/_gallery", "/_gallery/", "/_gallery/index.html"):
            if path == "/_gallery":
                return self._send(301, b"", "text/plain", {"Location": "/_gallery/"})
            return self._gallery_index()
        if path == "/_gallery/data.js":
            body = data_js(build_data(self.server.ws, mode="live")).encode("utf-8")
            return self._send(200, body, "text/javascript; charset=utf-8")
        f = self._resolve(path)
        if f is None or not f.exists():
            return self._err(404, "not found")
        if f.is_dir():
            idx = f / "index.html"
            if not path.endswith("/"):
                return self._send(301, b"", "text/plain", {"Location": path + "/"})
            if not idx.is_file():
                return self._err(404, "not found")
            f = idx
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        if f.suffix == ".md":
            ctype = "text/plain; charset=utf-8"
        try:
            body = f.read_bytes()
        except OSError:
            return self._err(404, "not found")
        self._send(200, body, ctype)

    def _gallery_index(self) -> None:
        idx = self.server.ws.gallery_dir / "index.html"
        if not idx.is_file():
            return self._err(404, "gallery UI missing: run `gallery`")
        html = idx.read_text(encoding="utf-8")
        meta = '<meta name="drafter-token" content="%s">' % self.server.token
        m = HEAD_RE.search(html)
        html = html[:m.end()] + "\n" + meta + html[m.end():] if m else meta + html
        self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")

    def do_POST(self) -> None:
        if not self._host_ok() or not self._origin_ok():
            return self._err(403, "bad host or origin")
        path = urlsplit(self.path).path
        if not self._token_ok():
            return self._err(403, "missing or wrong X-Drafter-Token")
        route = POST_ROUTES.get(path)
        if route is None:
            return self._err(404, "unknown endpoint")
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            return self._err(415, "Content-Type must be application/json")
        try:
            body = _json_body(self)
            with self.server.write_lock:
                result = route(self.server.ws, body)
            out = {"ok": True}
            out.update(result)
            self._json(200, out)
        except DrafterError as e:
            self._json(400, {"ok": False, "error": e.message})
        except Exception as e:  # never crash the server thread
            self._json(500, {"ok": False, "error": "%s: %s" % (type(e).__name__, e)})


def make_server(ws: Workspace, port: int, tries: int = 20, token: Optional[str] = None) -> DrafterServer:
    token = token or secrets.token_urlsafe(24)
    last = None
    for p in range(port, port + max(1, tries)):
        try:
            return DrafterServer(("127.0.0.1", p), ws, token)
        except OSError as e:
            last = e
            if port == 0:
                break
    raise DrafterError("cannot listen on 127.0.0.1:%d-%d (%s)" % (port, port + tries - 1, last))


def serve(ws: Workspace, port: int, open_browser: bool, log=print) -> int:
    write_gallery(ws)
    srv = make_server(ws, port)
    url = "http://127.0.0.1:%d/" % srv.port
    log("pdf-drafter gallery (live): %s" % url)
    log("workspace: %s" % ws.root)
    log("press Ctrl+C to stop")
    if open_browser:
        import subprocess
        subprocess.run(["open", url], check=False)
    try:
        srv.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        log("stopped")
    finally:
        try:
            srv.server_close()
        except (KeyboardInterrupt, OSError):
            pass
    return 0


def port_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False
