"""serve: 127.0.0.1-only gallery server with a token-protected write API (DESIGN §7.1).

GET  /                      -> 302 /_gallery/
GET  /_gallery/ (index.html) -> gallery with <meta name="drafter-token"> injected
GET  /_gallery/data.js       -> fresh data with mode "live"
GET  /api/data               -> the data object (mode "live")
GET  /api/ping               -> {ok, workspace_root, title, version} (no token needed; DESIGN §12.7)
GET  /api/settings           -> current settings\nPOST /api/settings {key: value, ...}\nPOST /api/select {page, attempt, note} | /api/unselect {page}
POST /api/feedback {page, attempt, text} | /api/feedback/dismiss {id}
POST /api/export {kind: "pdf"|"zip_selected"|"zip_all", deck?} -> save dialog (macOS osascript, Windows
     PowerShell), then write there. {ok:true, path, ...} | {ok:false, cancelled:true} | {ok:false, error, missing?}
     Without a usable dialog: {ok:true, download: "/api/export/<id>", name} and the file is kept for one
     download (GET /api/export/<id>, random id, no token header needed, Content-Disposition: attachment).
POST /api/shutdown           -> stops the server; needs header X-Drafter-Stop (the stop token in serve.json)
All other /api/* calls need header X-Drafter-Token. Paths outside the workspace and any path segment
starting with "." (.history, .git, .drafter, locks) return 404.

A running server records itself in <workspace>/.drafter/serve.json (pid, port, url, token hash, stop token,
start time, workspace root). `serve` reuses a live server of the same workspace instead of starting another;
`serve --status` / `serve --stop` read the same file. A server counts as running only when /api/ping on its
port names this workspace (no process signals: they do not work the same on Windows). The file is removed
when the server stops.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import signal
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple
from urllib.parse import unquote, urlsplit

from . import TOOL_VERSION, actions, settings
from .gallery import build_data, data_js, refresh_quiet, write_gallery
from .util import IS_WINDOWS, DrafterError, file_lock, now_iso, write_json_atomic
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
        self.export_lock = threading.Lock()  # one save dialog at a time
        self.stop_token = secrets.token_urlsafe(24)
        self.downloads: Dict[str, Tuple[Path, str]] = {}  # id -> (file, name) for the download fallback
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


def _set_settings(ws, changes):
    values = settings.set_settings(ws, changes)
    warning = refresh_quiet(ws)
    return {"settings": values, "warnings": [warning] if warning else []}


POST_ROUTES: Dict[str, Callable[[Workspace, dict], dict]] = {
    "/api/settings": _set_settings,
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
        if path == "/api/ping":
            ws = self.server.ws
            return self._json(200, {"ok": True, "workspace_root": str(ws.root), "title": ws.title,
                                    "version": TOOL_VERSION, "pid": os.getpid()})
        if path.startswith("/api/export/"):
            return self._download(path[len("/api/export/"):])
        if path.startswith("/api/"):
            if not self._token_ok():
                return self._err(403, "missing or wrong X-Drafter-Token")
            if path in ("/api/data", "/api/settings"):
                try:
                    ws = Workspace.load(self.server.ws.root)
                    data = (build_data(ws, mode="live") if path == "/api/data" else
                            {"ok": True, "settings": settings.get_settings(ws)})
                    return self._json(200, data)
                except Exception as e:
                    return self._err(500, str(e))
            return self._err(404, "unknown endpoint")
        if path in ("/_gallery", "/_gallery/", "/_gallery/index.html"):
            if path == "/_gallery":
                return self._send(301, b"", "text/plain", {"Location": "/_gallery/"})
            return self._gallery_index()
        if path == "/_gallery/data.js":
            body = data_js(build_data(Workspace.load(self.server.ws.root), mode="live")).encode("utf-8")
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

    def _download(self, key: str) -> None:
        """One-time download of an export prepared when no save dialog was available."""
        item = self.server.downloads.pop(key, None) if re.fullmatch(r"[A-Za-z0-9_-]{16,}", key) else None
        if item is None:
            return self._err(404, "not found")
        f, name = item
        try:
            body = f.read_bytes()
        except OSError:
            return self._err(404, "not found")
        finally:
            try:
                f.unlink()
            except OSError:
                pass
        from urllib.parse import quote
        ascii_name = re.sub(r'[^A-Za-z0-9._-]', "_", name) or "export"
        ctype = "application/pdf" if name.lower().endswith(".pdf") else "application/zip"
        self._send(200, body, ctype, {"Content-Disposition": "attachment; filename=\"%s\"; filename*=UTF-8''%s"
                                      % (ascii_name, quote(name))})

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
        if path == "/api/shutdown":
            got = self.headers.get("X-Drafter-Stop") or ""
            if not hmac.compare_digest(got.encode(), self.server.stop_token.encode()):
                return self._err(403, "missing or wrong X-Drafter-Stop")
            self._json(200, {"ok": True, "stopping": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if not self._token_ok():
            return self._err(403, "missing or wrong X-Drafter-Token")
        route = POST_ROUTES.get(path)
        if route is None and path != "/api/export":
            return self._err(404, "unknown endpoint")
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            return self._err(415, "Content-Type must be application/json")
        try:
            body = _json_body(self)
            if route is None:
                result = do_export(self.server, body)
            else:
                with self.server.write_lock:
                    result = route(Workspace.load(self.server.ws.root), body)
            out = {"ok": True}
            out.update(result)
            self._json(200, out)
        except DrafterError as e:
            out = {"ok": False, "error": e.message}
            out.update({k: v for k, v in e.data.items() if k not in ("ok", "error")})
            self._json(400, out)
        except Exception as e:  # never crash the server thread
            self._json(500, {"ok": False, "error": "%s: %s" % (type(e).__name__, e)})


def do_export(srv: DrafterServer, d: dict) -> dict:
    """Precheck, ask where to save (no lock held while the dialog is open), then write."""
    from .export import EXPORT_KINDS, default_name, export_precheck, run_export
    from .savedialog import DialogUnavailable, ask_save_path
    kind = _str(d, "kind")
    if kind not in EXPORT_KINDS:
        raise DrafterError("kind must be one of: %s" % ", ".join(EXPORT_KINDS))
    deck = _str(d, "deck", False)
    ws = Workspace.load(srv.ws.root)
    if not srv.export_lock.acquire(blocking=False):
        raise DrafterError("another export is in progress")
    try:
        export_precheck(ws, kind, deck)
        prompts = {"pdf": "Export PDF", "zip_selected": "Export selected images (zip)",
                   "zip_all": "Export images of all versions (zip)"}
        name = default_name(ws, kind, deck)
        download = None
        try:
            path = ask_save_path(name, prompts[kind])
        except DialogUnavailable:
            # No save dialog here (or it failed): write to a private file, the browser downloads it.
            download = secrets.token_urlsafe(18)
            folder = ws.runtime_dir / "exports"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / ("%s%s" % (download, Path(name).suffix))
        if path is None:
            return {"ok": False, "cancelled": True}
        with srv.write_lock:
            ws = Workspace.load(srv.ws.root)
            r = run_export(ws, kind, deck, path, log=lambda s: None)
        if download is not None:
            srv.downloads[download] = (Path(r["path"]), name)
            r = dict(r)
            r.update(download="/api/export/" + download, name=name, path=None)
        if kind == "pdf":
            from .gallery import refresh_quiet
            refresh_quiet(ws)
        return r
    finally:
        srv.export_lock.release()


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


# ---------- serve.json: find, reuse, stop (DESIGN §12.7) ----------

def serve_file(ws: Workspace) -> Path:
    return ws.runtime_dir / "serve.json"


def ping(port: int, timeout: float = 2.0) -> Optional[dict]:
    """GET /api/ping on 127.0.0.1:port; None when nothing (or not pdf-drafter) answers."""
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", "/api/ping", headers={"Host": "127.0.0.1:%d" % port})
        resp = conn.getresponse()
        body = resp.read(65536)
        if resp.status != 200:
            return None
        data = json.loads(body.decode("utf-8"))
        return data if isinstance(data, dict) and data.get("ok") is True else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def running_server(ws: Workspace, cleanup: bool = True) -> Optional[dict]:
    """The serve.json record when its process is alive and its /api/ping names this workspace.

    A stale record (dead pid, no answer, other workspace) is removed when `cleanup` is true.
    """
    f = serve_file(ws)
    try:
        rec = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = False
    if isinstance(rec, dict) and isinstance(rec.get("pid"), int) and isinstance(rec.get("port"), int):
        p = ping(rec["port"])
        ok = p is not None and p.get("workspace_root") == str(ws.root) and p.get("pid", rec["pid"]) == rec["pid"]
    if ok:
        return rec
    if cleanup:
        try:
            f.unlink()
        except OSError:
            pass
    return None


def _write_serve_file(ws: Workspace, srv: DrafterServer, url: str) -> None:
    write_json_atomic(serve_file(ws), {
        "pid": os.getpid(),
        "port": srv.port,
        "url": url,
        "token_sha256": hashlib.sha256(srv.token.encode("utf-8")).hexdigest(),
        "stop_token": srv.stop_token,
        "started": now_iso(),
        "workspace_root": str(ws.root),
    })


def _remove_serve_file(ws: Workspace) -> None:
    """Remove serve.json only if it is still ours (another server may have replaced it)."""
    f = serve_file(ws)
    try:
        rec = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(rec, dict) and rec.get("pid") == os.getpid():
            f.unlink()
    except (OSError, ValueError):
        pass


def _open(url: str) -> None:
    from .util import open_url
    open_url(url)


def serve_status(ws: Workspace) -> Optional[dict]:
    return running_server(ws)


def request_shutdown(port: int, stop_token: str, timeout: float = 5.0) -> bool:
    """POST /api/shutdown with the stop token; True when the server accepted."""
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("POST", "/api/shutdown", body=b"{}", headers={
            "Host": "127.0.0.1:%d" % port, "Content-Type": "application/json", "X-Drafter-Stop": stop_token})
        resp = conn.getresponse()
        resp.read(65536)
        return resp.status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def serve_stop(ws: Workspace, wait: float = 10.0) -> Optional[dict]:
    """Ask the verified server of this workspace to stop (POST /api/shutdown) and wait until it no
    longer answers. None when none runs. Never signals a process (a stale pid may be reused)."""
    rec = running_server(ws)
    if rec is None:
        return None
    f = serve_file(ws)
    token = rec.get("stop_token")
    if isinstance(token, str) and token:
        request_shutdown(rec["port"], token)
    elif not IS_WINDOWS:
        # serve.json from pdf-drafter < 3.0 has no stop token: the old SIGTERM path, ping-verified above.
        try:
            os.kill(rec["pid"], signal.SIGTERM)
        except OSError:
            pass

    def gone() -> bool:
        return ping(rec["port"], timeout=0.5) is None

    deadline = time.monotonic() + wait
    while not gone() and time.monotonic() < deadline:
        time.sleep(0.05)
    exited = gone()
    if exited:
        try:  # the server removes it itself; this covers a server killed mid-way
            f.unlink()
        except OSError:
            pass
    out = dict(rec)
    out["exited"] = exited
    return out


def serve(ws: Workspace, port: int, open_browser: bool, log=print, on_reuse=None) -> int:
    # The lock makes "is one running? / start one and record it" atomic across concurrent `serve` calls.
    with file_lock(ws.runtime_dir / "serve.lock"):
        rec = running_server(ws)
        if rec is None:
            write_gallery(ws)
            srv = make_server(ws, port)
            url = "http://127.0.0.1:%d/" % srv.port
            try:
                _write_serve_file(ws, srv, url)
            except BaseException:
                srv.server_close()
                raise
    if rec is not None:
        log("pdf-drafter gallery (live) is already running: %s" % rec["url"])
        log("workspace: %s (pid %d; stop it with `serve --stop`)" % (ws.root, rec["pid"]))
        if on_reuse is not None:
            on_reuse(rec)
        if open_browser:
            _open(rec["url"])
        return 0
    prev_term = None
    if threading.current_thread() is threading.main_thread() and hasattr(signal, "SIGTERM") and not IS_WINDOWS:
        def _on_term(signum, frame):  # `serve --stop` -> same clean exit as Ctrl+C
            raise KeyboardInterrupt
        prev_term = signal.signal(signal.SIGTERM, _on_term)
    try:
        log("pdf-drafter gallery (live): %s" % url)
        log("workspace: %s" % ws.root)
        log("press Ctrl+C to stop")
        if open_browser:
            _open(url)
        srv.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        log("stopped")
    finally:
        try:
            srv.server_close()
        except (KeyboardInterrupt, OSError):
            pass
        _remove_serve_file(ws)
        if prev_term is not None:
            signal.signal(signal.SIGTERM, prev_term)
    return 0


def port_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False
