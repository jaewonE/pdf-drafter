"""Static URL scan (always) and WebKit builds, deck, export (macOS with swiftc only)."""
from __future__ import annotations

import json
import shutil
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


@unittest.skipUnless(can_render(), "needs macOS + swiftc (set PDF_DRAFTER_SKIP_RENDER to skip)")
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
        self.assertIn("fetch https://example.com/api", details)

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

    def test_gradient_alpha(self) -> None:
        """WebKit createPDF drops gradient alpha: translucent CSS gradients and SVG stops must fail."""
        bad = {
            "a": "background: linear-gradient(transparent 62%, rgba(123,92,184,.16) 62%)",
            "b": "background: linear-gradient(rgba(123,92,184,0) 62%, rgba(123,92,184,.16) 62%)",
            "e": "background: linear-gradient(90deg, rgba(0,0,255,.2), rgba(255,0,0,.6))",
            "m": "-webkit-mask-image: radial-gradient(#000, transparent)",
            "h": "background: linear-gradient(#ff000080, #00f)",
            "n": "background: linear-gradient(transparent 50%, red 50%) no-repeat; background-size: 50% 100%",
            "s": "background: linear-gradient(transparent 50%, red 50%); background-size: 100% 100%",
        }
        good = {
            "c": "background: linear-gradient(#fff 62%, #ede8f6 62%)",
            "d": "background: rgba(123,92,184,.16)",
            "f": "box-shadow: inset 0 -14px 0 rgba(123,92,184,.16)",
            "o": "background: linear-gradient(red, blue); opacity: .5",
            # really tiled gradients keep their alpha in WebKit PDFs
            "t": "background-image: radial-gradient(circle, #99a 3px, transparent 4px); background-size: 24px 24px; height: 60px",
            "x": "background: linear-gradient(transparent 50%, rgba(0,0,255,.5) 50%); background-size: 100% 20px; height: 60px",
        }
        def page(rules: dict, extra: str = "") -> str:
            spans = "".join('<p class="%s">%s</p>' % (k, k) for k in rules)
            css = "".join(".%s{%s}" % (k, v) for k, v in rules.items())
            return GOOD_HTML.replace("</section>", spans + extra + "</section>"), css

        html, css = page(good, '<svg width="10" height="10"><defs><linearGradient id="ok">'
                                '<stop offset="0" stop-color="red"/><stop offset="1" stop-color="blue"/>'
                                '</linearGradient></defs><rect width="10" height="10" fill="url(#ok)"/></svg>')
        self.write_attempt("s01", "r01-a", html, css)
        r = self.build("r01-a", 0)
        self.assertEqual(r["checks"]["gradient_alpha"]["status"], "pass")

        html, css = page(bad)
        self.write_attempt("s01", "r01-b", html, css + ".page::before{content:'';background:linear-gradient(transparent,red)}")
        r = self.build("r01-b", 1)
        self.assertEqual(r["errors"], ["gradient_alpha"])
        sels = " ".join(i["selector"] for i in r["checks"]["gradient_alpha"]["items"])
        for k in bad:
            self.assertIn("p.%s" % k, sels)
        self.assertIn("::before", sels)

        svg = ('<svg width="300" height="100"><defs>'
               '<linearGradient id="g1"><stop offset="0" stop-color="#00f" stop-opacity=".2"/>'
               '<stop offset="1" stop-color="#f00"/></linearGradient>'
               '<radialGradient id="g2"><stop offset="0" stop-color="rgba(0,0,255,0.2)"/>'
               '<stop offset="1" stop-color="#f00"/></radialGradient></defs>'
               '<rect width="100" height="100" fill="url(#g1)"/><circle cx="200" cy="50" r="50" fill="url(#g2)"/></svg>')
        self.write_attempt("s01", "r01-c", GOOD_HTML.replace("</section>", svg + "</section>"))
        r = self.build("r01-c", 1)
        self.assertEqual(r["errors"], ["gradient_alpha"])
        details = " ".join(i["detail"] for i in r["checks"]["gradient_alpha"]["items"])
        self.assertIn("stop-opacity", details)
        self.assertIn("stop-color", details)
        sels = " ".join(i["selector"] for i in r["checks"]["gradient_alpha"]["items"])
        self.assertIn("#g1", sels)
        self.assertIn("#g2", sels)

        cfg = json.loads(self.read("drafter.json"))
        self.assertEqual(cfg["checks"]["gradient_alpha"], "error")
        cfg["checks"]["gradient_alpha"] = "warn"
        (self.ws / "drafter.json").write_text(json.dumps(cfg))
        r = self.build("r01-c", 0)
        self.assertEqual(r["warnings"], ["gradient_alpha"])
        cfg["checks"]["gradient_alpha"] = "off"
        (self.ws / "drafter.json").write_text(json.dumps(cfg))
        r = self.build("r01-c", 0)
        self.assertEqual(r["checks"]["gradient_alpha"]["status"], "off")
        cfg["checks"]["gradient_alpha"] = "maybe"
        (self.ws / "drafter.json").write_text(json.dumps(cfg))
        self.build("r01-c", 2)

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
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
