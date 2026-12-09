# Changelog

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
