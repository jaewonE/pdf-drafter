# Changelog

## 4.2.0 — 2026-12-29

- Builds and library checks warn when the .page box is offset or differs from the workspace page size by more than 1 px.
- Builds warn about missing or unknown page themes and list available themes, including on library sheets.
- Browse local style packs with `pack source`, `pack list` and `pack show`. Copy a self-contained reference with `ref add --pack`.
- Group ordered images with `ref add --group`. HTML preparation reports hidden sections.
- Guidance to keep agent contexts small: one task per agent, an overview sheet first, ten images at most, and a fresh UI agent after a whole library was built.
- Create labeled grids with `image sheet`. References with three or more prepared pages get `overview.png`.

## 4.1.0 — 2026-12-29

- Builds warn about low text contrast and Korean words split across lines. Set `checks.contrast` and `checks.word_break` in `drafter.json`.
- `lib check` groups low contrast on base sheets and writes `library/contrast.json` for page builds and releases. Known library colors are info on pages.
- `round new --direction` sets individual slot directions. `status <page>` reports empty directions in an open multi-slot round.
- Skill documents tell the orchestrator how to make the drafts of a round differ (composition, density, emphasis, form of the data) and tell the UI agent and producers to follow the library's `Signature` and `Avoid`. `assets/avoid-defaults.md` holds starting points for libraries built without references.
- New libraries include `Signature` and `Avoid` sections. `lib check` reports empty or missing sections in non-empty libraries.

## 4.0.0 — 2026-12-20

- **Shared libraries.** One original per library under `~/.pdf-drafter/libraries/<name>/` (`PDF_DRAFTER_HOME` changes the place). New `lib list`, `lib create`, `lib adopt`, `lib release`, `lib use`, `lib update`, `lib usage`. A release is an unchangeable copy with file hashes and previews; a project pins one release as a read-only `library/` copy and moves on only with `lib update` (refused while a round is running if existing items change, unless `--allow-changes`).
- **Three kinds of folders.** Local folders behave exactly as in 3.3. Pinned projects and library folders use `format_version` 3 (older tools refuse them; `migrate` still only upgrades 1 → 2). A pinned project keeps UI requests and `UI_LOG.md` in `ui-requests/` and its default theme in `drafter.json`.
- **Edit marks.** `lib snapshot`, `theme add`, `lib apply` (and `lib release`) take `--by` and `--take-over`; one session edits a library at a time.
- **Usage examples.** Selecting a page of a pinned project saves its image, HTML and CSS plus project, release, theme, template and components in the library's `usage/` (failures only warn; `library.record_usage: false` turns it off).
- **Gallery.** The Library space of a pinned project shows the release previews, the release and a hint when a newer release exists; a library folder opens in Library and lists usage examples with an item filter. Settings gain `library.record_usage`.
- **Prompts.** `ui-common.md` has `{{shared_block}}` (empty for local libraries; `ui-shared-project.md` / `ui-shared-library.md` otherwise).

## 3.3.0 — 2026-12-19

- **Template sheets show the template at full page size.** A `tpl` sheet is now exactly the page a draft made from that template would be: no 56% scaling, sheet title or item label, and no sheet styles that could change it. Component, element and theme sheets are unchanged.
- The gallery names the template instead (`T07 · content-2col`): Library tiles, sidebar, sheet heading and viewer title. Gallery data lists each sheet draft's items (`sheet_items`).
- The draft's theme is set on the template's page element, replacing a `data-theme` written in the example.
- Page checks now measure templates at their real size, so a template that passed before may show new warnings or errors.
- Existing workspaces switch over the next time `lib sheet` runs. Sheet IDs, feedback, selections and earlier drafts are kept.

## 3.2.0 — 2026-12-10

- **Resident UI agent and direct producer communication:**
  - New `roster` command (`roster`, `roster set <ui|orchestrator> <address> [--contact "<template>"]`, `roster clear [role]`) stores session agent addresses in `.drafter/roster.json`. `round new` and `prompt` inject the UI contact into producer prompts (`prompt` re-renders with the current roster without overwriting existing `PROMPT.md`).
  - `lib request --reply-to <address>` records the producer's return address; `lib queue` lists unanswered requests oldest-first; `lib wait <N> [--timeout 600] [--interval 2]` waits for an answer and exits 3 on timeout; `lib answer` prints `reply to:` and a ready-to-run `reply:` command from the roster. Request IDs accept both `7` and `0007`.
  - `lib prompt session` renders standing instructions (`ui-common.md` + `ui-session.md`) with roster contact hints; other `lib prompt` tasks omit `ui-common.md` unless `--with-common` is passed; `--out` rejects paths inside `library/` (exit 2).
  - `lib prompt round-end` now takes no page argument (legacy page argument ignored with a note), aggregates activity since `lib round-closed` (`.drafter/ui_state.json`), and returns `nothing to do` (`nothing_to_do: true`) when nothing changed.
  - `lib log --since-last --reader <orchestrator|ui>` tracks independent read cursors per reader.
- **System fonts (`checks.type3_fonts: "allow-outlines"`):** passes vector Type 3 outlines as info while still failing bitmap Type 3, unmapped and non-embedded fonts; also downgrades the `lib check` system-font warning to info. Configurable via `config set checks.type3_fonts allow-outlines` and the gallery's ⚙ Settings page.
- **Outdated library reporting:** `status` (overall and per-page), `select` and `deck build` report selected pages built with an older library revision (`library_outdated` in `--json`).
- **Grid reference cropping:** `ref crop <name> <page> --grid CxR [--inset PX]` splits a prepared reference page evenly into C×R cells in row-major order.
- **Documentation:** `references/library.md` §10 documents the complete `lib check` and page-build `library` check rules; §5 and `library-block.md` align with the code.

## 3.1.0 — 2026-12-10

- Producers are named by **model family without a version** (`Anthropic Claude Sonnet (claude)`, `OpenAI GPT Sol (codex)`, `Google Gemini Hydrogen (agy)`). A family means its latest version at run time, effort medium. `agents` lists families and no longer suggests a "default model"; claude's families are Sonnet, Opus and Haiku.
- New `agents resolve "<label>"`: the CLI, exact model ID and effort for a label or a loose phrase; exit 2 instead of substituting another model.
- `round new` resolves each slot's producer and records it in `meta.resolved_producer`, in the brief's slot table and in its output (`--no-resolve` to skip).
- Settings the user states are saved as the new defaults unless marked one-off, and setup ends by showing the saved values (agent instructions).
- Gallery: the draft viewer has an **About this draft** area under the feedback box (description, producer, theme, parent, library revision) and explains every check warning and error in plain words. Warning and error badges show the check's name and message on hover.
- Gallery: scrolling down in the lower part of the viewer shrinks the page preview, down to half its size, to give that area more room; scrolling back up, or opening a draft again, restores it.

## 3.0.0 — 2026-12-09

- **Windows 10/11 support (experimental until verified on real machines)** next to macOS 11+.
- Rendering moves from the macOS WebKit Swift helper to a headless Chromium browser (Chrome → Edge → Chromium, or `PDF_DRAFTER_BROWSER`) driven over the DevTools protocol with a standard-library client. Temporary profile, random local port, no window, no network; one browser per command; process tree stopped afterwards. The Swift helper and its Xcode/`swiftc` requirement are gone.
- PDFs are inspected, merged and compressed with the bundled pypdf 6.21.4 (`scripts/drafter/_vendor/`, with typing_extensions; licenses included). Still no pip packages.
- PNGs are screenshots of the page (1x and 2x) instead of rasterized PDFs.
- `build.json` records `engine`, `engine_version` and `os`. Selected drafts built with WebKit (before 3.0) are not rebuilt automatically: `deck build` merges their existing PDFs and lists them; `deck build --rebuild-engine` rebuilds them. The gallery marks them "Built with WebKit".
- Checks: `gradient_alpha` removed (a WebKit defect); `type3_fonts` fails on bitmap Type 3 glyphs (color emoji), Type 3 without a text mapping and non-embedded fonts, and warns on Type 3 vector outlines (a system font the browser could not embed, such as Apple SD Gothic Neo on macOS). `external_requests` also lists files outside the workspace.
- `deck build --compress` is lossless only; `--quality` and `--dpi` are ignored with a note.
- New `image fit` and `image crop` commands (browser canvas; PNG, JPEG, GIF, WebP, AVIF, BMP; HEIC/TIFF on macOS via `sips`). `ref prep` and `ref crop` use them.
- PDF references produce `facts.json` only (page count, sizes, embedded fonts; read in a separate process with 30 s and 100 MB limits); agents read the PDF itself. Presentations are converted to `converted.pdf` (Windows: PowerPoint through COM, then LibreOffice).
- `lib check` finds fonts with the browser and warns when a theme font is not a local file in `library/fonts/`.
- Workspace format 2: `migrate` removes `gradient_alpha` settings and exceptions (after a backup). Format 1 workspaces keep working.
- Cross-platform basics: file locks (`fcntl` / `msvcrt`), retried replaces on Windows, UTF-8 and LF for every written file and the console, cache folder per OS, the default browser for the gallery, `serve --stop` through `POST /api/shutdown`, save dialog on Windows (PowerShell) with a browser-download fallback, printed commands with the exact interpreter in double quotes and forward slashes.
- `doctor` checks the OS, Python, browser (with a headless start), bundled pypdf and optional converters.

## 2.0.0 — 2026-12-09

- Prepare style references from images, PDFs, local HTML and presentations.
- Build drafts from a shared design library. Review themes, elements, components and templates in Library sheets and apply selected sheet proposals.
- Preserve each build's HTML and styles. The gallery can switch to current styles and flags selected drafts built with an earlier library revision.
- Edit workspace settings through the gallery or the CLI. Workspaces without a library keep their existing workflow.

## 1.2.0 — 2026-12-08

- `agents` command: detects the Claude Code, Codex and Antigravity CLIs on PATH, their listed models and login state (free local commands only, no secrets printed), and suggests a slot mix across providers at effort medium.
- Setup: the round-setup question is built from `agents`; options name provider, model and CLI and state that the default effort is medium.
- "Set up the gallery" / "갤러리 세팅해줘" runs the whole setup; README shows it.
- Gallery: settings at the sidebar bottom are a labeled grid (sort buttons, size and language drop-downs) without the mode text; Present and Export share one control style.

## 1.1.0 — 2026-12-08

- Setup asks two questions in order: gallery mode (live recommended; file mode is read-only), then round setup (drafts per round and the producer of each slot). Answers are saved (`gallery_mode`, `round_defaults`) and apply to later work unless the user asks otherwise.
- `defaults` command and `round_defaults`; `round new` without `--slots` uses them, and stops with guidance when none are set. `--producer` per round; `meta.assigned_producer`.
- Gallery: live/file mode badge next to the title; settings moved to the bottom of the sidebar (only the page list scrolls); Present and an Export split button (PDF, Zip of selected images, Zip of all versions) at the right end of the top bar; ↑/↓ in the viewer move between rounds (always to the round's first draft).
- File mode: interactive buttons look disabled, explain themselves on hover and copy a sentence for the agent on click.
- Live export opens a macOS save dialog each time (`POST /api/export`); CLI `export pdf` and `export zip [--all]`.
- Sharper images: builds also write `page@2x.png`, used by the viewer, presentation mode and exports.
- `serve` reuses a running server for the same workspace; `serve --status`, `serve --stop`, `GET /api/ping`. Gallery settings are stored per workspace; a tab whose server changed shows a warning.
- "갤러리 열어줘" / "open the gallery" opens the live gallery.
- README: setup example.

## 1.0.0 — 2026-12-08

First public release.

- Workspace: `drafter.json` (page size, groups, decks, checks), `state.json` (selections, feedback, in-place history), `shared/`, `rules/`, `pages/<id>/{BRIEF.md, refs/, attempts/}`.
- Rounds: `round new` allocates slots under a lock, copies the parent, writes a self-contained `PROMPT.md` per slot and moves open gallery feedback into the brief verbatim. Variants (`r07-a-full`).
- Build: macOS WebKit renderer (Swift helper compiled on first use) → vector PDF (px × 0.75 pt) and PNG. Checks: overflow, single page, minimum font size, Type 3 / non-embedded fonts, external requests (blocked at runtime), semi-transparent gradients, blur effects, text layer.
- Gallery (`pdf-drafter`): read-only file mode that copies instructions, live `serve` mode that records selections and feedback, HTML / image / report views, lineage, presentation mode, English and Korean.
- In-place edits only on request, with snapshots (`inplace`, `history --restore`).
- Decks: merge selected drafts, archive previous output, optional `--compress`, `--copy-to`. Export PNG and self-contained HTML.
- Requirements: macOS 11+, Xcode Command Line Tools (Python ≥ 3.9 standard library, swiftc). No Chrome, Node, pip packages or network at build time.

### Known limitations
- WebKit ignores gradient alpha in PDF output; the `gradient_alpha` check rejects such gradients.
- Gallery PNG thumbnails of embedded screenshots are slightly softer than the PDF; the PDF keeps full image resolution.
