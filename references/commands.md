# Commands

Run every command as `python3 "<skill>/scripts/drafter.py" <command> …`. Below, `drafter` stands for that.

Global options, accepted anywhere: `--json` (machine-readable output) and `--workspace DIR` (use this workspace instead of searching upward from the current folder).

Exit codes: `0` ok, `1` checks failed or the deck is incomplete, `2` usage error or environment problem.

## Setup

| Command | Notes |
|---|---|
| `drafter doctor [--no-compile]` | Checks macOS version, `python3` ≥ 3.9 and `swiftc`, and compiles the WebKit helper into `~/Library/Caches/pdf-drafter/<hash>/` (set `PDF_DRAFTER_CACHE` to override). Prints the exact fix for anything missing. |
| `drafter init [--size 16:9\|a4\|a4-landscape\|letter\|WxH] [--title T] [--lang en\|ko] [--dir DIR]` | Creates `drafter.json`, `state.json`, `shared/`, `rules/`, `pages/` and `.gitignore`. Refuses if a workspace already exists. |
| `drafter migrate` | Upgrades `format_version`, after a backup to `.migrate-backup/<stamp>/`. |

## Pages and rounds

| Command | Notes |
|---|---|
| `drafter page add <id> "<title>"` | `<id>` is a lowercase prefix plus two digits (`s01`). Creates `BRIEF.md` with an empty `## Round 1`, plus `refs/` and `attempts/`. An unknown prefix is added to `groups`, and the page is appended to deck `main` if that deck exists. |
| `drafter page list` | Pages with title, number of drafts, last round, selection. |
| `drafter agents [--json]` | Detects local agent CLIs on PATH (claude, codex, agy): version, models they list (or `unknown`), login state (`ok` / `missing` / `unknown`), and a suggested slot mix with provider, model, CLI and effort medium. Runs only free, local status commands with a time limit; never prints tokens or account names. |
| `drafter defaults` · `drafter defaults [--clear] [--slots N] [--producer a="…" …]` | Shows or saves `round_defaults` (drafts per round and the producer of each slot letter). `--producer b=` removes slot b. |
| `drafter round new <page> [--slots N] [--producer a="…" …] [--parent ID] [--ref ID …]` | Starts the next round. Without `--slots`, `round_defaults.slots` is used; without either it exits 2 and asks you to get the setup from the user and save it with `defaults` (nothing is created). `--producer` overrides a slot for this round only. Producers are written to the brief's `### Slots` table and to `meta.assigned_producer`. Slots are allocated under a lock, so parallel sessions never collide. With `--parent`, the parent's `index.html`, `page.css` and `assets/` are copied into every slot. Writes pending `meta.json` and `PROMPT.md` per slot, and adds `### Slots` plus open feedback (verbatim, then marked applied) to `## Round N` in the brief. |
| `drafter round new <page> --round N --slots K` | Adds K slots to an existing round N. Feedback is not moved. |
| `drafter round new <page> --variant <name> --from <attempt>` (no `--slots`) | Creates `<attempt>-<name>` (for example `r07-a-full`) from a copy of `<attempt>`. |
| `drafter prompt <page> <attempt>` | Prints that slot's `PROMPT.md`. |

## Build

| Command | Notes |
|---|---|
| `drafter build <attempt folder \| page/attempt>` | Renders with WebKit into `out/page.pdf` (vector, px × 0.75 pt), `out/page.png` (W px, thumbnails) and `out/page@2x.png` (2W px, viewer, presentation and exports), both rasterized from the PDF. Runs the checks and writes `out/build.json`. Sets `meta.status` to `done` or `failed` and refreshes the gallery data. |
| `drafter build --page <page>` · `--selected` · `--all` | Builds several attempts. Pages listed in `exclude` are skipped. |
| `--no-gallery` | Skips refreshing `_gallery/data.js`. |

Checks (see config.md to tune them):

| Check | Fails when |
|---|---|
| `meta` | `meta.json` does not match the schema |
| `render` | The helper or check script errors, or the 30 s timeout is reached |
| `overflow` | An element is outside the page box, or the scroll size is larger than W×H |
| `single_page` | The page does not have exactly one `.page`, the PDF is not one page, or the PDF size is wrong |
| `min_font_px` | Visible text is below the minimum (SVG scaling is taken into account) |
| `type3_fonts` | A Type 3 font is present, or a font is not embedded |
| `external_requests` | An `http(s)`/`ws(s)` URL is found in HTML or CSS, or a runtime request goes outside |
| `gradient_alpha` | A CSS gradient has a stop with alpha < 1, including `transparent`. WebKit renders these opaque or black in PDF (`error` by default) |
| `blur_effects` | Blurred `box-shadow`, `filter` or `backdrop-filter` is used (`warn` by default) |
| `text_layer` | The page shows text but the PDF has no extractable text |

Approved exceptions in `meta.json` → `exceptions` turn the matching items into warnings.

## Review

| Command | Notes |
|---|---|
| `drafter status [<page>]` | Rounds, attempts with status and check results, selection, open feedback. |
| `drafter select <page> <attempt> [--note "…"]` | Records the pick. The previous pick becomes `superseded`. |
| `drafter unselect <page>` | Removes the pick. It does not mark the attempt superseded. |
| `drafter feedback add <page> <attempt> "<text>"` | Adds a note. The next `round new` on that page moves it into the brief. |
| `drafter feedback list [--open] [--page P]` · `drafter feedback dismiss <id>` | Lists notes or dismisses one. |
| `drafter serve [--port 8765] [--open]` · `serve --status` · `serve --stop` | Live gallery on 127.0.0.1 (tries ports 8765–8784), prints the URL; `--open` opens the default browser. Runs until stopped, so start it in the background. If a server for this workspace is already running, it is reused: the URL is printed (and opened with `--open`) and the command exits 0. Several workspaces can run servers at the same time. `--status` prints the running URL (exit 1 if none); `--stop` stops it. Buttons call the same actions as `select`, `unselect`, `feedback`; Export (`POST /api/export`) opens a macOS save dialog each time. `GET /api/ping` (no token) returns the workspace root. |
| `drafter gallery [--open]` | Regenerates the file version `_gallery/index.html`. Opened as a file it is read-only ("File mode · read-only" badge): Select, Unselect, Feedback and Export look disabled, explain themselves on hover, and copy a sentence for the agent on click. |

### Lines pasted from the gallery

In read-only mode the gallery buttons copy two lines: a short instruction, then the runnable command. When the user pastes one, run the command on line 2 (or the equivalent):

```
pdf-drafter: select p06 r07-a (note: keep this one)
cd '<root>' && python3 '<skill>/scripts/drafter.py' select p06 r07-a --note 'keep this one'
```

Other forms: `pdf-drafter: unselect p06`, `pdf-drafter: feedback p06 r07-a "…"`, `pdf-drafter: feedback dismiss f0001`. Export lines: `pdf-drafter: export pdf <deck>`, `pdf-drafter: export zip --selected`, `pdf-drafter: export zip --all`, each followed by the exact command.

## In-place edits (only when the user explicitly asks)

| Command | Notes |
|---|---|
| `drafter inplace <page> <attempt> --reason "<user's words>"` | Copies the whole attempt folder to `attempts/.history/<attempt>/<stamp>/` and records it in `state.json`. Edit and rebuild afterwards. Snapshots never appear in the gallery. |
| `drafter history <page> <attempt> [--restore <stamp>]` | Lists snapshots, or restores one after first snapshotting the current state. |

## Delivery

| Command | Notes |
|---|---|
| `drafter deck build [<name>] [--compress [--quality 0.7] [--dpi 144]] [--copy-to DIR] [--allow-unselected]` | Merges the selected attempts in deck order into `decks/<name>/<output>`. A selected attempt that is stale or missing its PDF is rebuilt first. The previous file goes to `decks/<name>/archive/`. Exits 1 and lists the pages with no selection, unless `--allow-unselected` is given (the latest attempt is used and reported). `deck.json` records the page→attempt map. |
| `drafter deck list` | Decks with page order and selection coverage. |
| `drafter export pdf [--deck NAME] --out FILE.pdf` | Runs `deck build NAME` and copies the result to FILE (`.pdf` added if missing). Exits 1 with `missing` pages when a page has no selection. |
| `drafter export zip [--deck NAME] --out FILE.zip` | Selected drafts of the deck as 2x PNG, `01_<page>-<attempt>.png` in deck order. Pages without a selection are skipped with a warning. |
| `drafter export zip --all --out FILE.zip` | Every successfully built attempt as 2x PNG, `<page>/<attempt>.png`. Failed, pending, excluded and `.history` drafts are left out. |
| `drafter export png <page/attempt \| --selected> --out DIR` | Copies the 2x PNGs, named `<page>_<attempt>.png`. |
| `drafter export html <page/attempt \| --selected> --out DIR` | Writes one self-contained HTML file per attempt, with CSS, fonts and images inlined as data URIs. |
