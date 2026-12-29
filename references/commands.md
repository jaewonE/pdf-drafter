# Commands

Run every command as `python3 "<skill>/scripts/drafter.py" <command> …` (Windows: `py -3 "<skill>/scripts/drafter.py" …`). Below, `drafter` stands for that. Commands the tool prints (prompts, gallery lines) use the exact interpreter: `"<python>" "<skill>/scripts/drafter.py" …`, with forward slashes and double quotes on every OS.

Global options, accepted anywhere: `--json` (machine-readable output) and `--workspace DIR` (use this workspace instead of searching upward from the current folder).

Exit codes: `0` ok, `1` checks failed or the deck is incomplete, `2` usage error or environment problem, `3` wait timed out (`lib wait`).

## Setup

| Command | Notes |
|---|---|
| `drafter doctor [--no-launch]` | Checks the OS (macOS 11+, Windows 10/11), Python ≥ 3.9, the render browser (Chrome → Edge → Chromium, or `PDF_DRAFTER_BROWSER`) with a headless start test (skipped with `--no-launch`), the bundled pypdf, and optional presentation converters (PowerPoint, Keynote, LibreOffice) and `sips` (macOS, HEIC). Prints the exact fix for anything missing. Cache folder: macOS `~/Library/Caches/pdf-drafter`, Windows `%LOCALAPPDATA%\pdf-drafter`, else `~/.cache/pdf-drafter` (`PDF_DRAFTER_CACHE` overrides); it only holds temporary browser profiles. |
| `drafter init [--size 16:9\|a4\|a4-landscape\|letter\|WxH] [--title T] [--lang en\|ko] [--dir DIR]` | Creates `drafter.json`, `state.json`, `shared/`, `rules/`, `pages/` and `.gitignore`. Refuses if a workspace already exists. |
| `drafter migrate` | Upgrades `format_version`, after a backup to `.migrate-backup/<stamp>/`. 1 → 2 (3.0): removes `checks.gradient_alpha`, `gradient_alpha` entries in `meta.json` → `exceptions` (those files are backed up too) and old compression options. Format 1 workspaces still work without it. |
| `drafter image sheet <image…> --out <file> [--columns 4] [--width 1920]` | Arranges up to 40 images in input order with filename stems below each image. Keeps proportions and never enlarges. |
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
| `drafter round new <page> [--slots N] [--producer a="…" …] [--direction a="…" …] [--parent ID] [--ref ID …] [--no-resolve]` | Starts the next round. Without `--slots`, `round_defaults.slots` is used; without either it exits 2 and asks you to get the setup from the user and save it with `defaults` (nothing is created). `--producer` overrides a slot for this round only. Producers are written to the brief's `### Slots` table (`label → model ID, effort`) and to `meta.assigned_producer`. Each is resolved as by `agents resolve` into `meta.resolved_producer`; the output has `resolved` per slot next to `producers`, and one text line per slot. A label that cannot be resolved does not stop the round: `ok: false` with the reason, and a warning line. `--no-resolve` skips the lookup (agy's model list takes a few seconds). `--direction` (repeatable, not saved to defaults, cannot combine with `--variant`) writes each slot's direction into the brief's `### Slots` table (and `directions` in `--json`); exits 2 without creating anything if a slot is not among the new slots being created, or if a slot is invalid, duplicated or empty; existing non-empty directions in a pre-written table are kept with a note. Slots are allocated under a lock, so parallel sessions never collide. With `--parent`, the parent's `index.html`, `page.css` and `assets/` are copied into every slot. Writes pending `meta.json` and `PROMPT.md` per slot, and adds `### Slots` plus open feedback (verbatim, then marked applied) to `## Round N` in the brief. |
| `drafter round new <page> --round N --slots K` | Adds K slots to an existing round N. Feedback is not moved. |
| `drafter round new <page> --variant <name> --from <attempt>` (no `--slots`) | Creates `<attempt>-<name>` (for example `r07-a-full`) from a copy of `<attempt>`. |
| `drafter prompt <page> <attempt>` | Prints that slot's prompt, rendered with the current roster (does not overwrite an existing `PROMPT.md`). |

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
| `single_page` | The page does not have exactly one `.page`, the PDF is not one page, or the PDF size is wrong. **Warning** when the `.page` box does not start at the top left corner or is not W×H: the page base rules at the top of `library/layouts.css` (or `shared/`) are missing or overridden |
| `min_font_px` | Visible text is below the minimum (SVG scaling is taken into account) |
| `contrast` | Text contrast is below 4.5:1, or 3:1 for large text. Base sheets and known library colors are info. |
| `word_break` | A Korean word wraps between adjacent syllables in one text node. |
| `type3_fonts` | A font is not embedded, or a Type 3 font has bitmap glyphs (color emoji) or no text mapping (ToUnicode). A Type 3 font with vector outlines and a text mapping is a **warning** when `checks.type3_fonts` is `true` (the browser could not embed a system font, such as Apple SD Gothic Neo on macOS); set `checks.type3_fonts` to `"allow-outlines"` to pass vector outlines as info while still failing bitmap/unmapped/non-embedded fonts |
| `external_requests` | An `http(s)`/`ws(s)` URL is found in HTML or CSS, a runtime request goes outside (every request is blocked and listed with its type), or a `file:` request leaves the workspace (`outside-workspace`) |
| `blur_effects` | Blurred `box-shadow`, `filter` or `backdrop-filter` is used (`warn` by default) |
| `text_layer` | The page shows text but the PDF has no extractable text |

Both text checks default to `"warn"`. Set them in `drafter.json`. Matching exceptions are info for these two checks.

Approved exceptions in `meta.json` → `exceptions` turn the matching items into warnings. `gradient_alpha` (a WebKit defect) was removed in 3.0; an old setting for it is ignored.

## Review

| Command | Notes |
|---|---|
| `drafter status [<page>]` | Rounds, attempts with status and check results, selection, open feedback, and any selected pages built with an older library (`library_outdated`). For a page (`status <page>`, not sheets) whose latest round (≥ 1) has at least 2 non-variant slots and any `pending`/`needs-ui` attempt, notes slots with an empty direction in `BRIEF.md` (`missing_directions` in `--json`). |
| `drafter select <page> <attempt> [--note "…"]` | Records the pick. The previous pick becomes `superseded`. Notes if the picked attempt was built with an older library (`library_outdated`). |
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
| `drafter pack source add <folder>` · `pack source list` · `pack source remove <folder>` | Registers a local version 2 catalog, reports availability and usable counts, or removes the registration. No workspace needed. |
| `drafter pack list [--track ppt\|deck\|web] [--text "…"] [--json]` | Lists passing packs. All search words must match across name, summary, axes or family, ignoring case. |
| `drafter pack show <slug> [--json]` | Shows the pack, font lines, source commit when available, preview and page paths. |
| `drafter ref add --pack <slug> [--name N]` | Copies style data, page images and any license into `original.pack/`. Defaults to the slug. |
| `drafter ref add <images…> --name N --group` | Copies images in order into one `original.images/` reference. |
| `drafter ref add <file…> [--name N]` | Copies each file to `references/<name>/original.<ext>` (name from the file name when omitted, kebab-case, unique). |
| `drafter ref prep [<name>]` | Packs (up to 1280 px wide), grouped images, images and HTML → `pages/*.png` + `facts.json`; Three or more prepared pages also get `overview.png`. Hidden HTML sections trigger a warning. PDFs → `facts.json` only (page count, sizes, embedded fonts; read in a separate process, 30 s and 100 MB limits), the agent reads the PDF itself; presentations → converted to `converted.pdf` (macOS: PowerPoint, Keynote, LibreOffice; Windows: PowerPoint, LibreOffice), then like a PDF (references.md §1). Other formats: prints that the agent analyzes them directly and exits 0. Presentations without a converter: exits 2 and asks for a PDF export (`.pptx` theme facts are still written). HEIC on Windows: exits 2 and asks for PNG/JPEG. |
| `drafter ref crop <name> <page> --rect x,y,w,h [--rect …]` · `ref crop <name> <page> --grid CxR [--inset PX]` | Crops regions of a prepared page image (pixel coordinates of that PNG) into `<page>-1.png`, `<page>-2.png`… With `--grid CxR`, divides the page evenly into C columns × R rows (top-left, row-major); `--inset` trims PX pixels from each edge of every cell. `--rect` and `--grid` cannot be combined. |
| `drafter ref list` | References with format, pages, whether `facts.json` and `ANALYSIS.md` exist. |
| `drafter ref prompt <name>` | Prints the analysis prompt for that reference. |

## Library

| Command | Notes |
|---|---|
| `drafter lib list` | Shared libraries on this computer (`$PDF_DRAFTER_HOME/libraries/`, default `~/.pdf-drafter`): name, page size, latest release, number of releases, themes, items per kind, and `EDITING by …` when marked. Creates nothing. `no shared libraries` when there are none; a broken folder is a warning, not a failure. |
| `drafter lib create <name> --size … [--title T] [--lang en\|ko] [--theme NAME]` | New shared library working folder (`kind: library`, empty catalog; first theme is named like the library unless `--theme`). Exit 2 if the name exists. |
| `drafter lib adopt <name> [--from <project>]` | Copies a project's local `library/` (sheets, `.history`, `UI_LOG.md` included; `requests/` and `*PROMPT.md` left out), `references/` and settings into a new shared library, then checks it and makes the first release. The library is titled with its own name, not the project's title. The project is not changed. A failing check keeps the library and exits 1. Refuses projects that already use a shared library, and catalogs whose `required_files` are outside `library/`. |
| `drafter lib release [--note "…"] [--by WHO] [--take-over]` | Library folder only. Runs `lib check` (exit 1 on failure), then includes `contrast.json` when available and writes `releases/<rev>/` (library files, `previews/`, `release.json` with file hashes, previews, `previous`, snapshot `reasons`). Same rev with the same content: nothing to do; same rev with other content: exit 1, run `lib snapshot` first. Clears the edit mark. |
| `drafter lib use <name> [--release R]` | Project only. Pins a verified copy of a release as `library/`, sets `format_version` 3, `library.source` and `library.default_theme`. A local `library/` is *renamed* to `.drafter/library-backup/<time>/`; its `requests/` and `UI_LOG.md` are copied to `ui-requests/`. Refuses a different page size. Warns about selected pages that use themes, templates or components the new library lacks; pages are not rebuilt. A failure restores the previous state. |
| `drafter lib update [--to R] [--allow-changes]` | Pinned project only. Moves to the latest (or given, possibly earlier) release. Prints added, changed and removed items and themes, the notes and reasons of the releases in between, and selected pages whose library revision now differs. Refused (exit 1) while a round is running unless the release only adds (ignoring `contrast.json`); `--allow-changes` overrides. A hand-edited old copy is kept in `.drafter/library-backup/`. Nothing is rebuilt. |
| `drafter lib usage [--item ID\|name] [--project TEXT] [--json]` | Usage examples of the library (from the library folder, or the pinned library from a project), newest first. `--item` takes a component or template ID or name. |
| `drafter lib usage add <page>… \| --selected` | Project only: records already selected pages. `drafter lib usage remove <number>` deletes one example (its number is never reused). |
| `drafter lib init [--theme NAME]` | Creates `library/` (empty catalog, token contract with the standard names, one empty theme, `library.css`), sets `library.enabled`. `init` does this for new workspaces. |
| `drafter lib prompt session\|init\|answer <N>\|apply <sheet> <attempt>\|round-end [--with-common] [--out FILE]` | Prints the UI agent prompt for that task. `session` always includes `ui-common.md` + `ui-session.md` (with roster contact hints). Other tasks omit `ui-common.md` unless `--with-common` is passed (for a resident UI agent). `round-end` takes no page argument (a legacy page arg is ignored with a note) and prints `nothing to do: …` (`nothing_to_do: true` in `--json`) when no requests, Deferred items or rev changes occurred since `lib round-closed`. `--out` writes to a file and exits 2 if the path is inside `library/`. |
| `drafter lib request <page> <attempt> --reason "…" [--reply-to ADDR]` | Writes `library/requests/<NNNN>.md` with the attempt's library warnings, reason and `Reply-to` header; sets meta `status: needs-ui` and appends the number to `ui_requests`. Prints the number. |
| `drafter lib queue` | Lists unanswered UI requests in ascending numeric order (`#NNNN  page/attempt  reply-to ADDR  <reason>`), or `queue empty`. |
| `drafter lib wait <N> [--timeout 600] [--interval 2]` | Waits until UI request `#N` (accepts `7` or `0007`) is answered, then prints the answer and exits 0. Exits 3 on timeout (`UI request #NNNN unanswered after …s`), 2 if the request does not exist. |
| `drafter lib answer <N> --action use\|generalize\|define\|exception --note "…" [--items IDs]` | Appends the answer to the request file (`7` or `0007`) and a `UI_LOG.md` entry; `exception` also adds the attempt's warnings to `meta.exceptions` with the note; sets the attempt back to `pending`. Prints `reply to:` and a ready-to-run `reply:` command from the roster (falling back to orchestrator if no `reply-to`). |
| `drafter lib round-closed` | Records the current rev, request number and log offset in `.drafter/ui_state.json` as the last round end. |
| `drafter lib snapshot --reason "…" [--by WHO] [--take-over]` | Copies the library (without `.history/` and `sheets/`) to `.history/<stamp>/` and sets a new `rev`. In a shared library folder it also marks the library as being edited (`.drafter/edit.json`: who, since, reason); another `--by` gets exit 2 until `lib release`, or `--take-over`. `theme add` and `lib apply` take `--by`/`--take-over` too. |
| `drafter lib sheet [<sheet>]` | Regenerates `library.css` and the catalog part of `LIBRARY.md`, assembles each sheet's base draft `r00-a` from `examples/`, and builds it. A `tpl` sheet is one template at full page size. |
| `drafter lib check` | Exit 1 when catalog, CSS, examples, themes, fonts or sheets fail validation (complete rule list in [library.md](library.md) §10). Warns when a theme font is installed on the host but not a local file in `library/fonts/` (downgraded to info when `checks.type3_fonts` is `"allow-outlines"`). For non-empty local or shared-source libraries, also checks `LIBRARY.md` for `## Signature` and `## Avoid`: warns when a heading is present but empty, and emits info when missing. Groups low contrast on base sheets by color pair and writes `library/contrast.json` after a passing check with complete results. A released revision keeps its file until the next snapshot. `checks.contrast: "off"` skips collection. |
| `drafter lib apply <sheet> <attempt>` | Snapshots, merges the attempt's `lib-patch/` (rules for the target items' selectors replaced in their CSS files, example fragments replaced), sets a new rev, rebuilds sheets, runs the check. Lists conflicts instead of guessing. |
| `drafter lib log [--since-last] [--reader orchestrator\|ui]` | Prints `UI_LOG.md`, or only the entries after that reader's cursor (`.drafter/cursor-ui-log` for `orchestrator`, `.drafter/cursor-ui-log-ui` for `ui`), then moves the cursor. |
| `drafter roster` · `roster set <ui\|orchestrator> <address> [--contact "<template>"]` · `roster clear [role]` | Manages session agent addresses in `.drafter/roster.json`. `--contact` contains `{address}` and `{message}` (e.g. `hc send {address} "{message}"`). Used by `round new`, `prompt`, `lib prompt` and `lib answer`. |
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
| `drafter deck build [<name>] [--compress] [--rebuild-engine] [--copy-to DIR] [--allow-unselected]` | Merges the selected attempts in deck order into `decks/<name>/<output>` (bundled pypdf; title and producer in the PDF metadata). A selected attempt that is stale or missing its PDF is rebuilt first, except one built with another engine (WebKit, before 3.0): its PDF is used as is and listed (`other_engine`, warning); `--rebuild-engine` rebuilds those too. Notes any selected pages built with an older library (`library_outdated`). `--compress` is lossless (compressed streams, duplicate objects merged); `--quality`/`--dpi` are ignored since 3.0 with a note. The previous file goes to `decks/<name>/archive/`. Exits 1 and lists the pages with no selection, unless `--allow-unselected` is given (the latest attempt is used and reported). `deck.json` records the page→attempt map. |
| `drafter deck list` | Decks with page order and selection coverage. |
| `drafter export pdf [--deck NAME] --out FILE.pdf` | Runs `deck build NAME` and copies the result to FILE (`.pdf` added if missing). Exits 1 with `missing` pages when a page has no selection. |
| `drafter export zip [--deck NAME] --out FILE.zip` | Selected drafts of the deck as 2x PNG, `01_<page>-<attempt>.png` in deck order. Pages without a selection are skipped with a warning. |
| `drafter export zip --all --out FILE.zip` | Every successfully built attempt as 2x PNG, `<page>/<attempt>.png`. Failed, pending, excluded and `.history` drafts are left out. |
| `drafter export png <page/attempt \| --selected> --out DIR` | Copies the 2x PNGs, named `<page>_<attempt>.png`. |
| `drafter export html <page/attempt \| --selected> --out DIR` | Writes one self-contained HTML file per attempt, with CSS, fonts and images inlined as data URIs. |

### Pinned projects (shared library, d4.0)

In a project that uses a shared library, `library/` is a read-only copy. `lib init`, `lib snapshot`, `lib sheet`, `lib apply`, `lib prompt init|apply`, `theme add` and sheet `round new` exit 2 and print the library working folder and the `--workspace "<path>"` form to run them there. `lib check` compares the copy with `release.json` (changed, missing and extra files; fonts are checked; sheets are not) and works without the global library. `theme default` and `config set library.default_theme` save into `drafter.json`. UI requests and `UI_LOG.md` live in `ui-requests/`. `select` records a page example in the library's `usage/` unless `library.record_usage` is false; a failure only warns.
