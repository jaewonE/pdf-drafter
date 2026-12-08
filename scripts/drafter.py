#!/usr/bin/env python3
"""pdf-drafter entry point: python3 <skill>/scripts/drafter.py <command> [args]  (--help for commands)."""
from __future__ import annotations

import os
import sys

if sys.version_info < (3, 9):
    sys.stderr.write("pdf-drafter needs Python 3.9 or later (found %s)\n" % sys.version.split()[0])
    sys.exit(2)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from drafter.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
