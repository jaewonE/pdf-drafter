from __future__ import annotations

import json
import struct
import unittest
import zlib

from helpers import WorkspaceCase, can_render
from drafter import ref_inputs


def png(path, width=20):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    header = struct.pack(">IIBBBBB", width, 10, 8, 2, 0, 0, 0)
    pixels = zlib.compress(bytes(1 + width * 3) * 10)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b""))


class ReferenceTests(WorkspaceCase):
    def test_invalid_group(self):
        src = self.tmp / "a.png"
        png(src)
        other = self.tmp / "b.pdf"
        other.touch()
        self.cli("ref", "add", str(src), "--group", expect=2)
        self.cli("ref", "add", str(src), str(other), "--group", "--name", "images", expect=2)
        self.assertEqual(self.cli("ref", "list")["references"], [])
        self.cli("image", "sheet", *([str(src)] * 41), "--out", "sheet.png", expect=2)

    def test_prompt_without_pack(self):
        src = self.tmp / "a.png"
        png(src)
        self.cli("ref", "add", str(src))
        prompt = self.cli("ref", "prompt", "a")["prompt"]
        self.assertNotIn("{{", prompt)
        self.assertIn("references.md (format and rules of ANALYSIS.md).\n\n1.", prompt)
        self.assertNotIn("This reference is a style pack", prompt)

    @unittest.skipUnless(can_render(), "requires Chromium")
    def test_group_and_sheet(self):
        inputs = []
        for name, width in zip(("z.PNG", "a.png", "b.png"), (20, 10, 30)):
            src = self.tmp / name
            png(src, width)
            inputs.append(str(src))
        for count in (3, 2):
            self.cli("ref", "add", *inputs[:count], "--group", "--name", "sample")
        self.cli("ref", "prep")
        facts = json.loads(self.read("references/sample/facts.json"))
        self.assertEqual(facts["format"], "image")
        self.assertEqual([item["source_name"] for item in facts["images"]], ["z.PNG", "a.png", "b.png"])
        self.assertEqual([item["size_px"]["width"] for item in facts["images"]], [20, 10, 30])
        self.assertTrue((self.ws / "references/sample/original.images/001.PNG").is_file())
        self.assertTrue((self.ws / "references/sample/overview.png").is_file())
        self.assertNotIn("overview", self.read("references/sample-2/facts.json"))
        self.assertFalse((self.ws / "references/sample-2/overview.png").exists())
        self.cli("image", "sheet", *inputs, "--out", "sheet.png", "--width", "400", "--columns", "2")
        self.assertEqual(ref_inputs.image_size(self.ws / "sheet.png"), (400, 364))

    @unittest.skipUnless(can_render(), "requires Chromium")
    def test_visibility_and_overview(self):
        src = self.tmp / "scene.html"
        src.write_text("""<style>section,div{height:30px;width:100px}</style>
            <section><section></section></section><section hidden></section>
            <section style="visibility:hidden"></section><section style="width:0"></section>
            <div style="opacity:0"><section></section></div>""")
        self.cli("ref", "add", str(src))
        messages = self.cli("ref", "prep", "scene")["messages"]
        self.assertIn("1 of 5 sections visible", messages[-1])
        facts = json.loads(self.read("references/scene/facts.json"))
        self.assertEqual(facts["sections"], {"total": 5, "visible": 1})
        self.assertEqual(len(facts["page_sizes_px"]), 3)
        self.assertEqual(facts["overview"], "overview.png")
        src.write_text('<div style="height:10px" class="slide"></div>' * 2)
        self.cli("ref", "add", str(src))
        self.assertEqual(len(self.cli("ref", "prep", "scene-2")["messages"]), 1)
        facts = json.loads(self.read("references/scene-2/facts.json"))
        self.assertEqual(facts["sections"], {"total": 2, "visible": 2})
        self.assertEqual(len(facts["page_sizes_px"]), 1)
