"""Render pages with a headless Chromium browser over CDP (DESIGN §14.2).

One browser per command: `session()` opens it lazily on the first render and closes it at the end
(nested sessions reuse the outer one). Every render gets its own tab with:
  - all requests intercepted (Fetch): file: inside the workspace root, data:, blob: and about: pass;
    anything else fails and is recorded in `blocked` (plus WebSocket attempts, via a hook script);
  - the viewport set to the page size, fonts and images awaited, check.js run;
  - Page.printToPDF at the page size, then DOM screenshots at 1x and 2x.

PDF inspection, merging and compression live in pdf.py (bundled pypdf); inspect/merge/compress
are re-exported here so callers keep one module.
"""
from __future__ import annotations

import base64
import contextlib
import json
import os
import platform
import re
import shutil
import struct
import sys
import threading
import time
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple
from urllib.parse import unquote, urlsplit

from . import pdf as _pdf
from .cdp import Browser, BrowserNotFound, CDPError, Page, find_browser
from .util import ASSETS, DrafterError

inspect = _pdf.inspect
merge = _pdf.merge
compress = _pdf.compress

HOOK_JS = ASSETS / "render-hook.js"
SETTLE_JS = """(async function(){
  function cap(p, ms){ return Promise.race([p, new Promise(function(r){ setTimeout(r, ms); })]); }
  await cap(document.fonts ? document.fonts.ready : Promise.resolve(), 10000);
  await cap(Promise.all(Array.from(document.images).map(function(i){
    return i.decode ? i.decode().catch(function(){}) : null; })), 10000);
  await new Promise(function(r){ setTimeout(r, 50); });
  return 1;
})()"""
MAX_BLOCKED = 200


# ---------- environment ----------

def cache_root() -> Path:
    """macOS ~/Library/Caches, Windows %LOCALAPPDATA%, else $XDG_CACHE_HOME or ~/.cache (+ /pdf-drafter)."""
    env = os.environ.get("PDF_DRAFTER_CACHE")
    if env:
        return Path(env).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "pdf-drafter"
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Local") / "pdf-drafter"
    base = os.environ.get("XDG_CACHE_HOME")
    return (Path(base) if base else Path.home() / ".cache") / "pdf-drafter"


def os_label() -> str:
    if sys.platform == "darwin":
        return "macOS %s" % (platform.mac_ver()[0] or "?")
    if sys.platform.startswith("win"):
        return "Windows %s" % platform.version()
    return "%s %s" % (platform.system(), platform.release())


STALE_DAYS = 30


def prune_cache(stale_days: int = STALE_DAYS) -> List[str]:
    """Remove leftovers: old Swift helper builds (<12 hex>/, pdf-drafter < 3.0) unused for `stale_days`
    days, and temporary browser profiles (profile-*) older than a day (a killed command leaves them)."""
    removed: List[str] = []
    root = cache_root()
    if not root.is_dir():
        return removed
    now = time.time()
    for d in root.iterdir():
        if not d.is_dir():
            continue
        try:
            if re.fullmatch(r"[0-9a-f]{12}", d.name):
                b = d / "drafter-render"
                last = b.stat().st_mtime if b.exists() else d.stat().st_mtime
                if last < now - stale_days * 86400:
                    shutil.rmtree(str(d), ignore_errors=True)
                    removed.append(d.name)
            elif d.name.startswith("profile-") and d.stat().st_mtime < now - 86400:
                shutil.rmtree(str(d), ignore_errors=True)
                removed.append(d.name)
        except OSError:
            continue
    return removed


# ---------- session (one browser per command) ----------

_local = threading.local()


class Session:
    def __init__(self) -> None:
        self.browser: Optional[Browser] = None

    def _browser(self) -> Browser:
        if self.browser is not None and not self.browser.alive:
            self.browser.close()
            self.browser = None
        if self.browser is None:
            try:
                engine, exe = find_browser()
            except BrowserNotFound as exc:
                raise DrafterError(str(exc), 2)
            try:
                self.browser = Browser(cache_root(), exe, engine)
            except CDPError as exc:
                raise DrafterError("cannot start the browser %s: %s" % (exe, exc.message), 2)
            prune_cache()
        return self.browser

    def engine(self) -> dict:
        b = self._browser()
        return {"engine": b.engine, "engine_version": b.version, "os": os_label()}

    def close(self) -> None:
        if self.browser is not None:
            self.browser.close()
            self.browser = None

    @contextlib.contextmanager
    def tab(self, deadline: float, root: Optional[Path] = None, blocked: Optional[List[str]] = None,
            width: int = 800, height: int = 600, scale: float = 1) -> Iterator[Page]:
        b = self._browser()
        try:
            page = b.new_page(deadline)
        except CDPError:
            # the browser may have died between commands: one fresh start
            self.close()
            page = self._browser().new_page(deadline)
        try:
            _setup_tab(page, deadline, root, blocked if blocked is not None else [], width, height, scale)
            yield page
        finally:
            page.close()


@contextlib.contextmanager
def session() -> Iterator[Session]:
    """Reuse the browser of an enclosing session, or open one for the duration of the block."""
    cur = getattr(_local, "session", None)
    if cur is not None:
        yield cur
        return
    s = Session()
    _local.session = s
    try:
        yield s
    finally:
        _local.session = None
        s.close()


def _within(path: Path, root: Path) -> bool:
    try:
        a, b = os.path.normcase(str(path.resolve())), os.path.normcase(str(root.resolve()))
    except OSError:
        return False
    return a == b or a.startswith(b.rstrip("\\/") + os.sep)


def file_url_path(url: str) -> Path:
    from urllib.request import url2pathname
    parts = urlsplit(url)
    p = unquote(parts.path)
    if sys.platform.startswith("win"):
        return Path(url2pathname(parts.path))
    return Path(p)


def _setup_tab(page: Page, deadline: float, root: Optional[Path], blocked: List[str], width: int, height: int,
               scale: float) -> None:
    def paused(ev: dict) -> None:
        url = (ev.get("request") or {}).get("url", "")
        rid = ev.get("requestId")
        scheme = url.split(":", 1)[0].lower()
        ok = scheme in ("data", "blob", "about")
        reason = ""
        if scheme == "file":
            ok = root is None or _within(file_url_path(url), root)
            reason = "outside-workspace"
        else:
            reason = (ev.get("resourceType") or "request").lower()
        if ok:
            page.conn.post("Fetch.continueRequest", {"requestId": rid}, page.session)
            return
        if len(blocked) < MAX_BLOCKED:
            blocked.append("%s %s" % (reason, url))
        page.conn.post("Fetch.failRequest", {"requestId": rid, "errorReason": "BlockedByClient"}, page.session)

    page.on("Fetch.requestPaused", paused)
    page.call("Page.enable", deadline=deadline)
    page.call("Fetch.enable", {"patterns": [{"urlPattern": "*"}]}, deadline=deadline)
    page.call("Emulation.setDeviceMetricsOverride", {"width": int(width), "height": int(height),
                                                     "deviceScaleFactor": scale, "mobile": False}, deadline)
    page.call("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 255, "g": 255, "b": 255, "a": 1}},
              deadline)
    page.call("Page.addScriptToEvaluateOnNewDocument", {"source": HOOK_JS.read_text(encoding="utf-8")}, deadline)


def _load(page: Page, url: str, deadline: float) -> Optional[str]:
    """Navigate and wait for load, fonts and images. Returns an error text or None."""
    r = page.call("Page.navigate", {"url": url}, deadline)
    if r.get("errorText"):
        return "load failed: %s" % r["errorText"]
    page.wait_event("Page.loadEventFired", deadline)
    page.evaluate(SETTLE_JS, deadline, await_promise=True)
    return None


def _png_size(data: bytes) -> Tuple[int, int]:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    return 0, 0


def _screenshot(page: Page, path: Path, deadline: float, clip: dict, beyond: bool = False) -> dict:
    r = page.call("Page.captureScreenshot", {"format": "png", "clip": clip, "fromSurface": True,
                                             "captureBeyondViewport": beyond}, deadline)
    data = base64.b64decode(r["data"])
    with open(str(path), "wb") as f:
        f.write(data)
    w, h = _png_size(data)
    return {"png": str(path), "width": w, "height": h, "bytes": len(data)}


def _hook_blocked(page: Page, deadline: float) -> List[str]:
    v = page.evaluate("JSON.stringify(window.__drafterBlocked || [])", deadline).get("value")
    try:
        return [str(x) for x in json.loads(v or "[]")]
    except ValueError:
        return []


def _timeout_result(timeout: float, extra: Optional[dict] = None) -> dict:
    out = dict(extra or {})
    out.update(ok=False, error="render timed out after %ds" % timeout)
    return out


# ---------- page render ----------

def render(html: Path, out_pdf: Path, out_png: Optional[Path], width: int, height: int, root: Path,
           check_js: Optional[Path], opts: dict, timeout: int = 30, out_png2x: Optional[Path] = None) -> dict:
    """Same inputs and result shape as the old helper's `render`, plus engine fields."""
    if width <= 0 or height <= 0:
        raise DrafterError("width and height must be positive", 2)
    env_timeout = os.environ.get("PDF_DRAFTER_RENDER_TIMEOUT", "")
    if env_timeout.isdigit() and int(env_timeout) > 0:
        timeout = int(env_timeout)  # per-page limit (default 30 s); tests and very heavy pages
    html = Path(html).resolve()
    if not html.is_file():
        raise DrafterError("HTML not found: %s" % html, 2)
    check_src = None
    if check_js is not None:
        try:
            check_src = Path(check_js).read_text(encoding="utf-8")
        except OSError:
            raise DrafterError("cannot read check script: %s" % check_js, 2)
    with session() as s:
        info = s.engine()
        started = time.monotonic()
        try:
            out = _render(s, html, Path(out_pdf), out_png and Path(out_png), out_png2x and Path(out_png2x),
                          width, height, Path(root), check_src, opts, timeout)
        except CDPError as exc:
            if exc.timeout:
                out = _timeout_result(timeout)
            else:
                s.close()  # the connection is unusable; the next render starts a new browser
                out = {"ok": False, "error": "browser error: %s" % exc.message}
        out.update(info)
        out["elapsed_s"] = round(time.monotonic() - started, 3)
        return out


def _measure_contrast(page: Page, clip: dict, exceptions: list, deadline: float, base_sheet: bool) -> dict:
    """Capture a background-only screenshot after all output files have been saved."""
    page.call("Emulation.setDeviceMetricsOverride", {"width": clip["width"], "height": clip["height"],
                                                     "deviceScaleFactor": 1, "mobile": False}, deadline)
    result = page.evaluate("window.__drafterHideText(%s, %s)" % (json.dumps(exceptions), json.dumps(base_sheet)),
                           deadline)
    if "exception" in result:
        raise ValueError(result["exception"])
    shot = page.call("Page.captureScreenshot", {"format": "png", "clip": clip, "fromSurface": True,
                                                "optimizeForSpeed": True}, deadline)
    result = page.evaluate("(async()=>JSON.stringify(await window.__drafterContrast(%s)))()" % json.dumps(shot["data"]),
                           deadline, await_promise=True)
    if "exception" in result:
        raise ValueError(result["exception"])
    return json.loads(result["value"])


def _render(s: Session, html: Path, out_pdf: Path, out_png: Optional[Path], out_png2x: Optional[Path],
            width: int, height: int, root: Path, check_src: Optional[str], opts: dict, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    blocked: List[str] = []
    out: dict = {}
    with s.tab(deadline, root, blocked, width, height) as page:
        err = _load(page, html.as_uri(), deadline)
        if err:
            return {"ok": False, "error": err, "blocked": blocked}
        if check_src is not None:
            r = page.evaluate(check_src, deadline)
            if "exception" in r:
                out["check_error"] = "check.js failed to load: %s" % r["exception"]
            else:
                call = "(async function(){ return JSON.stringify(await window.__drafterCheck(%s)); })()" % json.dumps(opts)
                r = page.evaluate(call, deadline, await_promise=True)
                if "exception" in r:
                    out["check_error"] = "check.js error: %s" % r["exception"]
                else:
                    try:
                        out["check"] = json.loads(r.get("value") or "")
                    except ValueError:
                        out["check_error"] = "check.js returned no result"
        for item in _hook_blocked(page, deadline):
            if item not in blocked and len(blocked) < MAX_BLOCKED:
                blocked.append(item)
        out["blocked"] = blocked
        # The build owns the page size: a last @page rule (no margins) at the CSS size.
        page.evaluate("(function(){var s=document.createElement('style');s.id='__drafter_page';"
                      "s.textContent='@page{size:%dpx %dpx;margin:0}';"
                      "(document.head||document.documentElement).appendChild(s);})()" % (width, height), deadline)
        r = page.call("Page.printToPDF", {"paperWidth": width / 96.0, "paperHeight": height / 96.0,
                                          "marginTop": 0, "marginBottom": 0, "marginLeft": 0, "marginRight": 0,
                                          "printBackground": True, "preferCSSPageSize": True, "scale": 1,
                                          "displayHeaderFooter": False, "generateTaggedPDF": False}, deadline)
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        with open(str(out_pdf), "wb") as f:
            f.write(base64.b64decode(r["data"]))
        out["pdf"] = str(out_pdf)
        clip = {"x": 0, "y": 0, "width": width, "height": height, "scale": 1}
        if out_png is not None:
            out["png"] = _screenshot(page, out_png, deadline, clip)
        if out_png2x is not None:
            page.call("Emulation.setDeviceMetricsOverride", {"width": int(width), "height": int(height),
                                                             "deviceScaleFactor": 2, "mobile": False}, deadline)
            out["png2x"] = _screenshot(page, out_png2x, deadline, clip)
        if check_src is not None and opts.get("contrast"):
            try:
                out["contrast"] = _measure_contrast(page, clip, opts.get("contrast_exceptions", []), deadline,
                                                    opts.get("base_sheet", False))
            except Exception as exc:
                if isinstance(exc, CDPError) and not exc.timeout:
                    s.close()
                out["contrast_error"] = str(exc) or type(exc).__name__
    out["source_pdf_pages"] = (_pdf.inspect(out_pdf, text=False) or {}).get("pages")
    out["ok"] = True
    return out


def screenshot(html: Path, out_png: Path, width: int, height: int, root: Path, scale: int = 2,
               timeout: int = 30) -> dict:
    """A DOM screenshot of a page at `scale` (used when an older build lacks page@2x.png)."""
    with session() as s:
        deadline = time.monotonic() + timeout
        try:
            with s.tab(deadline, Path(root), [], width, height, scale) as page:
                err = _load(page, Path(html).resolve().as_uri(), deadline)
                if err:
                    return {"ok": False, "error": err}
                out = _screenshot(page, Path(out_png), deadline, {"x": 0, "y": 0, "width": width,
                                                                   "height": height, "scale": 1})
        except CDPError as exc:
            return _timeout_result(timeout) if exc.timeout else {"ok": False, "error": exc.message}
        out["ok"] = True
        return out


# ---------- HTML reference ----------

def reference_html(html: Path, out_dir: Path, width: int, height: int, root: Path, timeout: int = 90) -> dict:
    """Facts from assets/reference.js and one PNG per .page/section (or the page-size viewport)."""
    script = (ASSETS / "reference.js").read_text(encoding="utf-8")
    with session() as s:
        deadline = time.monotonic() + timeout
        try:
            with s.tab(deadline, Path(root), [], width, height) as page:
                err = _load(page, Path(html).resolve().as_uri(), deadline)
                if err:
                    raise DrafterError("cannot render HTML reference: %s" % err, 1)
                r = page.evaluate(script + "\nJSON.stringify(window.__drafterReference());", deadline)
                try:
                    facts = json.loads(r.get("value") or "")
                    boxes = facts.pop("boxes")
                except (ValueError, KeyError, TypeError):
                    raise DrafterError("cannot inspect reference HTML: %s" % r.get("exception", "invalid style data"), 1)
                rects = [[float(b[0]), float(b[1]), float(b[2]), float(b[3])] for b in boxes] or \
                        [[0.0, 0.0, float(width), float(height)]]
                pages = []
                for i, (x, y, w, h) in enumerate(rects, start=1):
                    x, y = int(x), int(y)
                    w, h = max(1, round(w)), max(1, round(h))
                    path = Path(out_dir) / ("p%02d.png" % i)
                    shot = _screenshot(page, path, deadline, {"x": x, "y": y, "width": w, "height": h,
                                                              "scale": width / float(w)}, beyond=True)
                    pages.append({"file": path.name, "width": shot["width"], "height": shot["height"],
                                  "source_width": w, "source_height": h})
        except CDPError as exc:
            raise DrafterError("cannot render HTML reference: %s" % (
                "timed out after %ds" % timeout if exc.timeout else exc.message), 1)
        facts["page_sizes_px"] = pages
        return facts


# ---------- images (image fit / image crop) ----------

IMAGE_JS = """(async function(op){
  var img = document.images[0];
  if (!img) throw new Error('not an image');
  if (img.decode) { try { await img.decode(); } catch (e) {} }
  var W = img.naturalWidth, H = img.naturalHeight;
  if (!W || !H) throw new Error('the browser cannot decode this image');
  if (op.size_only) return JSON.stringify({width: W, height: H});
  var out = [];
  function canvas(w, h){ var c = document.createElement('canvas'); c.width = w; c.height = h; return c; }
  function draw(src, sx, sy, sw, sh, dw, dh) {
    // halve in steps for large reductions: one high-quality pass blurs or aliases fine detail
    var cur = src, cx = sx, cy = sy, cw = sw, ch = sh;
    while (cw / 2 >= dw && ch / 2 >= dh) {
      var t = canvas(Math.round(cw / 2), Math.round(ch / 2)), g = t.getContext('2d');
      g.imageSmoothingEnabled = true; g.imageSmoothingQuality = 'high';
      g.drawImage(cur, cx, cy, cw, ch, 0, 0, t.width, t.height);
      cur = t; cx = 0; cy = 0; cw = t.width; ch = t.height;
    }
    var c = canvas(dw, dh), x = c.getContext('2d');
    x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'high';
    x.drawImage(cur, cx, cy, cw, ch, 0, 0, dw, dh);
    return c;
  }
  op.items.forEach(function(it){
    var r = it.rect || [0, 0, W, H];
    if (r[0] < 0 || r[1] < 0 || r[2] <= 0 || r[3] <= 0 || r[0] + r[2] > W || r[1] + r[3] > H)
      throw new Error('crop ' + r.join(',') + ' is outside the ' + W + 'x' + H + ' image');
    var dw = it.width ? it.width : r[2];
    var dh = Math.max(1, Math.round(r[3] * dw / r[2]));
    var c = draw(img, r[0], r[1], r[2], r[3], dw, dh);
    out.push({data: c.toDataURL(it.mime || 'image/png', 0.92), width: dw, height: dh});
  });
  return JSON.stringify({width: W, height: H, items: out});
})"""

MIME_BY_SUFFIX = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
BROWSER_IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp", ".svg", ".ico"}
HEIC = {".heic", ".heif", ".tif", ".tiff"}


@contextlib.contextmanager
def _decodable(src: Path) -> Iterator[Path]:
    """The image itself, or (HEIC/TIFF on macOS) a PNG converted with sips in a temp folder."""
    import subprocess
    import tempfile
    suffix = src.suffix.lower()
    if suffix not in HEIC:
        yield src
        return
    if sys.platform != "darwin" or not os.path.isfile("/usr/bin/sips"):
        raise DrafterError("%s images cannot be read on this system. Convert %s to PNG or JPEG and add that "
                           "file instead." % (suffix.lstrip(".").upper(), src.name), 2)
    with tempfile.TemporaryDirectory(prefix="pdf-drafter-img-") as tmp:
        out = Path(tmp) / (src.stem + ".png")
        proc = subprocess.run(["/usr/bin/sips", "-s", "format", "png", str(src), "--out", str(out)],
                              capture_output=True, encoding="utf-8", errors="replace", timeout=120)
        if proc.returncode or not out.is_file():
            raise DrafterError("cannot convert %s: %s" % (src.name, (proc.stderr or proc.stdout).strip()[-400:]), 1)
        yield out


def image_ops(src: Path, items: List[dict], timeout: int = 60) -> dict:
    """Decode `src` in the browser and write each item {out, rect?, width?}. Returns sizes."""
    src = Path(src).resolve()
    if not src.is_file():
        raise DrafterError("image not found: %s" % src, 2)
    with _decodable(src) as real, session() as s:
        deadline = time.monotonic() + timeout
        op = {"items": [{"rect": it.get("rect"), "width": it.get("width"),
                         "mime": MIME_BY_SUFFIX.get(Path(it["out"]).suffix.lower(), "image/png")} for it in items],
              "size_only": not items}
        try:
            with s.tab(deadline, real.parent, []) as page:
                err = _load(page, real.as_uri(), deadline)
                if err:
                    raise DrafterError("cannot open image %s: %s" % (src.name, err), 1)
                r = page.evaluate("%s(%s)" % (IMAGE_JS, json.dumps(op)), deadline, await_promise=True)
        except CDPError as exc:
            raise DrafterError("image processing failed: %s" % ("timed out" if exc.timeout else exc.message), 1)
        if "exception" in r:
            msg = r["exception"].replace("Error: ", "")
            raise DrafterError("%s: %s" % (src.name, msg), 2 if "outside" in msg else 1)
        data = json.loads(r["value"])
    results = []
    for it, got in zip(items, data.get("items", [])):
        raw = base64.b64decode(got["data"].split(",", 1)[1])
        out = Path(it["out"])
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(str(out), "wb") as f:
            f.write(raw)
        results.append({"out": str(out), "width": got["width"], "height": got["height"], "bytes": len(raw)})
    return {"width": data["width"], "height": data["height"], "items": results}


def image_size(src: Path) -> Tuple[int, int]:
    from .imageinfo import read_size
    size = read_size(Path(src))
    if size:
        return size
    r = image_ops(Path(src), [])
    return int(r["width"]), int(r["height"])


def image_fit(src: Path, out: Path, width: int, enlarge: bool = False) -> dict:
    """Scale to `width` px wide (never wider than the original unless `enlarge`)."""
    if width <= 0:
        raise DrafterError("--width must be positive", 2)
    w, _ = image_size(src)
    target = width if (enlarge or width < w) else w
    r = image_ops(src, [{"out": out, "width": target}])
    item = r["items"][0]
    item.update(source_width=r["width"], source_height=r["height"], enlarged=target > r["width"],
                kept_size=target == r["width"])
    return item


SHEET_JS = """async ({items, columns, width, mime}) => {
  const cell = width / columns;
  const height = Math.round(cell * 0.75);
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = Math.ceil(items.length / columns) * (height + 32);
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "white";
  ctx.fillRect(0, 0, width, canvas.height);
  ctx.fillStyle = "black";
  ctx.font = "18px sans-serif";
  ctx.textAlign = "center";
  ctx.imageSmoothingQuality = "high";
  for (const [i, item] of items.entries()) {
    const img = new Image();
    img.src = item.src;
    await img.decode();
    const scale = Math.min(1, (cell - 8) / img.naturalWidth, (height - 8) / img.naturalHeight);
    const w = img.naturalWidth * scale, h = img.naturalHeight * scale;
    const x = (i % columns + 0.5) * cell, y = Math.floor(i / columns) * (height + 32);
    ctx.drawImage(img, x - w / 2, y + (height - h) / 2, w, h);
    ctx.fillText(item.label, x, y + height + 21, cell - 8);
  }
  return JSON.stringify({width, height: canvas.height, data: canvas.toDataURL(mime, 0.92)});
}"""


def image_sheet(inputs, out, columns=4, width=1920, overview=False):
    """Keep the browser inside a temporary folder, even for unrelated input paths."""
    import shutil
    import tempfile
    if overview:
        columns = max(columns, int(len(inputs) ** 0.5 + 0.99))
    if not inputs or (len(inputs) > 40 and not overview):
        raise DrafterError("image sheet requires 1 to 40 images")
    if columns < 1 or width < 16 * columns:
        raise DrafterError("use positive columns and at least 16 pixels per column")
    with tempfile.TemporaryDirectory(prefix="drafter-sheet-") as tmp, session() as s:
        root = Path(tmp).resolve()
        html = root / "sheet.html"
        html.write_text("<!doctype html><meta charset=utf-8>", encoding="utf-8")
        items = []
        for index, src in enumerate(inputs):
            if not src.is_file() or src.suffix.lower() not in BROWSER_IMAGES | HEIC:
                raise DrafterError("expected an image: %s" % src)
            with _decodable(src) as real:
                name = str(index) + real.suffix
                shutil.copyfile(real, root / name)
            items.append({"src": name, "label": src.stem})
        op = {"items": items, "columns": columns, "width": width,
              "mime": MIME_BY_SUFFIX.get(out.suffix.lower(), "image/png")}
        deadline = time.monotonic() + 90
        try:
            with s.tab(deadline, root) as page:
                error = _load(page, html.as_uri(), deadline)
                if error:
                    raise DrafterError("cannot load sheet: " + error, 1)
                result = page.evaluate("(%s)(%s)" % (SHEET_JS, json.dumps(op)), deadline, await_promise=True)
        except CDPError as exc:
            raise DrafterError("image sheet failed: " + exc.message, 1)
        if "exception" in result:
            raise DrafterError("image sheet failed: " + result["exception"], 1)
        data = json.loads(result["value"])
        encoded = data.pop("data")
        if not encoded.startswith("data:image/"):
            raise DrafterError("image sheet exceeds browser canvas limits", 1)
        out.parent.mkdir(parents=True, exist_ok=True)
        data["bytes"] = out.write_bytes(base64.b64decode(encoded.split(",", 1)[1]))
        data["out"] = str(out)
        return data


def image_crop(src: Path, rects: List[Tuple[int, int, int, int]], outs: List[Path],
               width: Optional[int] = None) -> List[dict]:
    r = image_ops(src, [{"out": o, "rect": list(rc), "width": width} for rc, o in zip(rects, outs)])
    return r["items"]


# ---------- installed fonts (lib check) ----------

PROBE_FALLBACK = "pdf-drafter-no-such-font"


def _font_match(name: str, used: List[dict]) -> bool:
    n = name.strip().strip("'\"").lower()
    for f in used:
        if n in (str(f.get("familyName", "")).lower(), str(f.get("postScriptName", "")).lower()):
            return True
    return False


def installed_fonts(names: List[str], timeout: int = 60) -> List[str]:
    """Names among `names` that the browser actually uses on this system (CSS.getPlatformFontsForNode).

    A font counts when the platform font used for a probe paragraph has that family or PostScript name,
    or differs from the fallback font (a localized family name resolving to an installed font).
    """
    import html as html_mod
    import tempfile
    names = [n for n in names if n]
    if not names:
        return []
    paras = ['<p id="f%d" style="font-family:\'%s\',%s">AaBbCc 0123</p>' % (
        i, html_mod.escape(n.replace("'", "")), PROBE_FALLBACK) for i, n in enumerate(names)]
    paras.append('<p id="fb" style="font-family:%s">AaBbCc 0123</p>' % PROBE_FALLBACK)
    doc = "<!doctype html><meta charset=utf-8><body>%s</body>" % "".join(paras)
    found: List[str] = []
    with tempfile.TemporaryDirectory(prefix="pdf-drafter-fonts-") as tmp, session() as s:
        path = Path(tmp) / "probe.html"
        with open(str(path), "w", encoding="utf-8", newline="\n") as f:
            f.write(doc)
        deadline = time.monotonic() + timeout
        try:
            with s.tab(deadline, Path(tmp), []) as page:
                err = _load(page, path.as_uri(), deadline)
                if err:
                    raise DrafterError("font check failed: %s" % err, 1)
                page.call("DOM.enable", deadline=deadline)
                page.call("CSS.enable", deadline=deadline)
                root = page.call("DOM.getDocument", {"depth": 0}, deadline)["root"]["nodeId"]

                def used(sel: str) -> List[dict]:
                    nid = page.call("DOM.querySelector", {"nodeId": root, "selector": sel}, deadline)["nodeId"]
                    return page.call("CSS.getPlatformFontsForNode", {"nodeId": nid}, deadline).get("fonts", [])

                fallback = sorted(f.get("familyName", "") for f in used("#fb"))
                for i, n in enumerate(names):
                    u = used("#f%d" % i)
                    if _font_match(n, u) or sorted(f.get("familyName", "") for f in u) != fallback:
                        found.append(n)
        except CDPError as exc:
            raise DrafterError("font check failed: %s" % ("timed out" if exc.timeout else exc.message), 1)
    return found


def browser_info() -> dict:
    """For doctor: find, start and stop the browser once."""
    engine, exe = find_browser()
    with session() as s:
        info = s.engine()
    info["path"] = exe
    return info
