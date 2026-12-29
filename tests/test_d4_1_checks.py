"""Text checks on real Chromium layouts and saved build artifacts."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from helpers import REPO, WorkspaceCase, can_render
from drafter import build, cdp, gallery, library, render, shared, workspace


class GalleryTextTest(unittest.TestCase):
    def test_labels(self):
        labels = (REPO / "assets/gallery/i18n.js").read_text(encoding="utf-8")
        self.assertEqual(labels.count('"about.noWarningsOrErrors"'), 2)
        for key in ("contrast.name", "contrast.desc", "word_break.name", "word_break.desc", "status.reference"):
            self.assertEqual(labels.count('"check.' + key + '"'), 2)


@unittest.skipUnless(can_render(), "Chromium required")
class TextChecks(WorkspaceCase):
    size = "640x480"
    use_library = False

    def setUp(self):
        super().setUp()
        self.cli("round", "new", "s01", "--slots", "1", "--no-resolve")
        self.workspace = workspace.Workspace.load(self.ws)
        self.out = self.attempt("s01", "r01-a") / "out"

    def draft(self, body, css=""):
        self.write_attempt("s01", "r01-a", """<!doctype html><meta charset=utf-8>
            <style>body{margin:0;font:16px Arial}.page{height:480px}div{color:#999}""" + css +
            '</style><section class="page">' + body + '</section>')

    def run_build(self, **levels):
        self.workspace.config["checks"].update(levels)
        result = build.build_attempt(self.workspace, "s01", "r01-a")
        self.assertEqual(result["checks"], json.loads((self.out / "build.json").read_text())["checks"])
        return result

    def test_thresholds_and_grouping(self):
        self.draft('''<section data-template="list"><div>one</div><div>two</div>
            <div style="color:black">pass</div><div style="font-size:24px">large</div>
            <div style="font-size:18.66px;font-weight:700">bold</div>
            <div style="font-size:18px;font-weight:700">small</div>
            <article data-component="card"><div>nested</div></article></section>''',
            "div{color:#888}")
        result = self.run_build()
        check = result["checks"]["contrast"]
        self.assertEqual(check["status"], "warn")
        self.assertEqual(check["checked"], 7)
        self.assertEqual(len(check["items"]), 2)
        groups = {i["component"]: i for i in check["items"]}
        self.assertEqual(groups[""]["count"], 3)
        self.assertEqual(groups[""]["template"], "list")
        self.assertEqual(groups["card"]["template"], "")
        self.assertIn("3 texts", " ".join(build.summary_lines(result)))
        self.assertIn("#888888 on #ffffff", gallery._item_text(groups["card"]))

    def test_threshold_before_rounding(self):
        self.draft('<div style="color:black;opacity:.53443555">near threshold</div>')
        check = self.run_build()["checks"]["contrast"]
        self.assertEqual(check["status"], "warn")
        self.assertEqual(check["items"][0]["ratio"], 4.5)

    def test_backgrounds_color_and_opacity(self):
        self.draft('''<div id="gradient">gradient</div><div id="image">image</div>
            <div id="current">current</div><article style="opacity:.5"><div id="alpha">alpha</div></article>
            <div id="wide">wide</div><div style="color:transparent">hidden</div>''',
            '''#gradient{background:linear-gradient(to right,#999 20%,white)}
            #image{background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='10'%3E%3Crect width='10' height='10' fill='%23aaa'/%3E%3C/svg%3E")}
            #current{color:#777;background:currentColor}
            #alpha{color:color(srgb 0 0 0 / .5)}
            #wide{-webkit-text-fill-color:oklch(70% 0 0)}''')
        check = self.run_build()["checks"]["contrast"]
        items = {i["text"]: i for i in check["items"]}
        self.assertEqual(check["checked"], 5)
        self.assertEqual(items["gradient"]["ratio"], 1)
        self.assertEqual(items["image"]["bg"], "#aaaaaa")
        self.assertEqual(items["current"]["ratio"], 1)
        self.assertEqual(items["alpha"]["fg"], "#00000040")
        self.assertAlmostEqual(items["alpha"]["ratio"], 1.84, delta=.03)
        self.assertIn("wide", items)

    def test_svg_and_unverified(self):
        self.draft('''<svg width="300" height="100" viewBox="0 0 150 50">
            <defs><linearGradient id="g"><stop stop-color="red"/></linearGradient></defs>
            <text y="15" font-size="12" fill="#888">large</text>
            <text y="30" font-size="10" fill="black" fill-opacity=".4">faint</text>
            <text y="45" fill="url(#g)">unknown</text></svg>
            <div style="background-clip:text;color:transparent;background-image:linear-gradient(red,blue)">clip</div>
            <div style="position:absolute;left:800px">outside</div>''')
        check = self.run_build()["checks"]["contrast"]
        self.assertEqual(check["unverified"], 3)
        self.assertEqual(check["checked"], 5)
        self.assertEqual([i["fg"] for i in check["items"]], ["#00000066"])
        self.draft('<div style="background-clip:text;color:transparent">clip</div>')
        result = self.run_build(contrast="error")
        self.assertEqual(result["checks"]["contrast"]["status"], "info")
        self.assertTrue(gallery.failed_checks(result)[0]["reference"])

    def test_exceptions_and_levels(self):
        self.draft('<div class="allow">가나다라</div><div>가나다라</div>',
                   "div{width:1em;word-break:break-all}")
        self.fill_meta("s01", "r01-a", exceptions=[
            {"check": name, "selector": ".allow", "reason": "approved"} for name in ("contrast", "word_break")])
        result = self.run_build(contrast="error", word_break="error")
        for name, count in (("contrast", 1), ("word_break", 3)):
            check = result["checks"][name]
            self.assertEqual(check["status"], "fail")
            self.assertEqual(len(check["items"]), count)
            self.assertEqual(len(check["info"]), count)
            self.assertTrue(check["info"][0]["accepted"])
        self.draft('<div class="allow">가나다라</div>', "div{width:1em;word-break:break-all}")
        result = self.run_build()
        self.assertTrue(result["ok"])
        self.assertEqual(result["checks"]["word_break"]["status"], "info")
        self.assertFalse(gallery.failed_checks(result)[0]["reference"])
        self.assertNotIn("on #ffffff", " ".join(build.summary_lines(result)))

    def test_word_break(self):
        self.draft('''<div id="split">가나다라</div><div>가 나</div><div>가<br>나</div><div>가<wbr>나</div>
            <div>가&shy;나</div><div>가&#8203;나</div><div>가<span>나</span></div>
            <div style="transform:rotate(30deg)">가나</div><div style="transform:skewX(10deg)">가나</div>
            <div style="writing-mode:vertical-rl;height:1em">가나</div>
            <div style="word-break:keep-all">가나</div><div style="opacity:0">가나</div>
            <svg><text y="30">가나</text></svg>''', "div{width:1em;word-break:break-all}")
        items = self.run_build(overflow=False)["checks"]["word_break"]["items"]
        self.assertEqual([i["detail"] for i in items], ["가/나다라", "가나/다라", "가나다/라"])

    def artifacts(self):
        pdf = (self.out / "page.pdf").read_bytes()
        pdf = re.sub(rb"/(CreationDate|ModDate) \(D:[^)]*\)", b"", pdf)
        return (pdf, (self.out / "page.png").read_bytes(), (self.out / "page@2x.png").read_bytes())

    def test_artifacts_and_failure(self):
        self.draft("<div>Example</div>")
        with render.session():
            with patch.object(render, "_measure_contrast", side_effect=render.CDPError("timeout", timeout=True)) as measure:
                result = self.run_build(contrast="off", word_break="off")
                measure.assert_not_called()
                self.assertEqual(result["checks"]["word_break"]["status"], "off")
                baseline = self.artifacts()
                result = self.run_build(contrast="error", word_break="warn")
                self.assertTrue(result["ok"])
                self.assertEqual(result["checks"]["contrast"]["status"], "info")
                self.assertIn("timeout", result["checks"]["contrast"]["message"])
                self.assertEqual(self.artifacts(), baseline)
            result = self.run_build(contrast="warn")
            self.assertEqual(result["checks"]["contrast"]["status"], "warn")
            self.assertEqual(self.artifacts(), baseline)

    def test_browser_dies_during_contrast(self):
        self.draft("<div>Example</div>")
        cache = self.tmp / "profiles"
        call = cdp.Page.call
        killed = []

        def interrupt(page, method, params=None, deadline=None):
            if method == "Page.captureScreenshot" and params.get("optimizeForSpeed") and not killed:
                killed.append(page.browser.proc)
                cdp.kill_tree(page.browser.proc)
            return call(page, method, params, deadline)

        with patch.dict(os.environ, PDF_DRAFTER_CACHE=str(cache)), patch.object(cdp.Page, "call", interrupt):
            with render.session() as session:
                result = self.run_build(contrast="error")
                self.assertTrue(result["ok"])
                self.assertEqual(result["checks"]["contrast"]["status"], "info")
                self.assertTrue(result["checks"]["contrast"]["measurement_failed"])
                self.assertIsNone(session.browser)
                self.assertEqual(len(killed), 1)
                self.assertIsNotNone(killed[0].poll())
                baseline = self.artifacts()
                result = self.run_build(contrast="warn")
                self.assertTrue(result["ok"])
                self.assertEqual(result["checks"]["contrast"]["status"], "warn")
                self.assertEqual(self.artifacts(), baseline)
                replacement = session.browser.proc
            self.assertIsNotNone(replacement.poll())
            self.assertFalse(list(cache.glob("profile-*")))
            if not sys.platform.startswith("win"):
                listing = subprocess.run(["ps", "-ax", "-o", "command"], capture_output=True,
                                         encoding="utf-8", errors="replace", check=True)
                self.assertFalse(str(cache / "profile-") in listing.stdout)


class ContrastLibraryTest(WorkspaceCase):
    def setUp(self):
        super().setUp()
        self.workspace = workspace.Workspace.load(self.ws)
        self.path = self.ws / "library/contrast.json"
        self.item = {"component": "card", "template": "", "fg": "#999999", "bg": "#ffffff",
                     "ratio": 2.85, "large": False, "count": 2}
        self.data = {"format_version": 1, "theme": "blue", "items": [self.item]}

    def test_page_classification(self):
        def classify(theme="blue", base=False):
            other = dict(self.item, component="other")
            template = dict(self.item, component="", template="grid")
            plain = dict(self.item, component="")
            known = dict(self.item, bg="#f8f8f8")
            check = {"items": [known, other, template, plain], "info": [], "status": "fail"}
            build._classify_contrast(self.workspace, check, theme, base)
            return check

        for broken in (None, "{", "[]", '{"format_version":1,"theme":"blue","items":[{}]}'):
            if broken is not None:
                self.path.write_text(broken, encoding="utf-8")
            check = classify()
            self.assertEqual(check["status"], "info")
            self.assertIn("lib sheet", check["message"])
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        self.assertIn("theme", classify("red")["message"])
        self.assertEqual(classify(base=True)["status"], "info")
        check = classify()
        self.assertEqual(check["status"], "fail")
        self.assertEqual(len(check["info"]), 1)
        self.assertEqual(len(check["items"]), 3)
        self.data["items"].extend([dict(self.item, component="", template="grid"), dict(self.item, component="")])
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        self.assertEqual(len(classify()["items"]), 2)

    @unittest.skipUnless(can_render(), "Chromium required")
    def test_page_with_library(self):
        self.cli("round", "new", "s01", "--slots", "1", "--no-resolve")
        self.write_attempt("s01", "r01-a", """<!doctype html><style>div{font:16px Arial;color:#999}</style>
            <section class="page" data-theme="blue"><div data-component="card">known</div>
            <div data-component="new">new</div></section>""")
        self.workspace.config["checks"]["contrast"] = "error"
        result = build.build_attempt(self.workspace, "s01", "r01-a")
        self.assertEqual(result["checks"]["contrast"]["status"], "info")
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        result = build.build_attempt(self.workspace, "s01", "r01-a")
        check = result["checks"]["contrast"]
        self.assertEqual(check["status"], "fail")
        self.assertEqual([i["component"] for i in check["info"]], ["card"])
        self.assertEqual([i["component"] for i in check["items"]], ["new"])
        self.workspace.config["checks"]["contrast"] = "warn"
        result = build.build_attempt(self.workspace, "s01", "r01-a")
        self.assertEqual(result["checks"]["contrast"]["status"], "warn")

    def test_additions_only(self):
        for old, new in (({}, {"contrast.json": "a"}), ({"contrast.json": "a"}, {}),
                         ({"contrast.json": "a"}, {"contrast.json": "b"})):
            self.assertEqual(shared.additions_only(self.ws, {"files": old}, self.ws, {"files": new}), (True, []))

    def test_merge_missing_and_stable_file(self):
        def collect(sheets):
            warnings, info = [], []
            library._check_contrast(self.workspace, {"default_theme": "blue"}, sheets, warnings, info, True)
            return warnings, info

        first = {"checked": 2, "unverified": 0, "info": [self.item]}
        second = {"checked": 3, "unverified": 1, "info": [dict(self.item, ratio=2.45)]}
        sheets = {"cmp01": first, "tpl01": second}
        warnings, info = collect(sheets)
        self.assertEqual(len(warnings), 1)
        self.assertIn("cmp01, tpl01", warnings[0])
        self.assertIn("1 text", info[0])
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["items"],
                         [dict(self.item, count=4, ratio=2.45)])
        original = self.path.read_bytes()
        with patch.object(library, "write_json_atomic") as write:
            collect(sheets)
            write.assert_not_called()
        for bad in (None, {"status": "off"}, {"checked": 0, "unverified": 0, "measurement_failed": True}):
            _, info = collect({"cmp01": bad})
            self.assertIn("lib sheet", info[0])
            self.assertEqual(self.path.read_bytes(), original)
        collect({})
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["items"], [])

    @unittest.skipUnless(can_render(), "Chromium required")
    def test_sheet_adopt_release_and_snapshot(self):
        root = self.ws / "library"
        shutil.copytree(REPO / "examples/minimal/library", root, dirs_exist_ok=True)
        css = root / "components.css"
        with css.open("a", encoding="utf-8") as file:
            file.write("\n.c-objective p, .sheet-id, .sheet > h1 {color:#999}\n")
        self.workspace.config["checks"]["contrast"] = "error"
        self.workspace.save_config()
        result = self.cli("lib", "sheet")
        check = result["sheets"]["cmp01"]["checks"]["contrast"]
        self.assertEqual(check["status"], "info")
        self.assertEqual([i["component"] for i in check["info"]], ["objective"])
        self.assertFalse(self.path.exists())
        adopted = self.cli("lib", "adopt", "sample")
        self.assertFalse(self.path.exists())
        origin = shared.library_root("sample")
        release = origin / "releases" / adopted["released"]
        self.assertTrue((release / "contrast.json").is_file())
        self.assertEqual((release / "contrast.json").read_bytes(), (origin / "library/contrast.json").read_bytes())
        original = (origin / "library/contrast.json").read_bytes()
        ws = workspace.Workspace.load(origin)
        warnings, info = [], []
        self.assertFalse(library.check_catalog(ws, library.load_catalog(ws), warnings, info))
        self.assertTrue(any("contrast:" in w for w in warnings))
        self.assertTrue(any("lib snapshot" in i for i in info))
        self.assertEqual((origin / "library/contrast.json").read_bytes(), original)
        self.assertFalse(shared.release_library(ws)["created"])
        self.cli("lib", "check")
        self.assertTrue(self.path.exists())
        local = self.path.read_bytes()
        self.workspace.config["checks"]["contrast"] = "off"
        self.workspace.save_config()
        self.assertFalse(any(w.startswith("contrast:") for w in self.cli("lib", "check")["warnings"]))
        self.assertEqual(self.path.read_bytes(), local)
        self.cli("lib", "use", "sample")
        self.path.unlink()
        self.cli("lib", "check", expect=1)
        self.assertFalse(self.path.exists())
        library.snapshot(ws, "new revision")
        from drafter import sheets
        sheets.build_sheets(ws)
        (origin / "library/contrast.json").unlink()
        self.assertTrue(shared.release_library(ws)["created"])
        self.assertTrue((origin / "library/contrast.json").is_file())
