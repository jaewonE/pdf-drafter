"""Static URL scan (always) and Chrome builds, deck, export (needs a Chromium browser)."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import GOOD_HTML, WorkspaceCase, can_render

from drafter.build import static_scan


class StaticScanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="drafter-scan-")).resolve()

    def tearDown(self) -> None:
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def scan(self, html: str, css: str = "", shared: str = "") -> list:
        a = self.tmp / "att"
        a.mkdir(exist_ok=True)
        (a / "index.html").write_text(html)
        (a / "page.css").write_text(css)
        if shared:
            (self.tmp / "shared.css").write_text(shared)
        return [f["url"] for f in static_scan(a, self.tmp)]

    def test_clean_page_with_svg_namespace(self) -> None:
        self.assertEqual(self.scan(GOOD_HTML), [])
        self.assertEqual(self.scan('<a href="https://example.com">link</a>'), [])
        self.assertEqual(self.scan("", "a{background:url(\"data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg'/>\")}"), [])

    def test_detects(self) -> None:
        urls = self.scan('<link rel="stylesheet" href="../shared.css"><img src="https://x.test/a.png">'
                         '<img srcset="a.png 1x, //cdn.test/b.png 2x"><div style="background:url(http://x.test/bg.jpg)"></div>'
                         '<style>@import url("https://fonts.test/css");</style>',
                         "@font-face{src:url(https://fonts.test/f.woff2)}",
                         "@import 'https://x.test/i.css'; body{}")
        for u in ("https://x.test/a.png", "//cdn.test/b.png", "http://x.test/bg.jpg", "https://fonts.test/css",
                  "https://fonts.test/f.woff2", "https://x.test/i.css"):
            self.assertIn(u, urls)


@unittest.skipUnless(can_render(), "needs Chrome, Edge or Chromium (set PDF_DRAFTER_SKIP_RENDER to skip)")
class BuildTest(WorkspaceCase):
    use_library = False  # The existing HTML fixtures use the d1 shared styles.
    def setUp(self) -> None:
        super().setUp()
        self.cli("round", "new", "s01", "--slots", "3")

    def build(self, aid: str, expect: int) -> dict:
        return self.cli("build", "s01/%s" % aid, expect=expect)

    def test_good_page(self) -> None:
        self.write_attempt("s01", "r01-a", GOOD_HTML, ".page{padding:40px}")
        r = self.build("r01-a", 0)
        self.assertEqual(r["checks"]["single_page"]["status"], "pass")
        self.assertEqual(r["pdf"]["pages"], 1)
        self.assertEqual(r["pdf"]["size_pt"], [1440, 810])
        self.assertGreater(r["pdf"]["text_chars"], 10)
        self.assertFalse([f for f in r["pdf"]["fonts"] if f["subtype"] == "Type3" or not f["embedded"]])
        out = self.attempt("s01", "r01-a") / "out"
        for f in ("page.pdf", "page.png", "build.json"):
            self.assertTrue((out / f).is_file(), f)
        self.assertEqual(self.meta("s01", "r01-a")["status"], "done")
        # build by folder path, from outside the workspace
        code_data = self.cli("build", str(self.attempt("s01", "r01-a")))
        self.assertTrue(code_data["ok"])

    def test_page_box(self) -> None:
        for css, status in ((".page{width:1919px;height:1079px}", "pass"),
                            (".page{width:1918.99px}", "warn"),
                            (".page{height:auto}", "warn"),
                            ("body{margin:8px;width:auto;height:auto}.page{width:auto;height:auto}", "warn")):
            with self.subTest(css=css):
                self.write_attempt("s01", "r01-a", GOOD_HTML, css)
                result = self.build("r01-a", 0)
                check = result["checks"]["single_page"]
                self.assertEqual(check["status"], status)
                if status == "warn":
                    self.assertIn("single_page", result["warnings"])
                    detail = check["items"][0]["detail"]
                    self.assertIn("expected (0, 0, 1920, 1080)", detail)
                    self.assertIn("layouts.css", detail)
                    if "margin" in css:
                        self.assertIn("(8, 8, 1904,", detail)
        cfg = json.loads(self.read("drafter.json"))
        cfg["checks"]["single_page"] = False
        (self.ws / "drafter.json").write_text(json.dumps(cfg))
        self.assertEqual(self.build("r01-a", 0)["checks"]["single_page"], {"status": "off", "items": []})

    def test_page_box_preserves_failure(self) -> None:
        self.write_attempt("s01", "r01-a", GOOD_HTML, ".page{height:auto} body{min-height:2000px}")
        result = self.build("r01-a", 1)
        self.assertIn("single_page", result["errors"])
        self.assertIn("page_box", [i.get("kind") for i in result["checks"]["single_page"]["items"]])

    def test_failures_and_warnings(self) -> None:
        html = GOOD_HTML.replace("<h1>", '<h1 style="box-shadow:0 4px 12px rgba(0,0,0,.3)">').replace(
            "</section>", '<p class="tiny">tiny</p><div class="wide">wide</div></section>')
        self.write_attempt("s01", "r01-a", html, ".tiny{font-size:12px}.wide{position:absolute;left:1800px;width:400px}")
        r = self.build("r01-a", 1)
        self.assertEqual(set(r["errors"]), {"overflow", "min_font_px"})
        self.assertEqual(r["warnings"], ["blur_effects"])
        self.assertEqual(self.meta("s01", "r01-a")["status"], "failed")
        # an approved exception downgrades min_font_px to a warning
        self.fill_meta("s01", "r01-a", exceptions=[{"check": "min_font_px", "value": 12, "selector": ".tiny",
                                                     "reason": "user approved"}])
        r = self.build("r01-a", 1)
        self.assertEqual(r["errors"], ["overflow"])
        self.assertIn("min_font_px", r["warnings"])

    def test_external_requests(self) -> None:
        html = GOOD_HTML.replace("</section>", '<img src="https://example.com/x.png">'
                                 '<script>fetch("https://example.com/api").catch(function(){})</script></section>')
        self.write_attempt("s01", "r01-b", html)
        r = self.build("r01-b", 1)
        self.assertIn("external_requests", r["errors"])
        details = " ".join(i["detail"] for i in r["checks"]["external_requests"]["items"])
        self.assertIn("https://example.com/x.png", details)
        self.assertIn("https://example.com/api", details)
        self.assertIn("runtime request:", details)

    def test_blur_as_error_and_check_off(self) -> None:
        cfg = json.loads(self.read("drafter.json"))
        cfg["checks"]["blur_effects"] = "error"
        cfg["checks"]["min_font_px"] = False
        (self.ws / "drafter.json").write_text(json.dumps(cfg))
        html = GOOD_HTML.replace("<h1>", '<h1 style="filter: blur(2px); font-size: 10px">')
        self.write_attempt("s01", "r01-c", html)
        r = self.build("r01-c", 1)
        self.assertEqual(r["errors"], ["blur_effects"])
        self.assertEqual(r["checks"]["min_font_px"]["status"], "off")

    def test_gradient_alpha_retired(self) -> None:
        """3.0 renders with Chrome, which keeps gradient alpha: the WebKit-only check is gone and an old
        checks.gradient_alpha setting (even an invalid one) is ignored."""
        html = GOOD_HTML.replace("</section>", '<p class="a">a</p><svg width="10" height="10"><defs>'
                                 '<linearGradient id="g1"><stop offset="0" stop-color="#00f" stop-opacity=".2"/>'
                                 '<stop offset="1" stop-color="#f00"/></linearGradient></defs>'
                                 '<rect width="10" height="10" fill="url(#g1)"/></svg></section>')
        self.write_attempt("s01", "r01-a", html, ".a{background:linear-gradient(transparent 62%, rgba(123,92,184,.16) 62%)}")
        cfg = json.loads(self.read("drafter.json"))
        self.assertNotIn("gradient_alpha", cfg["checks"])
        cfg["checks"]["gradient_alpha"] = "maybe"
        (self.ws / "drafter.json").write_text(json.dumps(cfg))
        r = self.build("r01-a", 0)
        self.assertNotIn("gradient_alpha", r["checks"])
        self.assertEqual(r["errors"], [])

    def test_type3_bitmap_fails_vector_warns(self) -> None:
        """Decision A (2026-12-09): Type 3 with bitmap glyphs (color emoji) or without ToUnicode fails;
        Type 3 vector outlines with ToUnicode (Chrome on macOS writes Apple SD Gothic Neo so) only warn."""
        self.write_attempt("s01", "r01-a", GOOD_HTML.replace("</section>", "<p>emoji \U0001F600</p></section>"))
        r = self.build("r01-a", 1)
        self.assertIn("type3_fonts", r["errors"])
        self.assertIn("bitmap glyphs", r["checks"]["type3_fonts"]["items"][0]["detail"])
        self.fill_meta("s01", "r01-a", exceptions=[{"check": "type3_fonts", "reason": "approved"}])
        r = self.build("r01-a", 0)  # meta.exceptions still turns it into a warning
        self.assertIn("type3_fonts", r["warnings"])
        if sys.platform == "darwin":
            self.write_attempt("s01", "r01-b", GOOD_HTML.replace(
                "</section>", "<p style=\"font-family:'Apple SD Gothic Neo'\">한글 문단</p></section>"))
            r = self.build("r01-b", 0)
            self.assertEqual(r["warnings"], ["type3_fonts"])
            self.assertIn("local font file", r["checks"]["type3_fonts"]["message"])

    def test_engine_fields_sizes_and_png(self) -> None:
        import struct
        self.write_attempt("s01", "r01-a", GOOD_HTML)
        r = self.build("r01-a", 0)
        self.assertIn(r["engine"], ("chrome", "edge", "chromium"))
        self.assertTrue(r["engine_version"])
        self.assertTrue(r["os"])
        self.assertEqual(r["pdf"]["size_pt"], [1440, 810])
        out = self.attempt("s01", "r01-a") / "out"
        self.assertEqual(struct.unpack(">II", (out / "page.png").read_bytes()[16:24]), (1920, 1080))
        self.assertEqual(struct.unpack(">II", (out / "page@2x.png").read_bytes()[16:24]), (3840, 2160))
        self.assertGreater(r["pdf"]["text_chars"], 0)
        self.assertTrue(all(f["embedded"] and f["subtype"] != "Type3" for f in r["pdf"]["fonts"]))

    def test_outside_root_blocked_and_websocket(self) -> None:
        outside = self.tmp / "outside.css"
        outside.write_text("h1{color:red}")
        rel = "../" * 5 + "outside.css"
        html = GOOD_HTML.replace("</head>", '<link rel="stylesheet" href="%s"></head>' % rel).replace(
            "</section>", '<script>try{new WebSocket("wss://example.com/s")}catch(e){}</script></section>')
        self.write_attempt("s01", "r01-a", html)
        r = self.build("r01-a", 1)
        details = " ".join(i["detail"] for i in r["checks"]["external_requests"]["items"])
        self.assertIn("outside-workspace file://", details)
        self.assertIn("websocket wss://example.com/s", details)

    def test_timeout_and_no_leftover_browser(self) -> None:
        import subprocess
        html = GOOD_HTML.replace("</section>", "<script>window.onload=function(){while(true){}}</script></section>")
        self.write_attempt("s01", "r01-a", html)
        cfg_env = dict(__import__("os").environ, PDF_DRAFTER_RENDER_TIMEOUT="5")
        from helpers import DRAFTER_PY
        import sys
        p = subprocess.run([sys.executable, str(DRAFTER_PY), "build", "s01/r01-a", "--json"], cwd=str(self.ws),
                           capture_output=True, encoding="utf-8", env=cfg_env, timeout=120)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        r = json.loads(p.stdout)
        self.assertIn("timed out", r["checks"]["render"]["items"][0]["detail"])
        # the headless browser and its profile are gone
        cache = Path(cfg_env.get("PDF_DRAFTER_CACHE") or __import__("drafter.render", fromlist=["x"]).cache_root())
        left = subprocess.run(["ps", "-ax", "-o", "command"], capture_output=True, encoding="utf-8").stdout
        self.assertNotIn(str(cache / "profile-"), left)

    def test_deck_keeps_other_engine_pdf(self) -> None:
        self.write_attempt("s01", "r01-a", GOOD_HTML)
        self.build("r01-a", 0)
        self.cli("select", "s01", "r01-a")
        cfg = json.loads(self.read("drafter.json"))
        cfg["decks"]["main"]["pages"] = ["s01"]
        (self.ws / "drafter.json").write_text(json.dumps(cfg))
        # pretend the attempt was built by pdf-drafter 2.x (WebKit): no engine fields
        bpath = self.attempt("s01", "r01-a") / "out" / "build.json"
        b = json.loads(bpath.read_text())
        for k in ("engine", "engine_version", "os"):
            b.pop(k)
        bpath.write_text(json.dumps(b))
        pdf_before = (self.attempt("s01", "r01-a") / "out" / "page.pdf").read_bytes()
        r = self.cli("deck", "build")
        self.assertEqual(r["rebuilt"], [])
        self.assertEqual(r["other_engine"], [{"page": "s01", "attempt": "r01-a", "engine": "webkit", "stale": False}])
        self.assertTrue(any("--rebuild-engine" in w for w in r["warnings"]))
        self.assertEqual((self.attempt("s01", "r01-a") / "out" / "page.pdf").read_bytes(), pdf_before)
        data = (self.ws / "_gallery" / "data.js").read_text()
        self.assertIn('"engine": "webkit"', data)
        r = self.cli("deck", "build", "--rebuild-engine", "--compress", "--quality", "0.5")
        self.assertEqual(r["rebuilt"], ["s01/r01-a"])
        self.assertEqual(r["other_engine"], [])
        self.assertTrue(r["compressed"]["lossless"])
        self.assertIn("lossless only since 3.0", " ".join(r["notes"]))
        self.assertTrue(json.loads(bpath.read_text())["engine"])

    def test_meta_validation(self) -> None:
        self.write_attempt("s01", "r01-a", GOOD_HTML)
        self.fill_meta("s01", "r01-a", round=7)
        r = self.build("r01-a", 1)
        self.assertEqual(r["errors"], ["meta"])

    def test_a4(self) -> None:
        d = self.tmp / "a4"
        d.mkdir()
        from helpers import run
        self.assertEqual(run(d, "init", "--size", "a4")[0], 0)
        self.assertEqual(run(d, "page", "add", "d01", "Doc")[0], 0)
        self.assertEqual(run(d, "round", "new", "d01", "--slots", "1")[0], 0)
        att = d / "pages/d01/attempts/r01-a"
        (att / "index.html").write_text(GOOD_HTML)
        code, data, out = run(d, "build", "d01/r01-a")
        self.assertEqual(code, 0, out)
        self.assertEqual([round(x) for x in data["pdf"]["size_pt"]], [596, 842])

    def test_deck_export_flow(self) -> None:
        self.cli("page", "add", "s02", "Two")
        self.cli("round", "new", "s02", "--slots", "1")
        self.write_attempt("s01", "r01-a", GOOD_HTML)
        self.write_attempt("s02", "r01-a", GOOD_HTML.replace("Hello", "Second"))
        self.cli("build", "--page", "s01", expect=None)
        self.cli("select", "s01", "r01-a")
        r = self.cli("deck", "build", expect=1)
        self.assertEqual(r["missing"], ["s02"])
        self.cli("select", "s02", "r01-a")  # not built yet: deck build builds it
        r = self.cli("deck", "build")
        self.assertEqual(r["pdf_pages"], 2)
        self.assertEqual(r["rebuilt"], ["s02/r01-a"])
        out = Path(r["output"])
        self.assertTrue(out.is_file())
        r2 = self.cli("deck", "build", "main", "--compress", "--copy-to", str(self.tmp / "copy"))
        self.assertTrue(Path(r2["archived"]).is_file())
        self.assertEqual(Path(r2["archived"]).parent.name, "archive")
        self.assertTrue((self.tmp / "copy" / out.name).is_file())
        self.assertIsNotNone(r2["compressed"])
        exp = self.cli("export", "png", "--selected", "--out", str(self.tmp / "png"))
        self.assertEqual(sorted(Path(f).name for f in exp["files"]), ["s01_r01-a.png", "s02_r01-a.png"])
        fonts = self.ws / "shared" / "fonts"
        (fonts / "x.woff2").write_bytes(b"wOF2fake")
        (self.ws / "shared" / "styles" / "base.css").write_text(
            (self.ws / "shared" / "styles" / "base.css").read_text() +
            "\n@font-face{font-family:X;src:url(../fonts/x.woff2) format('woff2')}\n")
        (self.attempt("s01", "r01-a") / "assets" / "dot.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
        self.write_attempt("s01", "r01-a", GOOD_HTML.replace("</section>", '<img src="assets/dot.svg"></section>'))
        exp = self.cli("export", "html", "s01/r01-a", "--out", str(self.tmp / "html"))
        html = Path(exp["files"][0]).read_text()
        self.assertNotIn('<link rel="stylesheet"', html)
        self.assertIn("data:font/woff2;base64,", html)
        self.assertIn("data:image/svg+xml;base64,", html)
        self.assertEqual(exp["warnings"], [])
        # gallery data reflects builds and the deck
        data = self.cli("gallery")
        js = Path(data["data"]).read_text()
        self.assertIn('"latest": "../decks/main/deck.pdf"', js)
        self.assertIn('"image": "../pages/s01/attempts/r01-a/out/page.png"', js)

    def test_hd_png_zip_pdf_export_and_api(self) -> None:
        import os
        import struct
        import threading
        import urllib.error
        import urllib.request
        import zipfile
        from unittest import mock

        def png_size(p: Path):
            return struct.unpack(">II", p.read_bytes()[16:24])

        self.cli("page", "add", "s02", "Two")
        self.cli("round", "new", "s02", "--slots", "1")
        self.write_attempt("s01", "r01-a", GOOD_HTML)
        self.write_attempt("s01", "r01-b", GOOD_HTML.replace("Hello", "Bee"))
        self.write_attempt("s01", "r01-c", GOOD_HTML, ".page{width:4000px}")  # overflow -> failed
        self.write_attempt("s02", "r01-a", GOOD_HTML.replace("Hello", "Second"))
        r = self.build("r01-a", 0)
        out = self.attempt("s01", "r01-a") / "out"
        w, h = png_size(out / "page.png")
        self.assertEqual(png_size(out / "page@2x.png"), (2 * w, 2 * h))
        self.assertEqual(r["png_hd"], {"path": "out/page@2x.png", "width": 2 * w, "height": 2 * h})
        self.build("r01-b", 0)
        self.build("r01-c", 1)
        # gallery contract: files.image_hd
        js = (self.ws / "_gallery" / "data.js").read_text()
        self.assertIn('"image_hd": "../pages/s01/attempts/r01-a/out/page@2x.png"', js)

        # export pdf: missing selection -> exit 1 with the missing pages
        r = self.cli("export", "pdf", "--out", str(self.tmp / "deck.pdf"), expect=1)
        self.assertEqual(r["missing"], ["s01", "s02"])
        self.cli("select", "s01", "r01-b")
        self.cli("select", "s02", "r01-a")  # not built yet
        r = self.cli("export", "pdf", "--out", str(self.tmp / "mydeck"))
        self.assertEqual(r["path"], str(self.tmp / "mydeck.pdf"))
        self.assertTrue((self.tmp / "mydeck.pdf").read_bytes().startswith(b"%PDF"))
        self.assertEqual(len(r["pages"]), 2)

        # export zip (selected): deck order, numbered, 2x
        r = self.cli("export", "zip", "--out", str(self.tmp / "sel.zip"))
        with zipfile.ZipFile(str(self.tmp / "sel.zip")) as z:
            self.assertEqual(z.namelist(), ["01_s01-r01-b.png", "02_s02-r01-a.png"])
            self.assertEqual(struct.unpack(">II", z.read("01_s01-r01-b.png")[16:24]), (2 * w, 2 * h))
        # export zip --all: failed attempts left out; an older build without @2x is rasterized on demand
        (self.attempt("s01", "r01-a") / "out" / "page@2x.png").unlink()
        r = self.cli("export", "zip", "--all", "--out", str(self.tmp / "all.zip"))
        with zipfile.ZipFile(str(self.tmp / "all.zip")) as z:
            self.assertEqual(sorted(z.namelist()), ["s01/r01-a.png", "s01/r01-b.png", "s02/r01-a.png"])
        self.assertTrue((self.attempt("s01", "r01-a") / "out" / "page@2x.png").is_file())
        self.cli("export", "zip", "--all", "--deck", "main", "--out", str(self.tmp / "x.zip"), expect=2)
        self.cli("export", "pdf", "--all", "--out", str(self.tmp / "x.pdf"), expect=2)
        # export png now writes the 2x image
        exp = self.cli("export", "png", "s01/r01-a", "--out", str(self.tmp / "png"))
        self.assertEqual(png_size(Path(exp["files"][0])), (2 * w, 2 * h))

        # serve /api/export with the save path injected (no dialog)
        from drafter.serve import make_server
        from drafter.workspace import Workspace
        srv = make_server(Workspace.load(self.ws), 0, token="t")
        th = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        th.start()
        try:
            def post(body):
                req = urllib.request.Request("http://127.0.0.1:%d/api/export" % srv.port,
                                             data=json.dumps(body).encode(), method="POST",
                                             headers={"X-Drafter-Token": "t", "Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=120) as resp:
                    return json.loads(resp.read())
            dest = self.tmp / "api"
            dest.mkdir()
            with mock.patch.dict(os.environ, {"PDF_DRAFTER_SAVE_PATH": str(dest)}):
                res = post({"kind": "pdf", "deck": "main"})
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["path"], str(dest / "deck.pdf"))
                res = post({"kind": "zip_selected"})
                self.assertTrue(res["ok"], res)
                self.assertEqual(Path(res["path"]).name, "Test_images.zip")
                res = post({"kind": "zip_all"})
                self.assertTrue(res["ok"], res)
                self.assertEqual(Path(res["path"]).name, "Test_all-versions.zip")
            with mock.patch.dict(os.environ, {"PDF_DRAFTER_SAVE_PATH": "-"}):
                self.assertEqual(post({"kind": "zip_all"}), {"ok": False, "cancelled": True})
            # no save dialog (Linux, or the dialog fails): one-time browser download
            with mock.patch.dict(os.environ, {"PDF_DRAFTER_SAVE_PATH": "download"}):
                res = post({"kind": "pdf", "deck": "main"})
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["name"], "deck.pdf")
                self.assertTrue(res["download"].startswith("/api/export/"))
                url = "http://127.0.0.1:%d%s" % (srv.port, res["download"])
                with urllib.request.urlopen(url, timeout=30) as resp:
                    self.assertTrue(resp.read().startswith(b"%PDF"))
                    self.assertIn("attachment", resp.headers["Content-Disposition"])
                with self.assertRaises(urllib.error.HTTPError):  # one time only
                    urllib.request.urlopen(url, timeout=30)
                self.assertEqual(list((self.ws / ".drafter" / "exports").iterdir()), [])
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
