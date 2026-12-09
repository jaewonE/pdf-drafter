"""Child process for untrusted reference PDFs: python -I pdf_worker.py FILE -> one JSON line.

Run by pdf.reference_facts() with a timeout, so a damaged or hostile PDF cannot hang or crash
the main command. Imports only the bundled pypdf.
"""
from __future__ import annotations

import json
import logging
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_vendor"))
logging.getLogger("pypdf").setLevel(logging.CRITICAL)


def main(path):
    from pypdf import PdfReader
    reader = PdfReader(path)
    sizes, fonts = [], set()

    def walk(res, depth):
        if res is None or depth > 8:
            return
        res = res.get_object()
        fd = res.get("/Font")
        if fd is not None:
            for ref in fd.get_object().values():
                f = ref.get_object()
                desc_src = f
                if f.get("/Subtype") == "/Type0" and f.get("/DescendantFonts"):
                    desc_src = f["/DescendantFonts"].get_object()[0].get_object()
                desc = desc_src.get("/FontDescriptor")
                desc = desc.get_object() if desc is not None else None
                if desc is not None and any(k in desc for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                    name = str(f.get("/BaseFont", "")).lstrip("/")
                    if name:
                        fonts.add(name)
        xo = res.get("/XObject")
        if xo is not None:
            for ref in xo.get_object().values():
                x = ref.get_object()
                if x.get("/Subtype") == "/Form" and x.get("/Resources") is not None:
                    walk(x["/Resources"], depth + 1)

    for page in reader.pages:
        box = page.mediabox
        sizes.append([round(float(box.width), 2), round(float(box.height), 2)])
        try:
            walk(page.get("/Resources"), 0)
        except Exception:
            pass
    return {"ok": True, "pages": len(sizes), "page_sizes_pt": sizes, "fonts": sorted(fonts)}


if __name__ == "__main__":
    try:
        out = main(sys.argv[1])
    except Exception as exc:  # report, never hang
        out = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
    sys.stdout.write(json.dumps(out) + "\n")
