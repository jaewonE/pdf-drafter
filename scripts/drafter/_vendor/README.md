# Bundled third-party packages

Imported only by pdf-drafter's own process (`scripts/drafter/__init__.py` puts this folder first on
`sys.path`). Not modified.

| Package | Version | License | Source |
|---|---|---|---|
| pypdf | 6.21.4 | BSD-3-Clause (`pypdf/LICENSE`) | https://pypi.org/project/pypdf/6.21.4/ (wheel `pypdf-6.21.4-py3-none-any.whl`) |
| typing_extensions | 4.16.0 | PSF-2.0 (`typing_extensions.LICENSE`) | https://pypi.org/project/typing-extensions/4.16.0/ (needed by pypdf on Python < 3.11) |

pypdf 7.x needs Python 3.10+, so 6.x is the newest line that runs on macOS's Python 3.9.
Optional pypdf extras (cryptography, Pillow, fonttools, brotli) are not bundled and not needed.
