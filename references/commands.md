# Commands

Run every command as `python3 "<skill>/scripts/drafter.py" <command> …` (Windows: `py -3 "<skill>/scripts/drafter.py" …`). Below, `drafter` stands for that. Commands the tool prints (prompts, gallery lines) use the exact interpreter: `"<python>" "<skill>/scripts/drafter.py" …`, with forward slashes and double quotes on every OS.

Global options, accepted anywhere: `--json` (machine-readable output) and `--workspace DIR` (use this workspace instead of searching upward from the current folder).

Exit codes: `0` ok, `1` checks failed or the deck is incomplete, `2` usage error or environment problem.

## Setup

| Command | Notes |
|---|---|
| `drafter doctor [--no-launch]` | Checks the OS (macOS 11+, Windows 10/11), Python ≥ 3.9, the render browser (Chrome → Edge → Chromium, or `PDF_DRAFTER_BROWSER`) with a headless start test (skipped with `--no-launch`), the bundled pypdf, and optional presentation converters (PowerPoint, Keynote, LibreOffice) and `sips` (macOS, HEIC). Prints the exact fix for anything missing. Cache folder: macOS `~/Library/Caches/pdf-drafter`, Windows `%LOCALAPPDATA%\pdf-drafter`, else `~/.cache/pdf-drafter` (`PDF_DRAFTER_CACHE` overrides); it only holds temporary browser profiles. |
| `drafter init [--size 16:9\|a4\|a4-landscape\|letter\|WxH] [--title T] [--lang en\|ko] [--dir DIR]` | Creates `drafter.json`, `state.json`, `shared/`, `rules/`, `pages/` and `.gitignore`. Refuses if a workspace already exists. |
| `drafter migrate` | Upgrades `format_version`, after a backup to `.migrate-backup/<stamp>/`. 1 → 2 (3.0): removes `checks.gradient_alpha`, `gradient_alpha` entries in `meta.json` → `exceptions` (those files are backed up too) and old compression options. Format 1 workspaces still work without it. |
| `drafter image fit <in> --width N --out <out> [--enlarge]` | Scales an image to N px wide in the render browser (PNG, JPEG, GIF, WebP, AVIF, BMP; HEIC/TIFF only on macOS, through `sips`). Never enlarges unless `--enlarge`. Output type follows the extension (`.png`, `.jpg`, `.webp`). |
| `drafter image crop <in> --rect x,y,w,h [--rect …] --out <out> [--out …] [--width N]` | Cuts rectangles (source pixels) into files; one `--out` per `--rect`, or a single name used as `<stem>-1.png`, `<stem>-2.png` … Exit 2 when a rectangle is outside the image. |

## Pages and rounds

| Command | Notes |
|---|---|
| `drafter page add <id> "<title>"` | `<id>` is a lowercase prefix plus two digits (`s01`). Creates `BRIEF.md` with an empty `## Round 1`, plus `refs/` and `attempts/`. An unknown prefix is added to `groups`, and the page is appended to deck `main` if that deck exists. |
| `drafter page list` | Pages with title, number of drafts, last round, selection. |
| `drafter agents [--slots N] [--json]` | Detects local agent CLIs on PATH (claude, codex, agy): version, login state (`ok` / `missing` / `unknown`), the model **families** each offers (no version numbers; `Claude Sonnet`, `GPT Sol`, `Gemini Neon`), and a suggested slot mix as labels (`Anthropic Claude Sonnet (claude), effort medium`). codex and agy families come from the CLI's model list; claude has none, so `Sonnet`, `Opus`, `Haiku` are static CLI aliases (`models_source: "static aliases"`; Sonnet is suggested first, then Opus). `--json` gives per family `{family, label, latest_version, latest_id, ids_by_effort}` (`latest_version` is null for claude). Runs only free, local status commands with a time limit; never prints tokens or account names. |
| `drafter agents resolve "<label>" [--json]` | Which CLI, model ID and effort a producer label means. Accepts labels and loose phrases (`sonnet`, `hydrogen medium`, `Codex high`, `GPT-6.1-Sol`, `Gemini 4 Hydrogen`). The CLI comes from `(cli)`, else the provider or brand word, else the family name. Without a version the family's latest one is used; with a version it is pinned. Effort defaults to medium; for agy it is part of the model ID (`effort_in_model: true`; if that level is not listed, the ID without a level, else the first variant, with a note). A provider without a family ("Codex high") means that CLI's first family, with a note. Prints one line, e.g. `claude  sonnet  effort medium  (Anthropic Claude Sonnet, latest)`; `--json` gives `{label, ok, cli, provider, family, version, model_id, model_name, effort, effort_in_model, pinned, note}`. Exit 2 with the reason when the CLI is not installed, the family or version does not exist, or the input is ambiguous; no other model is substituted. |
| `drafter defaults` · `drafter defaults [--clear] [--slots N] [--producer a="…" …]` | Shows or saves `round_defaults` (drafts per round and the producer of each slot letter). `--producer b=` removes slot b. |
| `drafter round new <page> [--slots N] [--producer a="…" …] [--parent ID] [--ref ID …] [--no-resolve]` | Starts the next round. Without `--slots`, `round_defaults.slots` is used; without either it exits 2 and asks you to get the setup from the user and save it with `defaults` (nothing is created). `--producer` overrides a slot for this round only. Producers are written to the brief's `### Slots` table (`label → model ID, effort`) and to `meta.assigned_producer`. Each is resolved as by `agents resolve` into `meta.resolved_producer`; the output has `resolved` per slot next to `producers`, and one text line per slot. A label that cannot be resolved does not stop the round: `ok: false` with the reason, and a warning line. `--no-resolve` skips the lookup (agy's model list takes a few seconds). Slots are allocated under a lock, so parallel sessions never collide. With `--parent`, the parent's `index.html`, `page.css` and `assets/` are copied into every slot. Writes pending `meta.json` and `PROMPT.md` per slot, and adds `### Slots` plus open feedback (verbatim, then marked applied) to `## Round N` in the brief. |
| `drafter round new <page> --round N --slots K` | Adds K slots to an existing round N. Feedback is not moved. |
| `drafter round new <page> --variant <name> --from <attempt>` (no `--slots`) | Creates `<attempt>-<name>` (for example `r07-a-full`) from a copy of `<attempt>`. |
| `drafter prompt <page> <attempt>` | Prints that slot's `PROMPT.md`. |

## Build

| Command | Notes |
|---|---|
| `drafter build <attempt folder \| page/attempt>` | Renders with a headless Chromium browser (Chrome, Edge or Chromium; temporary profile, no window, no network) into `out/page.pdf` (vector, px × 0.75 pt), `out/page.png` (W px, thumbnails) and `out/page@2x.png` (2W px, viewer, presentation and exports), both screenshots of the page. Runs the checks and writes `out/build.json`, which records `engine` (`chrome`/`edge`/`chromium`), `engine_version` and `os`. Sets `meta.status` to `done` or `failed` and refreshes the gallery data. |
| `drafter build --page <page>` · `--selected` · `--all` | Builds several attempts with one browser. Pages listed in `exclude` are skipped. |
| `--no-gallery` | Skips refreshing `_gallery/data.js`. |

Checks (see config.md to tune them):

| Check | Fails when |
|---|---|
| `meta` | `meta.json` does not match the schema |
| `render` | The browser or check script errors, or the per-page time limit is reached (30 s; `PDF_DRAFTER_RENDER_TIMEOUT` changes it) |
| `overflow` | An element is outside the page box, or the scroll size is larger than W×H |
| `single_page` | The page does not have exactly one `.page`, the PDF is not one page, or the PDF size is wrong |
| `min_font_px` | Visible text is below the minimum (SVG scaling is taken into account) |
| `type3_fonts` | A font is not embedded, or a Type 3 font has bitmap glyphs (color emoji) or no text mapping (ToUnicode). A Type 3 font with vector outlines and a text mapping is a **warning**: the browser could not embed a system font (on macOS, Apple SD Gothic Neo); it looks right but use a local font file, since system fonts differ between OSes |
| `external_requests` | An `http(s)`/`ws(s)` URL is found in HTML or CSS, a runtime request goes outside (every request is blocked and listed with its type), or a `file:` request leaves the workspace (`outside-workspace`) |
| `blur_effects` | Blurred `box-shadow`, `filter` or `backdrop-filter` is used (`warn` by default) |
| `text_layer` | The page shows text but the PDF has no extractable text |

Approved exceptions in `meta.json` → `exceptions` turn the matching items into warnings. `gradient_alpha` (a WebKit defect) was removed in 3.0; an old setting for it is ignored.

## Review

| Command | Notes |
|---|---|
| `drafter status [<page>]` | Rounds, attempts with status and check results, selection, open feedback. |
| `drafter select <page> <attempt> [--note "…"]` | Records the pick. The previous pick becomes `superseded`. |
| `drafter unselect <page>` | Removes the pick. It does not mark the attempt superseded. |
| `drafter feedback add <page> <attempt> "<text>"` | Adds a note. The next `round new` on that page moves it into the brief. |
| `drafter feedback list [--open] [--page P]` · `drafter feedback dismiss <id>` | Lists notes or dismisses one. |
| `drafter serve [--port 8765] [--open]` · `serve --status` · `serve --stop` | Live gallery on 127.0.0.1 (tries ports 8765–8784), prints the URL; `--open` opens the default browser. Runs until stopped, so start it in the background. If a server for this workspace is already running, it is reused: the URL is printed (and opened with `--open`) and the command exits 0. Several workspaces can run servers at the same time. `--status` prints the running URL (exit 1 if none); `--stop` stops it. Buttons call the same actions as `select`, `unselect`, `feedback`; Export (`POST /api/export`) opens a save dialog each time (macOS AppleScript, Windows PowerShell); where no dialog is available the browser downloads the file instead (`GET /api/export/<id>`, one time). `GET /api/ping` (no token) returns the workspace root. `--stop` calls `POST /api/shutdown` with the stop token from `.drafter/serve.json`. |
| `drafter gallery [--open]` | Regenerates the file version `_gallery/index.html`. Opened as a file it is read-only ("File mode · read-only" badge): Select, Unselect, Feedback and Export look disabled, explain themselves on hover, and copy a sentence for the agent on click. |

### Lines pasted from the gallery

In read-only mode the gallery buttons copy two lines: a short instruction, then the runnable command. When the user pastes one, run the command on line 2 (or the equivalent):

```
pdf-drafter: select p06 r07-a (note: keep this one)
cd "<root>" && "<python>" "<skill>/scripts/drafter.py" select p06 r07-a --note 'keep this one'
```

Other forms: `pdf-drafter: unselect p06`, `pdf-drafter: feedback p06 r07-a "…"`, `pdf-drafter: feedback dismiss f0001`. Export lines: `pdf-drafter: export pdf <deck>`, `pdf-drafter: export zip --selected`, `pdf-drafter: export zip --all`, each followed by the exact command.

## Settings

| Command | Notes |
|---|---|
| `drafter config get [key]` · `drafter config set <key> <value>` | Reads or writes a settable key (list in config.md). Values are validated; JSON values (`round_defaults`) are given as JSON. Same rules as the gallery's ⚙ Settings page. |

`GET /api/settings` returns `{ok, settings}`. `POST /api/settings` takes an object keyed by the settable names, such as `{"checks.library":"off"}`. Both use `X-Drafter-Token`.

## References

| Command | Notes |
|---|---|
| `drafter ref add <file…> [--name N]` | Copies each file to `references/<name>/original.<ext>` (name from the file name when omitted, kebab-case, unique). |
| `drafter ref prep [<name>]` | Images and HTML → `pages/*.png` + `facts.json`; PDFs → `facts.json` only (page count, sizes, embedded fonts; read in a separate process, 30 s and 100 MB limits), the agent reads the PDF itself; presentations → converted to `converted.pdf` (macOS: PowerPoint, Keynote, LibreOffice; Windows: PowerPoint, LibreOffice), then like a PDF (references.md §1). Other formats: prints that the agent analyzes them directly and exits 0. Presentations without a converter: exits 2 and asks for a PDF export (`.pptx` theme facts are still written). HEIC on Windows: exits 2 and asks for PNG/JPEG. |
| `drafter ref crop <name> <page> --rect x,y,w,h [--rect …]` | Crops regions of a prepared page image (pixel coordinates of that PNG) into `<page>-1.png`, `<page>-2.png`… |
| `drafter ref list` | References with format, pages, whether `facts.json` and `ANALYSIS.md` exist. |
| `drafter ref prompt <name>` | Prints the analysis prompt for that reference. |

## Library

| Command | Notes |
|---|---|
| `drafter lib init [--theme NAME]` | Creates `library/` (empty catalog, token contract with the standard names, one empty theme, `library.css`), sets `library.enabled`. `init` does this for new workspaces. |
| `drafter lib prompt init` · `answer <N>` · `apply <sheet> <attempt>` · `round-end <page>` | Prints the UI agent prompt for that task. |
| `drafter lib request <page> <attempt> --reason "…"` | Writes `library/requests/<NNNN>.md` with the attempt's library warnings and the reason; sets meta `status: needs-ui` and appends the number to `ui_requests`. Prints the number. |
| `drafter lib answer <N> --action use\|generalize\|define\|exception --note "…" [--items IDs]` | Appends the answer to the request file and a `UI_LOG.md` entry; `exception` also adds the attempt's warnings to `meta.exceptions` with the note; sets the attempt back to `pending`. |
| `drafter lib snapshot --reason "…"` | Copies the library (without `.history/` and `sheets/`) to `.history/<stamp>/` and sets a new `rev`. |
| `drafter lib sheet [<sheet>]` | Regenerates `library.css` and the catalog part of `LIBRARY.md`, assembles each sheet's base draft `r00-a` from `examples/`, and builds it. |
| `drafter lib check` | Exit 1 when: an item's class is missing from the CSS or a CSS item class is not in `library.json`; an item lacks its example; a theme misses a token of the contract; a theme font is neither in `library/fonts/` nor installed (the browser renders a probe and reports the font it really used); a template's layout or slots do not exist; a sheet build fails. Warns when a theme font is installed but not a file in `library/fonts/` (it may look different on another OS). |
| `drafter lib apply <sheet> <attempt>` | Snapshots, merges the attempt's `lib-patch/` (rules for the target items' selectors replaced in their CSS files, example fragments replaced), sets a new rev, rebuilds sheets, runs the check. Lists conflicts instead of guessing. |
| `drafter lib log [--since-last]` | Prints `UI_LOG.md`, or only the entries after the orchestrator's cursor (`.drafter/cursor-ui-log`), then moves the cursor. |
| `drafter theme add <name> [--from <theme>]` · `theme list` · `theme default <name>` | Adds a theme (a copy of `--from`, or a skeleton with every token), lists themes, sets the default theme. Themes are never edited by `theme add` once created and are never deleted by the tool. |

`round new` options with a library: `--theme NAME` (this round; default `library.default_theme`, recorded in meta and in the brief), `--target ID` (sheet rounds: items the slots may change; repeatable; required for sheets other than base drafts). `round new <page> --variant <name> --from <attempt> --theme NAME` makes a copy that only switches `data-theme`.

`status --library` lists selected attempts whose `library_rev` differs from the current rev. `build` also writes `out/standalone.html` and records `meta.library_rev`; with a library it runs the `library` check (warnings only).

## In-place edits (only when the user explicitly asks)

| Command | Notes |
|---|---|
| `drafter inplace <page> <attempt> --reason "<user's words>"` | Copies the whole attempt folder to `attempts/.history/<attempt>/<stamp>/` and records it in `state.json`. Edit and rebuild afterwards. Snapshots never appear in the gallery. |
| `drafter history <page> <attempt> [--restore <stamp>]` | Lists snapshots, or restores one after first snapshotting the current state. |

## Delivery

| Command | Notes |
|---|---|
| `drafter deck build [<name>] [--compress] [--rebuild-engine] [--copy-to DIR] [--allow-unselected]` | Merges the selected attempts in deck order into `decks/<name>/<output>` (bundled pypdf; title and producer in the PDF metadata). A selected attempt that is stale or missing its PDF is rebuilt first, except one built with another engine (WebKit, before 3.0): its PDF is used as is and listed (`other_engine`, warning); `--rebuild-engine` rebuilds those too. `--compress` is lossless (compressed streams, duplicate objects merged); `--quality`/`--dpi` are ignored since 3.0 with a note. The previous file goes to `decks/<name>/archive/`. Exits 1 and lists the pages with no selection, unless `--allow-unselected` is given (the latest attempt is used and reported). `deck.json` records the page→attempt map. |
| `drafter deck list` | Decks with page order and selection coverage. |
| `drafter export pdf [--deck NAME] --out FILE.pdf` | Runs `deck build NAME` and copies the result to FILE (`.pdf` added if missing). Exits 1 with `missing` pages when a page has no selection. |
| `drafter export zip [--deck NAME] --out FILE.zip` | Selected drafts of the deck as 2x PNG, `01_<page>-<attempt>.png` in deck order. Pages without a selection are skipped with a warning. |
| `drafter export zip --all --out FILE.zip` | Every successfully built attempt as 2x PNG, `<page>/<attempt>.png`. Failed, pending, excluded and `.history` drafts are left out. |
| `drafter export png <page/attempt \| --selected> --out DIR` | Copies the 2x PNGs, named `<page>_<attempt>.png`. |
| `drafter export html <page/attempt \| --selected> --out DIR` | Writes one self-contained HTML file per attempt, with CSS, fonts and images inlined as data URIs. |
