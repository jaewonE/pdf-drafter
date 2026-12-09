"""Bundled pypdf: inspect, merge, lossless compress, untrusted reference PDFs (DESIGN §14.2, §14.4)."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401  (adds scripts/ to sys.path)
from drafter import pdf
from drafter.util import DrafterError

EXAMPLE = helpers.REPO / "examples" / "minimal" / "decks" / "main" / "deck.pdf"


def blank_pdf(path: Path, pages: int = 1, w: float = 1440, h: float = 810) -> None:
    from pypdf import PdfWriter
    wr = PdfWriter()
    for _ in range(pages):
        wr.add_blank_page(width=w, height=h)
    with open(str(path), "wb") as f:
        wr.write(f)


class PdfTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="drafter-pdf-"))

    def tearDown(self) -> None:
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_inspect_example(self):
        info = pdf.inspect(EXAMPLE)
        self.assertTrue(info["ok"])
        self.assertEqual(info["size_pt"], [1440, 810])
        self.assertGreater(info["text_chars"], 0)
        self.assertTrue(all(f["embedded"] for f in info["fonts"]))

    def test_broken(self):
        bad = self.tmp / "bad.pdf"
        bad.write_bytes(b"not a pdf")
        info = pdf.inspect(bad)
        self.assertFalse(info["ok"])
        self.assertIn("cannot open PDF", info["error"])

    def test_merge_and_compress(self):
        a, b = self.tmp / "a.pdf", self.tmp / "b.pdf"
        blank_pdf(a, 1)
        blank_pdf(b, 2, 595, 842)
        out = self.tmp / "m.pdf"
        info = pdf.merge(out, [a, b, EXAMPLE], title="제목")
        self.assertTrue(info["ok"], info)
        self.assertEqual(info["pages"], 3 + pdf.inspect(EXAMPLE)["pages"])
        self.assertEqual(info["page_sizes_pt"][1], [595, 842])
        from pypdf import PdfReader
        meta = PdfReader(str(out)).metadata
        self.assertEqual(meta.title, "제목")
        self.assertIn("pdf-drafter", meta.producer)
        c = pdf.compress(out, self.tmp / "c.pdf")
        self.assertTrue(c["ok"] and c["lossless"])
        self.assertEqual(c["pages"], info["pages"])
        self.assertLessEqual(c["bytes"], c["input_bytes"])
        self.assertEqual(pdf.merge(self.tmp / "x.pdf", [self.tmp / "missing.pdf"])["ok"], False)

    def test_reference_facts_limits(self):
        good = self.tmp / "g.pdf"
        blank_pdf(good, 2, 595, 842)
        facts = pdf.reference_facts(good)
        self.assertEqual(facts["pages"], 2)
        self.assertEqual(facts["page_sizes_pt"], [[595.0, 842.0], [595.0, 842.0]])
        bad = self.tmp / "bad.pdf"
        bad.write_bytes(b"%PDF-1.4 garbage")
        with self.assertRaisesRegex(DrafterError, "cannot read reference PDF"):
            pdf.reference_facts(bad)
        with self.assertRaisesRegex(DrafterError, "limit is 0 MB"):
            pdf.reference_facts(good, max_bytes=10)
        with self.assertRaisesRegex(DrafterError, "longer than"):
            pdf.reference_facts(good, timeout=0.001)


if __name__ == "__main__":
    unittest.main()
