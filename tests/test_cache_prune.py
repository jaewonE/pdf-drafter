from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

import helpers  # noqa: F401  (adds scripts/ to sys.path)
from drafter import render


class PruneTest(unittest.TestCase):
    def test_prunes_stale_helpers_and_profiles(self):
        """Old Swift helper builds (pdf-drafter < 3.0) unused for 30 days and temporary browser
        profiles older than a day are removed; anything else stays."""
        with tempfile.TemporaryDirectory() as tmp:
            old_env = os.environ.get("PDF_DRAFTER_CACHE")
            os.environ["PDF_DRAFTER_CACHE"] = tmp
            try:
                root = Path(tmp)
                for name in ("aaaaaaaaaaaa", "bbbbbbbbbbbb", "cccccccccccc"):
                    (root / name).mkdir()
                    (root / name / "drafter-render").write_text("x")
                (root / "not-a-hash").mkdir()
                (root / "profile-old").mkdir()
                (root / "profile-new").mkdir()
                old = time.time() - 40 * 86400
                for name in ("aaaaaaaaaaaa", "cccccccccccc"):
                    os.utime(str(root / name / "drafter-render"), (old, old))
                os.utime(str(root / "profile-old"), (time.time() - 2 * 86400,) * 2)
                removed = sorted(render.prune_cache())
                self.assertEqual(removed, ["aaaaaaaaaaaa", "cccccccccccc", "profile-old"])
                self.assertTrue((root / "bbbbbbbbbbbb").exists())   # recently used
                self.assertTrue((root / "profile-new").exists())    # may belong to a running build
                self.assertTrue((root / "not-a-hash").exists())     # not ours
            finally:
                if old_env is None:
                    os.environ.pop("PDF_DRAFTER_CACHE", None)
                else:
                    os.environ["PDF_DRAFTER_CACHE"] = old_env


if __name__ == "__main__":
    unittest.main()
