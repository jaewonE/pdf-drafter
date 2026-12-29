"""Template sheets fill the page with the template alone; the gallery names it."""
from __future__ import annotations

import json
import re
import shutil
import unittest

from helpers import REPO, WorkspaceCase, can_render
from drafter.gallery import build_data
from drafter.sheets import fragment_facts, template_page
from drafter.workspace import Workspace

PAGE = re.compile(r'<(\w+)([^>]*\bclass="[^"]*\bpage\b[^"]*"[^>]*)>')


class TemplatePageTests(unittest.TestCase):
    def one_page(self, text):
        out = template_page(text, "T07", "red")
        pages = PAGE.findall(out)
        self.assertEqual(len(pages), 1, out)
        self.assertEqual(out.count("data-theme="), 1)
        self.assertIn('data-theme="red"', pages[0][1])
        self.assertIn('data-sheet-item="T07"', pages[0][1])
        return out

    def test_page_root_with_and_without_theme(self):
        body = '\n  <p title="a &amp; b">x</p>\n</section>\n'
        for theme in ("", ' data-theme="navy"'):
            out = self.one_page('<!-- note -->\n<section class="page layout-a" data-template="a"%s style="--cols: 1fr 2fr">' % theme + body)
            self.assertTrue(out.startswith('<!-- note -->\n<section class="page layout-a" data-template="a"'))
            self.assertIn('style="--cols: 1fr 2fr"', out)
            self.assertTrue(out.endswith(body))

    def test_layout_root_becomes_the_page(self):
        out = self.one_page('<div class="layout-a" data-template="a"><img src="x.png"><p>one<p>two</div>\n')
        self.assertTrue(out.startswith('<div class="page layout-a" data-template="a"'))

    def test_other_fragments_get_a_page_around_them(self):
        for text in ("<h1>a</h1><p>b</p>", '<div data-template="a">x</div>tail', "plain"):
            out = self.one_page(text)
            self.assertTrue(out.startswith('<section class="page"'))
            self.assertIn(text, out)

    def test_attribute_values_stay_escaped(self):
        out = self.one_page('<section class="page" data-template="a" title="&quot;&lt;b&gt;">x</section>')
        self.assertIn('title="&quot;&lt;b&gt;"', out)


@unittest.skipUnless(can_render(), "requires a Chromium browser")
class TemplateSheetTests(WorkspaceCase):
    size = "a4"

    def setUp(self):
        super().setUp()
        library = self.ws / "library"
        shutil.copytree(REPO / "examples/minimal/library", library, dirs_exist_ok=True)
        # The demo frame is 16:9: use this workspace's page size.
        ws = Workspace.load(self.ws)
        self.width, self.height = ws.width, ws.height
        layouts = library / "layouts.css"
        css = layouts.read_text(encoding="utf-8").replace("1920px", "%dpx" % ws.width).replace("1080px", "%dpx" % ws.height)
        css += "\n.page.sheet { padding: 40px; }\n.layout-full { background: var(--color-primary); }\n"
        layouts.write_text(css, encoding="utf-8")
        (library / "themes/red.css").write_text(
            (library / "themes/blue.css").read_text(encoding="utf-8").replace('"blue"', '"red"'), encoding="utf-8")
        path = library / "library.json"
        catalog = json.loads(path.read_text(encoding="utf-8"))
        catalog["themes"]["red"] = {"file": "themes/red.css"}
        catalog["items"] += [
            {"id": "L02", "kind": "layout", "name": "full", "class": "layout-full"},
            {"id": "T02", "kind": "template", "name": "full", "layout": "L02", "slots": ["main"],
             "example": "examples/T02-full.html"}]
        path.write_text(json.dumps(catalog), encoding="utf-8")
        (library / "examples/T02-full.html").write_text(
            '<section class="page layout-full" data-template="full" data-theme="blue"><div data-slot="main">'
            '<article class="c-objective" data-component="objective"><b class="el-number">1</b>'
            '<div><h2>Full</h2><p>Text</p></div></article></div></section>\n', encoding="utf-8")
        self.cli("lib", "sheet")

    def sheet(self, sheet, attempt="r00-a"):
        return self.ws / "library/sheets" / sheet / "attempts" / attempt

    def sheet_html(self, *args):
        return (self.sheet(*args) / "index.html").read_text(encoding="utf-8")

    def gallery_items(self, sheet, attempt="r00-a"):
        data = build_data(Workspace.load(self.ws))
        page = next(p for p in data["sheets"] if p["id"] == sheet)
        return next(a for r in page["rounds"] for a in r["attempts"] if a["id"] == attempt)["sheet_items"]

    def test_sheet_matches_an_ordinary_page(self):
        for sheet, ident, name in (("tpl01", "T01", "agenda"), ("tpl02", "T02", "full")):
            html = self.sheet_html(sheet)
            body = html.split("<body>", 1)[1]
            self.assertNotIn("sheet-id", html)
            self.assertNotIn("zoom", html)
            self.assertNotIn(ident + " ·", body)
            self.assertNotIn("Templates", body)
            self.assertNotIn("sheet", fragment_facts(html).classes)
            self.assertEqual(fragment_facts(html).items, [ident])
            self.assertEqual(self.gallery_items(sheet), [{"id": ident, "name": name}])
            # The same example written as a page draft gives the same picture.
            page = re.sub(r"<script>.*?</script>", "", html, flags=re.S).replace(
                "../../../../library.css", "../../../../library/library.css")
            page = re.sub(r"<style>\s*</style>", "", page).replace(' data-sheet-item="%s"' % ident, "")
            attempt = "r01-a" if sheet == "tpl01" else "r02-a"
            self.cli("round", "new", "s01", "--slots", "1", "--no-resolve")
            self.write_attempt("s01", attempt, page)
            self.cli("build", "s01/" + attempt)
            self.assertEqual((self.sheet(sheet) / "out/page.png").read_bytes(),
                             (self.attempt("s01", attempt) / "out/page.png").read_bytes())
        # Other kinds keep the title and labels.
        self.assertIn('class="sheet-id">C01 · ', self.sheet_html("cmp01"))
        self.assertIn('class="page sheet"', self.sheet_html("cmp01"))
        self.cli("lib", "check")

    def test_sheet_page_box_warning(self):
        layouts = self.ws / "library/layouts.css"
        with layouts.open("a", encoding="utf-8") as css:
            css.write("\n.layout-full { height: auto; }\n")
        sheets = self.cli("lib", "sheet")["sheets"]
        self.assertEqual(sheets["cmp01"]["checks"]["single_page"]["status"], "pass")
        self.assertEqual(sheets["tpl02"]["checks"]["single_page"]["status"], "warn")
        warnings = self.cli("lib", "check")["warnings"]
        self.assertTrue(any("tpl02/r00-a" in w and "layouts.css" in w for w in warnings))

    def test_template_sheet_round(self):
        self.cli("round", "new", "tpl02", "--target", "T02", "--slots", "1", "--theme", "red", "--no-resolve")
        patch = self.sheet("tpl02", "r01-a") / "lib-patch"
        (patch / "patch.css").write_text('[data-template="full"] { padding: 0; }\n', encoding="utf-8")
        (patch / "examples").mkdir()
        # A draft may switch the example to the other form.
        (patch / "examples/T02-full.html").write_text(
            '<div class="layout-full" data-template="full"><div data-slot="main">Patched</div></div>\n', encoding="utf-8")
        built = self.cli("build", str(self.sheet("tpl02", "r01-a")))
        self.assertNotIn("patch_skipped", built)
        html = self.sheet_html("tpl02", "r01-a")
        self.assertIn('[data-template="full"] { padding: 0; }', html)
        self.assertIn('<div class="page layout-full" data-template="full" data-theme="red" data-sheet-item="T02">', html)
        self.assertEqual(self.gallery_items("tpl02", "r01-a"), [{"id": "T02", "name": "full"}])
        self.cli("select", "tpl02", "r01-a")
        self.assertEqual(self.cli("lib", "apply", "tpl02", "r01-a")["updated"], ["layouts.css", "examples/T02-full.html"])
        self.assertIn("Patched", self.sheet_html("tpl02"))
        self.cli("lib", "check")

    def test_removed_template_leaves_an_empty_sheet(self):
        self.cli("feedback", "add", "tpl02", "r00-a", "Keep this")
        path = self.ws / "library/library.json"
        catalog = json.loads(path.read_text(encoding="utf-8"))
        catalog["items"] = [i for i in catalog["items"] if i["id"] != "T02"]
        path.write_text(json.dumps(catalog), encoding="utf-8")
        built = self.cli("lib", "sheet")["sheets"]["tpl02"]
        self.assertTrue(built["ok"])
        self.assertEqual(self.gallery_items("tpl02"), [])
        self.assertEqual(self.cli("status", "tpl02")["open_feedback"][0]["text"], "Keep this")


if __name__ == "__main__":
    unittest.main()
