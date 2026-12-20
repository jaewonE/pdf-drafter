"""pdf-drafter engine (Python 3.9+ standard library + bundled pypdf in _vendor/)."""
from __future__ import annotations

import os as _os
import sys as _sys

TOOL_VERSION = "4.0.0"
FORMAT_VERSION = 2  # what `init` creates
SHARED_FORMAT = 3  # pinned projects and library working folders (d4.0)

# The one place the bundled packages join sys.path: first, so another pypdf installed for the
# user's Python never mixes in. Only this process is affected.
VENDOR_DIR = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "_vendor")
if VENDOR_DIR not in _sys.path:
    _sys.path.insert(0, VENDOR_DIR)
