# Changelog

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
