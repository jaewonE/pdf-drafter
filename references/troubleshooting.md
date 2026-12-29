# Troubleshooting

Commands below: `drafter` = `python3 "<skill>/scripts/drafter.py"` (Windows: `py -3 "<skill>/scripts/drafter.py"`).

| Symptom | Cause | Fix |
|---|---|---|
| `No Chromium browser found` (exit 2) | No Chrome, Edge or Chromium where `doctor` looks | macOS: install Google Chrome or Microsoft Edge. Windows: Edge is normally preinstalled; reinstall it or install Chrome. Or set `PDF_DRAFTER_BROWSER` to the browser executable |
| `PDF_DRAFTER_BROWSER points to … which does not exist` | Wrong path in the variable | Fix or unset it |
| `cannot start the browser` / `did not open its DevTools port` | Security software or a policy blocks headless start; disk full in the cache folder | Rerun `drafter doctor` (it prints the browser's own message); free space in the cache folder (macOS `~/Library/Caches/pdf-drafter`, Windows `%LOCALAPPDATA%\pdf-drafter`); try another browser with `PDF_DRAFTER_BROWSER` |
| Worried about your own Chrome | — | Builds use a temporary profile in the cache folder, a random port on 127.0.0.1 and no window; the browser is closed after the command. Your windows, tabs and profile are not touched |
| `python3` opens an install dialog (macOS) | macOS `python3` comes with the Command Line Tools | `xcode-select --install`, or install Python ≥ 3.9 from python.org |
| `python3` opens the Microsoft Store (Windows) | Store alias, no Python installed | Install Python from python.org and run commands with `py -3` |
| Korean text garbled in the console (Windows) | Console code page | The tool prints UTF-8; use Windows Terminal or PowerShell 7, or run `chcp 65001` first |
| A printed command fails in Windows PowerShell | PowerShell needs `&` before a quoted program path | Prefix the command with `& `, or run it in Git Bash or cmd |
| Path too long (Windows) | Workspace folder deep inside other folders (260-character limit) | Move the workspace to a shorter path, or enable long paths in Windows |
| `drafter.json not found` | Command run outside a workspace | `cd` into the workspace, or run `init` |
| `format_version` mismatch | Workspace made by a newer skill version, or an unknown format | Update the skill; `drafter migrate` upgrades older formats (a backup is written first) |
| `render` failed: `render timed out after 30s` | Endless script, huge images, or a very slow machine | Remove the script or shrink images; `PDF_DRAFTER_RENDER_TIMEOUT=<seconds>` raises the per-page limit |
| `overflow` errors | Content larger than the page box | Reduce content or spacing; the error lists selectors and sizes |
| `external_requests` error | `http(s)://` URL in HTML/CSS, a runtime request, or a file outside the workspace (`outside-workspace`) | Download the asset into `assets/` or `shared/` and link it relatively |
| `type3_fonts` error | Bitmap glyphs (color emoji) or a Type 3 font without a text mapping, or a font that is not embedded | Draw symbols and emoji as inline SVG; use a local TrueType/OpenType font file |
| `type3_fonts` warning | The browser wrote a system font as Type 3 vector outlines (on macOS: Apple SD Gothic Neo, the default Korean font). The PDF looks right and text stays selectable | Put the font file in `library/fonts/` (or `shared/fonts/`) and use it with `@font-face`, or accept system fonts with `drafter config set checks.type3_fonts allow-outlines` (also in gallery ⚙ Settings) |
| `lib check` warns a font "may look different on another OS" | A theme font is installed on this computer but not a file in `library/fonts/` | Add the font file to `library/fonts/` so macOS and Windows render the same, or run `drafter config set checks.type3_fonts allow-outlines` to downgrade the warning to info |
| `lib wait` exits 3 (`UI request #… unanswered after …s`) | The UI agent has not answered within the timeout, or is not running | Check the UI agent (or restart it and register its new address with `roster set ui …`), then send `UI request #N` and wait again |
| `min_font_px` error | Text below the minimum | Enlarge, or ask the user to approve an exception |
| Low text contrast from a library | A known component or template and text color match the library report | The page shows info. Ask the UI agent to report the color pair for user review. For a page warning, check the local background and text color. |
| Korean word splits across lines | A line wraps between adjacent syllables | Use `word-break: keep-all` and check the available width. |
| Gray box around a shadow in the PDF | Blurred shadow or filter | Remove blur (warning `blur_effects`) |
| Text missing in the PDF | Font not loaded before capture | Use local fonts; avoid `font-display: swap` with remote fonts (remote fonts are blocked anyway) |
| Deck PDF is large | Large photos or screenshots in the drafts (`--compress` is lossless only) | Shrink images with `drafter image fit <in> --width <px> --out <out>` and rebuild |
| `deck build` warns "built with another engine" | Selected drafts built by pdf-drafter before 3.0 (WebKit) | Their old PDFs are used as is. Ask the user; `deck build --rebuild-engine` rebuilds them with the current browser (line breaks may change slightly) |
| `--quality` / `--dpi` ignored | Lossy compression was removed in 3.0 | Shrink images instead (see above) |
| `ref prep`: HEIC asks for conversion (Windows) | HEIC is converted only on macOS (`sips`) | Save the image as PNG or JPEG and add that file |
| `ref prep`: presentation conversion fails or times out | PowerPoint/Keynote waiting for a permission or sign-in dialog, or no converter | Open the app once and allow automation, or export the presentation to PDF and add the PDF |
| `ref prep`: reference PDF too large / took too long | Over 100 MB, or damaged | Give a smaller PDF or page images |
| Export shows "Downloaded by the browser" | No save dialog on this system, or it failed | The file is in the browser's download folder |
| Gallery buttons only copy text | Gallery opened as a file (read-only mode) | Paste the copied line to the agent, or run `serve --open` for live buttons |
| `round new` says the slot exists | Another session added attempts | It picks the next free slot automatically; check `status` |

## Shared libraries

- **`lib check` says library/… changed, missing or not in the release.** The read-only copy was edited. Restore it with `lib use <name> --release <rev>` (the release in `drafter.json`). A wanted change belongs in the original: run the command with `--workspace "<library folder>"`.
- **"this library is being edited by …".** Another session holds the edit mark (`.drafter/edit.json` in the library folder). Wait for its `lib release`. Use `--take-over` only after checking that session is gone.
- **`lib release`: "already exists with different content".** The library was changed after its rev was released. Run `lib snapshot --reason "…"` first (it starts a new rev), then `lib sheet`, `lib check`, `lib release`.
- **`lib update` refuses during a round.** The new release also changes or removes existing items. Ask the user; `--allow-changes` applies it.
- **"shared library … not found on this computer".** `lib use` and `lib update` need the library under `$PDF_DRAFTER_HOME/libraries/`. Building, `lib check`, gallery and export of a pinned project work without it.
- **A usage example was not recorded.** It needs a successful build with a `library_rev` that belongs to that library, and the library folder on this computer. The selection itself is never blocked.

## Missing packs or hidden slides

Run `pack source list` to check paths and counts. If a source moved, remove the old path and register the new one. Check `pack list` warnings for invalid entries, missing files and duplicate slugs. Only passing entries in version 2 catalogs are eligible. Existing pack references keep their own copies.

If `ref prep` reports hidden HTML sections, ask for a PDF or an ordered set of images. Use `ref add <images…> --name N --group` to keep the images together.
