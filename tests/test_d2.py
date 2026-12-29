from __future__ import annotations

import hashlib
import http.client
import json
from pathlib import Path
import shutil
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import zipfile

from helpers import REPO, WorkspaceCase, can_render, run
from drafter import ref_inputs, serve
from drafter.workspace import Workspace


class SettingsTests(WorkspaceCase):
    def test_config_validation_and_concurrent_updates(self):
        settings = self.cli("config", "get")["settings"]
        self.assertEqual(settings["library.default_theme"], "blue")
        self.assertEqual(settings["gallery_mode"], "live")
        self.assertEqual(self.cli("config", "get", "ui_visual_review")["value"], False)
        for key, value in (("title", "other"), ("lang", "de"), ("checks.library", "error"),
                           ("ui_visual_review", "1"), ("library.default_theme", "red"),
                           ("round_defaults", '{"slots":true}'), ("round_defaults", '{"unknown":0}'),
                           ("round_defaults", '{"producers":{"aa":"model"}}')):
            self.cli("config", "set", key, value, expect=2)
        with ThreadPoolExecutor() as executor:
            writes = [executor.submit(run, self.ws, "config", "set", key, value)
                      for key, value in (("visual_review", "agent"), ("ui_agent", "Agent A"),
                                         ("round_defaults", '{"slots":2,"producers":{"b":"Agent B"}}'))]
        self.assertTrue(all(f.result()[0] == 0 for f in writes))
        saved = self.cli("config", "get")["settings"]
        self.assertEqual(saved["visual_review"], "agent")
        self.assertEqual(saved["ui_agent"], "Agent A")
        self.assertEqual(saved["round_defaults"], {"slots": 2, "producers": {"b": "Agent B"}})

    def test_settings_api_auth_validation_and_disk_refresh(self):
        server = serve.make_server(Workspace.load(self.ws), 0, token="test-token")
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def request(path, body=None, token="test-token"):
            client = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
            try:
                headers = {"Content-Type": "application/json", "X-Drafter-Token": token}
                client.request("POST" if body is not None else "GET", path,
                               json.dumps(body) if body is not None else None, headers)
                response = client.getresponse()
                return response.status, json.loads(response.read())
            finally:
                client.close()

        self.assertEqual(request("/api/settings", {"ui_agent": "unauthorized"}, "")[0], 403)
        self.assertEqual(request("/api/settings", {"ui_agent": "partial", "unknown": True})[0], 400)
        self.assertEqual(request("/api/settings")[1]["settings"]["ui_agent"], "")
        self.assertEqual(request("/api/settings", {"gallery_mode": "file", "ui_visual_review": True})[0], 200)
        self.assertEqual(self.cli("config", "get", "gallery_mode")["value"], "file")
        self.assertTrue(self.cli("config", "get", "ui_visual_review")["value"])
        self.cli("config", "set", "ui_agent", "CLI edit")
        self.assertEqual(request("/api/settings")[1]["settings"]["ui_agent"], "CLI edit")
        self.assertEqual(request("/api/data")[1]["settings"]["ui_agent"], "CLI edit")

    def test_theme_default_and_hyphenated_variant(self):
        blue = self.ws / "library/themes/blue.css"
        before = blue.read_bytes()
        self.cli("theme", "add", "dark-red", "--from", "blue")
        self.assertEqual(blue.read_bytes(), before)
        self.assertIn('[data-theme="dark-red"]', self.read("library/themes/dark-red.css"))
        self.cli("theme", "add", "dark-red", expect=2)
        self.cli("theme", "default", "dark-red")
        self.assertEqual(self.cli("theme", "list")["default_theme"], "dark-red")
        config = json.loads(self.read("drafter.json"))
        self.assertEqual(config["library"], {"enabled": True})
        self.cli("round", "new", "s01", "--slots", "1")
        orig = self.attempt("s01", "r01-a") / "index.html"
        html = orig.read_text(encoding="utf-8")
        self.assertIn('data-theme="dark-red"', html)
        self.assertIn("- Theme: \x60dark-red\x60", self.read("pages/s01/BRIEF.md"))
        self.cli("round", "new", "s01", "--variant", "theme-blue", "--from", "r01-a", "--theme", "blue")
        self.assertEqual(orig.read_text(encoding="utf-8"), html)
        self.assertEqual((self.attempt("s01", "r01-a-theme-blue") / "index.html").read_text(encoding="utf-8"),
                         html.replace('data-theme="dark-red"', 'data-theme="blue"'))
        self.assertIn("Theme: blue", self.cli("prompt", "s01", "r01-a-theme-blue")["prompt"])


class LegacyTests(WorkspaceCase):
    use_library = False

    @unittest.skipUnless(can_render(), "requires a Chromium browser")
    def test_build_without_library_skips_theme_check(self):
        self.cli("round", "new", "s01", "--slots", "1")
        self.assertNotIn("library", self.cli("build", "s01/r01-a")["checks"])

    def test_legacy_prompt_gallery_and_library_opt_in(self):
        self.cli("round", "new", "s01", "--slots", "1")
        text = self.cli("prompt", "s01", "r01-a")["prompt"]
        self.assertIn("tokens.css → base.css → page.css", text)
        self.assertNotIn("Design library (required)", text)
        self.assertNotIn("{{", text)
        self.assertFalse((self.ws / "library").exists())
        self.assertIn("window.DRAFTER", self.read_gallery())
        self.assertIsNone(self.cli("status", "--library")["library_rev"])
        self.cli("lib", "init", "--theme", "paper")
        self.assertEqual(self.cli("theme", "list")["default_theme"], "paper")
        self.assertIn("tokens.css", (self.attempt("s01", "r01-a") / "index.html").read_text(encoding="utf-8"))

    def read_gallery(self):
        self.cli("gallery")
        return self.read("_gallery/data.js")


class ReferenceTests(WorkspaceCase):
    def test_reference_add_other_original_and_prompt(self):
        src = self.tmp / "Original example.docx"
        src.write_bytes(b"reference bytes")
        self.cli("ref", "add", str(src), str(src))
        refs = self.cli("ref", "list")["references"]
        self.assertEqual([r["name"] for r in refs], ["original-example", "original-example-2"])
        self.assertEqual(refs[0]["status"], "direct")
        self.assertIn("agent analyzes directly", self.cli("ref", "prep")["messages"][0])
        path = self.ws / "references/original-example/original.docx"
        self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), hashlib.sha256(src.read_bytes()).digest())
        prompt = self.cli("ref", "prompt", "original-example")["prompt"]
        self.assertIn(str(path), prompt)
        self.assertNotIn("{{", prompt)

    def test_pptx_metadata_and_missing_converter(self):
        src = self.tmp / "theme.pptx"
        with zipfile.ZipFile(src, "w") as z:
            z.writestr("ppt/theme/theme1.xml", """<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
<a:themeElements><a:clrScheme><a:dk1><a:sysClr val="windowText" lastClr="222222"/></a:dk1></a:clrScheme>
<a:fontScheme><a:majorFont><a:latin typeface="Helvetica"/></a:majorFont><a:minorFont>
<a:latin typeface="Aptos"/></a:minorFont></a:fontScheme></a:themeElements></a:theme>""")
            z.writestr("ppt/slideLayouts/slideLayout1.xml", """<p:sldLayout xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
<p:cSld name="Title slide"/></p:sldLayout>""")
        facts = ref_inputs._pptx_facts(src)
        self.assertEqual(facts["theme_colors"], {"dk1": "222222"})
        self.assertEqual(facts["theme_fonts"]["minorFont"]["latin"], "Aptos")
        self.assertEqual(facts["slide_layouts"], ["Title slide"])
        from drafter import convert
        with self.assertRaisesRegex(ref_inputs.DrafterError, "export the presentation to PDF") as error:
            convert.convert_presentation(src, self.tmp, converters=[])
        self.assertEqual(error.exception.code, 2)

    @unittest.skipUnless(can_render(), "requires a Chromium browser")
    def test_html_pdf_image_preparation_and_crop(self):
        src = self.tmp / "reference"
        src.mkdir()
        (src / "index.html").write_text("""<link rel="stylesheet" href="style.css"><section><p>One</p></section>
<section><p>Two</p></section>""", encoding="utf-8")
        (src / "style.css").write_text(""":root{--accent:#0b5394}
body{margin:0}section{width:640px;height:180px;background:var(--accent)}
p{margin:0;color:white;font:24px Helvetica}""", encoding="utf-8")
        self.cli("ref", "add", str(src), "--name", "html")
        self.cli("ref", "prep", "html")
        facts = json.loads(self.read("references/html/facts.json"))
        self.assertEqual(facts["css_variables"]["--accent"]["root"], "#0b5394")
        self.assertEqual(facts["font_sizes"][0]["value"], "24px")
        self.assertEqual(len(facts["page_sizes_px"]), 2)
        self.assertEqual(facts["page_sizes_px"][0]["source_width"], 640)
        png = self.ws / "references/html/pages/p02.png"
        self.cli("ref", "add", str(png), "--name", "image")
        self.cli("ref", "prep", "image")
        pixels = self.ws / "references/image/pages/p01.png"
        self.assertEqual(ref_inputs.image_size(pixels)[0], 1920)
        self.cli("ref", "crop", "image", "p01", "--rect", "4,8,10,15")
        self.assertEqual(ref_inputs.image_size(pixels.with_name("p01-1.png")), (10, 15))
        self.cli("ref", "crop", "image", "p01", "--rect", "1918,0,10,15", expect=2)
        self.cli("round", "new", "s01", "--slots", "1")
        self.cli("build", "s01/r01-a")
        self.cli("ref", "add", str(self.attempt("s01", "r01-a") / "out" / "page.pdf"), "--name", "pdf")
        self.cli("ref", "prep", "pdf")
        info = json.loads(self.read("references/pdf/facts.json"))
        self.assertEqual(info["page_sizes_pt"], [[1440, 810]])


@unittest.skipUnless(can_render(), "requires a Chromium browser")
class LibraryBuildTests(WorkspaceCase):
    def setUp(self):
        super().setUp()
        shutil.copytree(REPO / "examples/minimal/library", self.ws / "library", dirs_exist_ok=True)

    def test_page_theme_warnings(self):
        self.cli("round", "new", "s01", "--slots", "1")
        demo = (REPO / "examples/minimal/pages/s01/attempts/r01-a/index.html").read_text(encoding="utf-8")
        for attr, problem in [('data-theme="old"', "unknown theme: old"), ("", "missing data-theme"),
                              ('data-theme="blue"', None)]:
            with self.subTest(attr=attr):
                self.write_attempt("s01", "r01-a", demo.replace('data-theme="blue"', attr), "")
                built = self.cli("build", "s01/r01-a")
                self.assertTrue(built["ok"])
                check = built["checks"]["library"]
                self.assertEqual(check["status"], "warn" if problem else "pass")
                if problem:
                    item, = check["items"]
                    self.assertEqual(item["kind"], "theme")
                    self.assertIn("page", item["selector"])
                    self.assertEqual(item["detail"], problem + "; available themes: blue")

    def test_checks_requests_and_snapshot(self):
        self.cli("round", "new", "s01", "--slots", "1")
        demo = (REPO / "examples/minimal/pages/s01/attempts/r01-a/index.html").read_text(encoding="utf-8")
        attempt = self.attempt("s01", "r01-a")
        for name in ("small", "large"):
            (attempt / "assets" / (name + ".svg")).write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><rect width="20" height="20"/></svg>',
                encoding="utf-8")
        demo = demo.replace("</h2>", '</h2><img alt="" src="assets/small.svg" '
                            'srcset="assets/small.svg 1x, assets/large.svg 2x">', 1)
        self.write_attempt("s01", "r01-a", demo, ".page { padding: calc(2 * var(--page-pad)); }\n")
        built = self.cli("build", "s01/r01-a")
        self.assertEqual(built["checks"]["library"]["status"], "pass")
        standalone = (attempt / "out/standalone.html").read_text(encoding="utf-8")
        self.assertIn("--color-primary: #0b5394", standalone)
        self.assertNotIn("@import", standalone)
        self.assertIn('srcset="data:image/svg+xml;base64,', standalone)
        self.assertNotIn("assets/large.svg", standalone)
        self.cli("select", "s01", "r01-a")
        before = self.meta("s01", "r01-a")["library_rev"]
        snapshot = self.cli("lib", "snapshot", "--reason", "test preservation")
        self.assertNotEqual(snapshot["rev"], before)
        self.assertEqual(self.cli("status", "--library")["different"][0]["page"], "s01")
        self.assertEqual((attempt / "out/standalone.html").read_text(encoding="utf-8"), standalone)
        self.assertIn("test preservation", self.cli("lib", "log", "--since-last")["log"])
        self.assertEqual(self.cli("lib", "log", "--since-last")["log"], "")
        self.cli("round", "new", "s01", "--slots", "1")
        demo = demo.replace('data-template="agenda"', 'data-template="unknown"').replace(
            'data-component="heading"', 'data-component="unknown"').replace(
            'class="el-rule"', 'class="el-rule" style="color: navy"').replace(
            '<div data-slot="main">', '<div data-slot="main">Unmarked text')
        demo = demo.replace("</head>", '<link rel="stylesheet" href="other.css"></head>')
        (self.attempt("s01", "r02-a") / "other.css").write_text(".unused {}", encoding="utf-8")
        self.write_attempt("s01", "r02-a", demo, "p { font-family: Helvetica; font-size: 22px; color: #ccc; }\n")
        checks = self.cli("build", "s01/r02-a")["checks"]["library"]
        kinds = {entry["kind"] for entry in checks["items"]}
        self.assertTrue({"template", "component", "slot-content", "inline-style", "stylesheet", "literal-font",
                         "literal-font-size", "literal-color"} <= kinds)
        self.assertTrue(any("navy" in x["detail"] for x in checks["items"] if x["kind"] == "literal-color"))
        req = self.cli("lib", "request", "s01", "r02-a", "--reason", "Test one-off")["request"]
        self.assertEqual(self.meta("s01", "r02-a")["status"], "needs-ui")
        self.assertEqual(self.cli("status")["open_ui_requests"], 1)
        self.assertIn("Round in progress: yes", self.cli("lib", "prompt", "answer", req)["prompt"])
        self.cli("lib", "answer", req, "--action", "exception", "--note", "Approved test")
        self.assertEqual(self.meta("s01", "r02-a")["status"], "pending")
        self.assertEqual(self.cli("build", "s01/r02-a")["checks"]["library"]["status"], "info")
        self.assertEqual(self.cli("status")["open_ui_requests"], 0)
        self.assertNotIn("Compare the round", self.cli("lib", "prompt", "round-end", "s01")["prompt"])
        self.cli("config", "set", "ui_visual_review", "true")
        self.assertIn("Compare the round", self.cli("lib", "prompt", "round-end", "s01")["prompt"])
        self.cli("config", "set", "checks.library", "off")
        self.assertEqual(self.cli("build", "s01/r02-a")["checks"]["library"]["status"], "off")

    def test_sheets_feedback_and_target_patch_merge(self):
        sheets = self.cli("lib", "sheet")["sheets"]
        self.assertEqual(set(sheets), {"tpl01", "cmp01", "thm01", "elm01"})
        self.cli("lib", "check")
        self.cli("round", "new", "cmp01", "--slots", "1", expect=2)
        self.cli("round", "new", "cmp01", "--target", "C02", "--slots", "1")
        path = self.ws / "library/sheets/cmp01/attempts/r01-a"
        self.assertIn("Targets: C02", (path / "PROMPT.md").read_text(encoding="utf-8"))
        patch_dir = path / "lib-patch"
        (patch_dir / "patch.css").write_text("""
.c-objective { padding: calc(2 * var(--gap)); }
.c-objective p { color: var(--color-primary); }
@media (min-width: 1200px) { .c-objective h2 { color: var(--color-primary); } }
.c-heading { color: var(--color-accent); }
.c-objective + .c-heading { color: var(--color-accent); }
:is(.c-objective, .c-heading) { color: var(--color-accent); }
""", encoding="utf-8")
        examples = patch_dir / "examples"
        examples.mkdir()
        original = self.read("library/examples/C02-objective.html")
        (examples / "C02-objective.html").write_text(original.replace("Map the current workflow", "Review workflow"),
                                                     encoding="utf-8")
        built = self.cli("build", str(path))
        self.assertEqual(len(built["patch_skipped"]), 3)
        self.assertTrue(all("outside targets" in message for message in built["patch_skipped"]))
        self.assertIn("Review workflow", (path / "out/standalone.html").read_text(encoding="utf-8"))
        self.cli("lib", "apply", "cmp01", "r01-a", expect=2)
        self.cli("select", "cmp01", "r01-a")
        self.cli("feedback", "add", "cmp01", "r01-a", "Keep the new padding")
        data = self.cli("lib", "apply", "cmp01", "r01-a", expect=1)
        self.assertEqual(data["updated"], ["components.css", "examples/C02-objective.html"])
        merged = self.read("library/components.css")
        self.assertEqual(merged.count(".c-objective {"), 1)
        self.assertIn(".c-objective { padding: calc(2 * var(--gap)); }", merged)
        self.assertIn(".c-heading { display: grid;", merged)
        self.assertIn("@media (min-width: 1200px)", merged)
        self.assertEqual(self.cli("status", "cmp01")["open_feedback"][0]["text"], "Keep the new padding")
        self.cli("lib", "check")

    def test_sheet_pagination_preserves_other_base_drafts(self):
        library = self.ws / "library"
        path = library / "library.json"
        catalog = json.loads(path.read_text())
        for serial in range(3, 7):
            ident = "C%02d" % serial
            name = "row-%d" % serial
            file = "examples/%s-%s.html" % (ident, name)
            catalog["items"].append({"id": ident, "kind": "component", "name": name, "class": "c-" + name,
                                     "example": file})
            (library / file).write_text('<div class="c-%s" data-component="%s">Example</div>' % (name, name))
            with (library / "components.css").open("a", encoding="utf-8") as stream:
                stream.write(".c-%s { block-size: calc(22 * var(--gap)); }\n" % name)
        path.write_text(json.dumps(catalog), encoding="utf-8")
        pages = self.cli("lib", "sheet")["sheets"]
        self.assertIn("cmp02", pages)
        self.cli("lib", "check")
        untouched = self.ws / "library/sheets/cmp01/attempts/r00-a/out/build.json"
        mtime = untouched.stat().st_mtime_ns
        self.assertEqual(set(self.cli("lib", "sheet", "cmp02")["sheets"]), {"cmp02"})
        self.assertEqual(untouched.stat().st_mtime_ns, mtime)

    def test_check_reports_catalog_fonts_and_missing_sheets(self):
        catalog_path = self.ws / "library/library.json"
        catalog = json.loads(catalog_path.read_text())
        catalog["required_files"] = ["assets/logo.svg"]
        catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
        theme = self.ws / "library/themes/blue.css"
        theme.write_text(theme.read_text().replace("Helvetica Neue", "No Such Local Font ZYZ"), encoding="utf-8")
        errors = self.cli("lib", "check", expect=1)["errors"]
        self.assertTrue(any("No Such Local Font ZYZ" in e for e in errors))
        self.assertIn("missing required file: assets/logo.svg", errors)
        self.assertTrue(any("sheets do not match" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
