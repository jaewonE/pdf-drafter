"""Python 3.9 compatibility: no match, no tomllib, no runtime X | Y types, __future__ annotations."""
from __future__ import annotations

import ast
import sys
import unittest

from helpers import REPO

VENDOR = REPO / "scripts" / "drafter" / "_vendor"
ALL_SCRIPTS = sorted((REPO / "scripts").rglob("*.py"))
OWN_SCRIPTS = [f for f in ALL_SCRIPTS if VENDOR not in f.parents]
PY_FILES = OWN_SCRIPTS + sorted((REPO / "tests").rglob("*.py"))


class Py39SyntaxTest(unittest.TestCase):
    def test_files_found(self) -> None:
        self.assertGreater(len(PY_FILES), 10)

    def test_parse_as_python39(self) -> None:
        for f in PY_FILES + [f for f in ALL_SCRIPTS if VENDOR in f.parents]:  # bundled pypdf too
            src = f.read_text(encoding="utf-8")
            try:
                ast.parse(src, filename=str(f), feature_version=(3, 9))
            except SyntaxError as e:
                self.fail("%s is not Python 3.9 syntax: %s" % (f, e))

    def test_no_forbidden_constructs(self) -> None:
        for f in PY_FILES:
            tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
            for node in ast.walk(tree):
                if type(node).__name__ in ("Match", "TryStar"):
                    self.fail("%s:%d uses %s" % (f, node.lineno, type(node).__name__))
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                else:
                    names = []
                for n in names:
                    if n.split(".")[0] in ("tomllib",):
                        self.fail("%s imports %s (3.11+)" % (f, n))
                # runtime union types: isinstance(x, A | B) / X | None outside annotations
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("isinstance", "issubclass"):
                    if len(node.args) == 2 and isinstance(node.args[1], ast.BinOp) and isinstance(node.args[1].op, ast.BitOr):
                        self.fail("%s:%d isinstance with X | Y" % (f, node.lineno))

    def test_future_annotations(self) -> None:
        for f in PY_FILES:
            tree = ast.parse(f.read_text(encoding="utf-8"))
            has = any(isinstance(n, ast.ImportFrom) and n.module == "__future__"
                      and any(a.name == "annotations" for a in n.names) for n in tree.body)
            self.assertTrue(has, "%s lacks `from __future__ import annotations`" % f)

    def test_no_third_party_imports(self) -> None:
        stdlib = set(getattr(sys, "stdlib_module_names", ())) or None
        local = {"drafter", "helpers", "__future__", "pypdf"}  # pypdf: bundled in scripts/drafter/_vendor
        for f in OWN_SCRIPTS:
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                mods = []
                if isinstance(node, ast.Import):
                    mods = [a.name.split(".")[0] for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    mods = [node.module.split(".")[0]]
                for m in mods:
                    if m in local:
                        continue
                    if stdlib is not None:
                        self.assertIn(m, stdlib, "%s imports non-stdlib module %s" % (f, m))


    def test_subprocess_text_has_encoding(self) -> None:
        """Text-mode subprocess calls decode as UTF-8 (Windows code pages would garble output)."""
        for f in OWN_SCRIPTS:
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and getattr(node.func, "attr", "") in ("run", "Popen", "check_output"):
                    kws = {k.arg for k in node.keywords}
                    if "text" in kws or "universal_newlines" in kws:
                        self.assertIn("encoding", kws, "%s:%d text=True without encoding" % (f, node.lineno))

    def test_vendor_imports_without_optional_packages(self) -> None:
        import subprocess
        code = ("import sys; sys.path.insert(0, %r); import pypdf; from pypdf import PdfReader, PdfWriter; "
                "print(pypdf.__version__)" % str(VENDOR))
        out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(out.stdout.startswith("6."), out.stdout)


if __name__ == "__main__":
    unittest.main()
