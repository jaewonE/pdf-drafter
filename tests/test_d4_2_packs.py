from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from helpers import WorkspaceCase, can_render, files_under, run
from drafter import packs, render


def hashes(root):
    return {name: hashlib.sha256((root / name).read_bytes()).digest() for name in files_under(root)}


class PackTests(WorkspaceCase):
    def setUp(self):
        super().setUp()
        self.home = self.tmp / "home"
        env = patch.dict(os.environ, PDF_DRAFTER_HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)
        self.root = self.tmp / "source"
        self.item = self.catalog(self.root)

    def catalog(self, root):
        folder = root / "design-packs/plain-grid"
        folder.mkdir(parents=True)
        for file in ("prompt.md", "tokens.json", "template.pptx", "build.py"):
            (folder / file).write_text("{}", encoding="utf-8")
        (folder / "meta.yaml").write_text("fonts:\n  - Sample\nother: test\n", encoding="utf-8")
        (root / "LICENSE").write_text("sample", encoding="utf-8")
        for name in ("a", "b", "c"):
            (root / (name + ".webp")).write_bytes(name.encode())
        item = {"slug": "plain-grid", "display_name": "Tea\nGrid\x1b", "family": "Paper",
                "track": "deck", "status": "pass", "summary": "Open space", "axes": {"color": "red"},
                "preview": "a.webp", "pages": [{"img": "b.webp", "imgs": ["b.webp", "a.webp"],
                                                "id": "one", "label": "Intro"}, {"img": "c.webp"}]}
        self.save(root, [item])
        return item

    def save(self, root, items):
        (root / "catalog.json").write_text(json.dumps({"version": 2, "packs": items}), encoding="utf-8")

    def register(self, root):
        code, data, out = run(self.tmp, "pack", "source", "add", str(root))
        self.assertEqual(code, 0, out)
        return data

    def test_registry_and_lookup(self):
        self.assertIn("pack source add", self.cli("pack", "list")["message"])
        self.assertFalse(self.home.exists())
        self.register(self.root)
        self.assertEqual(self.register(self.root)["sources"], [str(self.root)])
        self.assertEqual(self.cli("pack", "source", "list")["sources"][0]["count"], 1)
        self.assertEqual(self.cli("pack", "list", "--track", "web")["packs"], [])
        self.assertEqual(self.cli("pack", "list", "--text", "paper blue")["packs"], [])
        row = self.cli("pack", "list", "--text", "TEA paper red space")["packs"][0]
        self.assertEqual(row["display_name"], "Tea Grid")
        pack = self.cli("pack", "show", "plain-grid")["pack"]
        self.assertEqual(pack["fonts"], ["  - Sample"])
        self.assertEqual(pack["page_count"], 2)
        self.assertIsNone(pack["commit"])
        self.assertIn("plain-grid", self.cli("pack", "show", "plain", expect=2)["error"])
        shutil.rmtree(self.root)
        self.assertFalse(self.cli("pack", "source", "list")["sources"][0]["exists"])
        self.cli("pack", "source", "remove", str(self.root))
        self.assertEqual(self.cli("pack", "source", "list")["sources"], [])

    def test_errors_and_duplicates(self):
        bad = self.tmp / "bad"
        bad.mkdir()
        for data in ([], {"version": 1, "packs": []}, {"version": 2, "packs": {}}, None):
            (bad / "catalog.json").write_text(json.dumps(data))
            self.cli("pack", "source", "add", str(bad), expect=2)
        self.register(self.root)
        other = self.tmp / "other"
        self.catalog(other)
        self.register(other)
        self.assertIn("duplicate", self.cli("pack", "list")["warnings"][0])
        self.assertEqual(self.cli("pack", "show", "plain-grid")["pack"]["source"], str(self.root))
        (other / "catalog.json").write_text("{")
        self.assertEqual(len(self.cli("pack", "list")["packs"]), 1)
        items = [dict(self.item, status="needs_review"), dict(self.item, slug="Bad"),
                 dict(self.item, summary=""), dict(self.item, axes={}), dict(self.item, pages=[{}])]
        for path in ("../a.webp", str(self.root / "a.webp"), "missing.webp"):
            items.append(dict(self.item, pages=[{"img": path}]))
        try:
            (self.root / "link.webp").symlink_to(other / "a.webp")
        except OSError:
            pass
        else:
            items.append(dict(self.item, pages=[{"img": "link.webp"}]))
        self.save(self.root, items + [self.item])
        result = self.cli("pack", "list")
        self.assertEqual(len(result["warnings"]), len(items))
        self.assertEqual(len(result["packs"]), 1)
        (self.root / "design-packs/plain-grid/tokens.json").unlink()
        self.assertEqual(self.cli("pack", "list")["packs"], [])

    def test_snapshot(self):
        before = hashes(self.root)
        self.register(self.root)
        self.cli("ref", "add", "--pack", "plain-grid", "file", expect=2)
        self.cli("ref", "add", "--pack", "plain-grid", "--group", expect=2)
        self.cli("ref", "add", "--pack", "plain-grid")
        self.cli("ref", "add", "--pack", "plain-grid")
        self.assertEqual(self.cli("ref", "list")["references"][1]["name"], "plain-grid-2")
        folder = self.ws / "references/plain-grid/original.pack"
        self.assertEqual(files_under(folder), ["LICENSE", "meta.yaml", "pack.json", "pages/p01.webp",
                                               "pages/p02.webp", "pages/p03.webp", "prompt.md", "tokens.json"])
        self.assertEqual((folder / "pages/p01.webp").read_bytes(), b"b")
        self.assertEqual((folder / "pages/p02.webp").read_bytes(), b"a")
        self.assertEqual(hashes(self.root), before)
        self.assertIn("Tea Grid", self.cli("ref", "prompt", "plain-grid")["prompt"])
        (self.root / ".git").mkdir()
        with patch("drafter.packs.subprocess.run", side_effect=FileNotFoundError):
            self.assertIsNone(packs._commit(self.root))
        with patch("drafter.packs.subprocess.run") as git:
            git.return_value.returncode = 0
            git.return_value.stdout = b"a" * 40
            self.assertEqual(packs._commit(self.root), "a" * 40)

    @unittest.skipUnless(can_render(), "requires Chromium")
    def test_offline_prep(self):
        from test_d4_2_refs import png
        src = self.tmp / "source.png"
        for name, width in zip("abc", (64, 1400, 32)):
            png(src, width)
            render.image_fit(src, self.root / (name + ".webp"), width)
        self.register(self.root)
        self.cli("ref", "add", "--pack", "plain-grid")
        shutil.rmtree(self.root)
        self.cli("ref", "prep", "plain-grid")
        facts = json.loads(self.read("references/plain-grid/facts.json"))
        self.assertEqual([p["prepared_size_px"]["width"] for p in facts["pages"]], [1280, 64, 32])
        self.assertEqual(facts["overview"], "overview.png")
        self.assertIn('"pack"', self.read("_gallery/data.js"))
