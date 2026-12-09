"""Minimal Chrome DevTools Protocol client and headless browser process (DESIGN §14.2).

Standard library only: a WebSocket client (RFC 6455, client side, text frames) over `socket`,
and the CDP methods pdf-drafter needs (Target, Page, Runtime, Fetch, CSS, DOM, Emulation,
Browser). One browser process per command; pages are separate targets on one connection
(flattened sessions).

Browser: Chrome -> Edge -> Chromium, or PDF_DRAFTER_BROWSER. Started with a temporary profile,
`--remote-debugging-port=0` (the port is read from DevToolsActivePort), no window, and
stopped together with its child processes.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

ENV_BROWSER = "PDF_DRAFTER_BROWSER"
LAUNCH_TIMEOUT_S = 30


class CDPError(Exception):
    """A protocol, connection or browser failure. `timeout` marks deadline overruns."""

    def __init__(self, message: str, timeout: bool = False):
        super().__init__(message)
        self.message = message
        self.timeout = timeout


class BrowserNotFound(Exception):
    pass


# ---------- browser discovery ----------

def _mac_candidates() -> List[Tuple[str, str]]:
    apps = [("chrome", "Google Chrome.app/Contents/MacOS/Google Chrome"),
            ("edge", "Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            ("chromium", "Chromium.app/Contents/MacOS/Chromium")]
    out = []
    for engine, rel in apps:
        for base in ("/Applications", str(Path.home() / "Applications")):
            out.append((engine, os.path.join(base, rel)))
    return out


def _win_candidates(env: Optional[Dict[str, str]] = None) -> List[Tuple[str, str]]:
    env = os.environ if env is None else env
    bases = [env.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA", "ProgramW6432")]
    bases = [b for b in bases if b]
    rels = [("chrome", r"Google\Chrome\Application\chrome.exe"),
            ("edge", r"Microsoft\Edge\Application\msedge.exe"),
            ("chromium", r"Chromium\Application\chrome.exe")]
    out = []
    for engine, rel in rels:
        for b in bases:
            out.append((engine, b.rstrip("\\/") + "\\" + rel))
    return out


def _path_candidates(platform: str) -> List[Tuple[str, str]]:
    names = {"chrome": ["google-chrome", "google-chrome-stable", "chrome"],
             "edge": ["microsoft-edge", "microsoft-edge-stable", "msedge"],
             "chromium": ["chromium", "chromium-browser"]}
    out = []
    for engine in ("chrome", "edge", "chromium"):
        for n in names[engine]:
            p = shutil.which(n)
            if p:
                out.append((engine, p))
    return out


def engine_of(path: str) -> str:
    low = os.path.basename(path).lower()
    full = path.lower()
    if "edge" in low or "msedge" in low or "microsoft edge" in full:
        return "edge"
    if "chromium" in low or "chromium" in full:
        return "chromium"
    return "chrome"


def find_browser(platform: Optional[str] = None, env: Optional[Dict[str, str]] = None,
                 exists: Callable[[str], bool] = os.path.isfile) -> Tuple[str, str]:
    """(engine, executable). Raises BrowserNotFound with install advice."""
    platform = platform or sys.platform
    env = os.environ if env is None else env
    forced = env.get(ENV_BROWSER)
    if forced:
        if exists(forced):
            return engine_of(forced), forced
        raise BrowserNotFound("%s points to %s, which does not exist" % (ENV_BROWSER, forced))
    if platform == "darwin":
        cands = _mac_candidates()
    elif platform.startswith("win"):
        cands = _win_candidates(env)
    else:
        cands = []
    for engine in ("chrome", "edge", "chromium"):
        for e, p in cands:
            if e == engine and exists(p):
                return e, p
    found = _path_candidates(platform)
    if found:
        return found[0]
    raise BrowserNotFound(install_hint(platform))


def install_hint(platform: Optional[str] = None) -> str:
    platform = platform or sys.platform
    if platform == "darwin":
        where = "Install Google Chrome (https://www.google.com/chrome/) or Microsoft Edge"
    elif platform.startswith("win"):
        where = "Microsoft Edge normally comes with Windows; reinstall it or install Google Chrome"
    else:
        where = "Install Google Chrome or Chromium"
    return ("No Chromium browser found (Chrome, Edge or Chromium renders the pages). %s, or set %s to "
            "the browser executable." % (where, ENV_BROWSER))


# ---------- WebSocket (client side) ----------

class WebSocket:
    def __init__(self, host: str, port: int, path: str, timeout: float = 10.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        req = ("GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (path, host, port, key))
        self.sock.sendall(req.encode("ascii"))
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise CDPError("browser closed the DevTools connection during the handshake")
            head += chunk
            if len(head) > 65536:
                raise CDPError("invalid DevTools handshake")
        head, self._buf = head.split(b"\r\n\r\n", 1)
        status = head.split(b"\r\n", 1)[0]
        if b" 101 " not in status + b" ":
            raise CDPError("DevTools handshake failed: %s" % status.decode("latin-1"))
        import hashlib
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        if accept not in head:
            raise CDPError("DevTools handshake: bad Sec-WebSocket-Accept")

    def _recv_exact(self, n: int, deadline: Optional[float]) -> bytes:
        while len(self._buf) < n:
            if deadline is not None:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise CDPError("timed out", timeout=True)
                self.sock.settimeout(min(left, 60))
            else:
                self.sock.settimeout(None)
            try:
                chunk = self.sock.recv(max(65536, n - len(self._buf)))
            except socket.timeout:
                continue
            except OSError as exc:
                raise CDPError("DevTools connection lost: %s" % exc)
            if not chunk:
                raise CDPError("browser closed the DevTools connection")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def send_text(self, text: str) -> None:
        self._send_frame(0x1, text.encode("utf-8"))

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        head = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += struct.pack("!H", n)
        else:
            head.append(0x80 | 127)
            head += struct.pack("!Q", n)
        mask = secrets.token_bytes(4)
        head += mask
        # XOR mask via int arithmetic (fast enough for our small requests)
        m = int.from_bytes((mask * (n // 4 + 1))[:n], "big") if n else 0
        body = (int.from_bytes(payload, "big") ^ m).to_bytes(n, "big") if n else b""
        try:
            self.sock.sendall(bytes(head) + body)
        except OSError as exc:
            raise CDPError("DevTools connection lost: %s" % exc)

    def recv_text(self, deadline: Optional[float]) -> str:
        parts: List[bytes] = []
        while True:
            b1, b2 = self._recv_exact(2, deadline)
            fin, opcode = b1 & 0x80, b1 & 0x0F
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._recv_exact(2, deadline))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._recv_exact(8, deadline))[0]
            if b2 & 0x80:  # servers do not mask; tolerate it anyway
                mask = self._recv_exact(4, deadline)
                data = bytes(c ^ mask[i % 4] for i, c in enumerate(self._recv_exact(n, deadline)))
            else:
                data = self._recv_exact(n, deadline)
            if opcode == 0x8:
                raise CDPError("browser closed the DevTools connection")
            if opcode == 0x9:
                self._send_frame(0xA, data)
                continue
            if opcode == 0xA:
                continue
            parts.append(data)
            if fin:
                return b"".join(parts).decode("utf-8", errors="replace")

    def close(self) -> None:
        try:
            self._send_frame(0x8, b"")
        except CDPError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


# ---------- CDP connection ----------

class Connection:
    """One WebSocket to the browser target; commands may carry a flattened sessionId."""

    def __init__(self, ws: WebSocket):
        self.ws = ws
        self._id = 0
        self._results: Dict[int, dict] = {}
        self._events: List[dict] = []
        self.handlers: Dict[Tuple[Optional[str], str], Callable[[dict], None]] = {}

    def _dispatch(self, msg: dict) -> None:
        if "id" in msg:
            self._results[msg["id"]] = msg
            return
        key = (msg.get("sessionId"), msg.get("method"))
        h = self.handlers.get(key)
        if h is not None:
            h(msg.get("params") or {})
        else:
            self._events.append(msg)
            if len(self._events) > 2000:
                del self._events[:1000]

    def _pump(self, deadline: Optional[float]) -> None:
        raw = self.ws.recv_text(deadline)
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        self._dispatch(msg)

    def post(self, method: str, params: Optional[dict] = None, session: Optional[str] = None) -> int:
        """Send without waiting for the answer (used inside event handlers)."""
        self._id += 1
        msg = {"id": self._id, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self.ws.send_text(json.dumps(msg))
        return self._id

    def call(self, method: str, params: Optional[dict] = None, session: Optional[str] = None,
             deadline: Optional[float] = None) -> dict:
        mid = self.post(method, params, session)
        while mid not in self._results:
            self._pump(deadline)
        msg = self._results.pop(mid)
        # answers to fire-and-forget posts are dropped as they arrive
        for k in [k for k in self._results if k < mid]:
            self._results.pop(k, None)
        if "error" in msg:
            err = msg["error"]
            raise CDPError("%s: %s" % (method, err.get("message") if isinstance(err, dict) else err))
        return msg.get("result") or {}

    def wait_event(self, method: str, session: Optional[str], deadline: Optional[float],
                   predicate: Optional[Callable[[dict], bool]] = None) -> dict:
        while True:
            for i, ev in enumerate(self._events):
                if ev.get("method") == method and ev.get("sessionId") == session:
                    p = ev.get("params") or {}
                    if predicate is None or predicate(p):
                        del self._events[i]
                        return p
            self._pump(deadline)

    def drop_events(self, session: Optional[str]) -> None:
        self._events = [e for e in self._events if e.get("sessionId") != session]


# ---------- browser process ----------

def launch_args(executable: str, profile: str) -> List[str]:
    return [executable,
            "--headless=new",
            "--remote-debugging-port=0",
            "--remote-debugging-address=127.0.0.1",
            "--user-data-dir=" + profile,
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-default-apps",
            "--disable-sync",
            "--disable-features=Translate,MediaRouter,OptimizationHints,AutofillServerCommunication",
            "--metrics-recording-only",
            "--no-pings",
            "--mute-audio",
            "--hide-scrollbars",
            "--force-color-profile=srgb",
            "--allow-file-access-from-files",
            # No network at all: every proxied request (http, https, ws, also to localhost) fails.
            # Requests are blocked and recorded before that by Fetch interception (render.py).
            "--proxy-server=http://127.0.0.1:9",
            "--proxy-bypass-list=<-loopback>",
            "--password-store=basic",
            "--use-mock-keychain",
            "about:blank"]


def kill_tree(proc: subprocess.Popen, platform: Optional[str] = None) -> None:
    """Stop the browser and every child process it started."""
    platform = platform or sys.platform
    if proc.poll() is not None:
        return
    if platform.startswith("win"):
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                       encoding="utf-8", errors="replace", timeout=30)
    else:
        import signal
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # started with start_new_session=True
        except (OSError, AttributeError):
            proc.kill()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def _rmtree_retry(path: str) -> None:
    for _ in range(20):
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            return
        time.sleep(0.1)  # Windows: files stay locked briefly after the process exits


class Browser:
    """A headless browser process with one DevTools connection."""

    def __init__(self, cache_dir: Path, executable: Optional[str] = None, engine: Optional[str] = None):
        if executable is None:
            engine, executable = find_browser()
        self.executable = executable
        self.engine = engine or engine_of(executable)
        cache_dir.mkdir(parents=True, exist_ok=True)
        self.profile = tempfile.mkdtemp(prefix="profile-", dir=str(cache_dir))
        self.proc: Optional[subprocess.Popen] = None
        self.conn: Optional[Connection] = None
        self.version = ""
        self.product = ""
        self._log = os.path.join(self.profile, "browser-stderr.log")
        try:
            self._start()
        except BaseException:
            self.close()
            raise

    def _start(self) -> None:
        kw = {}
        if sys.platform.startswith("win"):
            kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        else:
            kw["start_new_session"] = True
        err = open(self._log, "wb")
        try:
            self.proc = subprocess.Popen(launch_args(self.executable, self.profile), stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=err, **kw)
        except OSError as exc:
            err.close()
            raise CDPError("cannot start %s: %s" % (self.executable, exc))
        err.close()
        port_file = os.path.join(self.profile, "DevToolsActivePort")
        deadline = time.monotonic() + LAUNCH_TIMEOUT_S
        lines: List[str] = []
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise CDPError("the browser exited at start (code %s): %s" % (self.proc.returncode, self._stderr_tail()))
            try:
                with open(port_file, "r", encoding="utf-8") as f:
                    lines = f.read().split("\n")
                if len(lines) >= 2 and lines[0].strip().isdigit() and lines[1].strip():
                    break
            except OSError:
                pass
            time.sleep(0.05)
        else:
            raise CDPError("the browser did not open its DevTools port within %ds: %s"
                           % (LAUNCH_TIMEOUT_S, self._stderr_tail()))
        port, path = int(lines[0].strip()), lines[1].strip()
        self.conn = Connection(WebSocket("127.0.0.1", port, path))
        v = self.conn.call("Browser.getVersion", deadline=time.monotonic() + 15)
        self.product = v.get("product", "")
        self.version = self.product.split("/", 1)[-1] if "/" in self.product else self.product

    def _stderr_tail(self) -> str:
        try:
            with open(self._log, "r", encoding="utf-8", errors="replace") as f:
                return f.read()[-1200:].strip() or "(no output)"
        except OSError:
            return "(no output)"

    @property
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None and self.conn is not None

    def close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.post("Browser.close")
                if self.proc is not None:
                    self.proc.wait(timeout=5)
            except (CDPError, subprocess.TimeoutExpired, OSError):
                pass
            self.conn.ws.close()
            self.conn = None
        if self.proc is not None:
            kill_tree(self.proc)
            self.proc = None
        if self.profile:
            _rmtree_retry(self.profile)
            self.profile = ""

    # ---------- targets ----------
    def new_page(self, deadline: float) -> "Page":
        if not self.alive:
            raise CDPError("browser is not running")
        tid = self.conn.call("Target.createTarget", {"url": "about:blank"}, deadline=deadline)["targetId"]
        sid = self.conn.call("Target.attachToTarget", {"targetId": tid, "flatten": True},
                             deadline=deadline)["sessionId"]
        return Page(self, tid, sid)


class Page:
    def __init__(self, browser: Browser, target_id: str, session_id: str):
        self.browser = browser
        self.conn = browser.conn
        self.target_id = target_id
        self.session = session_id

    def call(self, method: str, params: Optional[dict] = None, deadline: Optional[float] = None) -> dict:
        return self.conn.call(method, params, self.session, deadline)

    def on(self, method: str, handler: Callable[[dict], None]) -> None:
        self.conn.handlers[(self.session, method)] = handler

    def wait_event(self, method: str, deadline: float, predicate=None) -> dict:
        return self.conn.wait_event(method, self.session, deadline, predicate)

    def evaluate(self, expression: str, deadline: float, await_promise: bool = False) -> dict:
        """Runtime.evaluate returning {"value": …} or {"exception": text}."""
        r = self.call("Runtime.evaluate", {"expression": expression, "awaitPromise": await_promise,
                                           "returnByValue": True, "userGesture": False}, deadline)
        if r.get("exceptionDetails"):
            d = r["exceptionDetails"]
            text = (d.get("exception") or {}).get("description") or d.get("text") or "error"
            return {"exception": text.splitlines()[0][:500]}
        return {"value": (r.get("result") or {}).get("value")}

    def close(self) -> None:
        for k in [k for k in self.conn.handlers if k[0] == self.session]:
            del self.conn.handlers[k]
        try:
            if self.browser.alive:
                self.conn.post("Target.closeTarget", {"targetId": self.target_id})
        except CDPError:
            pass
        self.conn.drop_events(self.session)
