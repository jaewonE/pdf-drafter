from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

import helpers  # noqa: F401  (adds scripts/ to sys.path)
from drafter import render


class PruneTest(unittest.TestCase):
    def test_prunes_only_stale_other_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_env = os.environ.get("PDF_DRAFTER_CACHE")
            os.environ["PDF_DRAFTER_CACHE"] = tmp
            try:
                root = Path(tmp)
                for name in ("aaaaaaaaaaaa", "bbbbbbbbbbbb", "cccccccccccc"):
                    (root / name).mkdir()
                    (root / name / "drafter-render").write_text("x")
                (root / "not-a-hash").mkdir()
                old = time.time() - 40 * 86400
                for name in ("aaaaaaaaaaaa", "cccccccccccc"):
                    os.utime(str(root / name / "drafter-render"), (old, old))
                removed = render.prune_old_helpers(keep="cccccccccccc")
                self.assertEqual(removed, ["aaaaaaaaaaaa"])
                self.assertTrue((root / "bbbbbbbbbbbb").exists())   # recently used
                self.assertTrue((root / "cccccccccccc").exists())   # current
                self.assertTrue((root / "not-a-hash").exists())     # not ours
            finally:
                if old_env is None:
                    os.environ.pop("PDF_DRAFTER_CACHE", None)
                else:
                    os.environ["PDF_DRAFTER_CACHE"] = old_env


if __name__ == "__main__":
    unittest.main()
