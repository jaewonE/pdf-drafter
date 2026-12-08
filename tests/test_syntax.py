"""Python 3.9 compatibility: no match, no tomllib, no runtime X | Y types, __future__ annotations."""
from __future__ import annotations

import ast
import sys
import unittest

from helpers import REPO

PY_FILES = sorted((REPO / "scripts").rglob("*.py")) + sorted((REPO / "tests").rglob("*.py"))


class Py39SyntaxTest(unittest.TestCase):
    def test_files_found(self) -> None:
        self.assertGreater(len(PY_FILES), 10)

    def test_parse_as_python39(self) -> None:
        for f in PY_FILES:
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
        local = {"drafter", "helpers", "__future__"}
        for f in sorted((REPO / "scripts").rglob("*.py")):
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


if __name__ == "__main__":
    unittest.main()
