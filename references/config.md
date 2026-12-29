# Workspace files

## Shared pack sources

`pack source add` and `pack source remove` update `packs.json` under `PDF_DRAFTER_HOME` (default `~/.pdf-drafter`). Sources are absolute paths in registration order. The first usable pack wins when slugs overlap.

```json
{"format_version": 1, "sources": ["/path/to/catalog-root"]}
```

## drafter.json (edit freely)

```json
{
  "format_version": 2,
  "title": "Pitch deck",
  "size": {"width": 1920, "height": 1080},
  "lang": "en",
  "groups": {"s": "Slides", "t": "Templates"},
  "exclude": [],
  "read_files": ["rules/README.md"],
  "checks": {
    "overflow": true, "single_page": true, "min_font_px": 16,
    "contrast": "warn", "word_break": "warn",
    "type3_fonts": true, "external_requests": true,
    "blur_effects": "warn", "library": "warn"
  },
  "visual_review": "user",
  "gallery_mode": "live",
  "round_defaults": {"slots": 3, "producers": {"a": "Anthropic Claude Sonnet (claude), effort medium", "b": "OpenAI GPT Sol (codex), effort high", "c": "Google Gemini 4 Hydrogen (agy), effort medium"}},
  "ui_agent": "Anthropic Claude Opus (claude), effort medium",
  "ui_visual_review": false,
  "library": {"enabled": true},
  "decks": {"main": {"title": "Pitch deck", "pages": ["s01", "s02"], "output": "deck.pdf"}}
}
```

| Key | Meaning |
|---|---|
| `format_version` | Workspace format (2 since pdf-drafter 3.0; 1 is still read). Do not edit; `migrate` changes it. |
| `size` | Page size in CSS px. PDF points = px × 0.75 (96 dpi). Presets: `16:9` 1920×1080, `a4` 794×1123, `a4-landscape` 1123×794, `letter` 816×1056. |
| `lang` | Default gallery language (`en`/`ko`). Users can switch it in the gallery. |
| `groups` | Page-ID prefix → label, which becomes a gallery tab. |
| `exclude` | Page IDs hidden from the gallery and skipped by bulk builds and exports. |
| `read_files` | Workspace-relative files every slot prompt tells producers to read first. |
| `checks` | `true`/`false` per check; `min_font_px` is a number; `blur_effects` is `"error"`, `"warn"` or `"off"`; `type3_fonts` is `true`, `false` or `"allow-outlines"` (passes vector Type 3 outlines as info while still failing bitmap/unmapped/non-embedded fonts). `gradient_alpha` (before 3.0) is ignored and removed by `migrate`. |
| `checks.contrast` | Text contrast below 4.5:1, or 3:1 for text at least 24 px or bold (weight 700+) at least 18.66 px. |
| `checks.word_break` | A line break between adjacent Korean syllables in one text node. |
| `visual_review` | `"user"` (default: agents must not open rendered images) or `"agent"`. |
| `gallery_mode` | `"live"` (default when absent) or `"file"`. Set from the user's answer to the first setup question; decides how the agent opens the gallery. |
| `round_defaults` | Optional. Drafts per round (`slots`, 1–26) and the producer of each slot letter (free text, normally a `drafter agents` label: provider + model family + CLI + effort). A family without a version means its latest version at run time (`drafter agents resolve`); a version is kept only when the user named one (`c` above). Absent until the user answers the round-setup question; change it with `drafter defaults`. |
| `ui_agent` | Optional. Free text: the agent the user chose for the UI agent role (setup question 4), same label form and version rule as `round_defaults`. |
| `ui_visual_review` | `false` (default) or `true`: at the end of a round the UI agent may compare the round's rendered drafts with the library sheets and log visual inconsistencies. |
| `library.enabled` | `true` when the workspace uses a design library (default for new workspaces). Themes, the default theme and the catalog live in `library/library.json`, not here. Workspaces created before the library keep working without it. |
| `library.source` | `{"name": "navy", "release": "<rev>"}` in a project that uses a shared library (written by `lib use` / `lib update`; `format_version` 3). `library/` is then a read-only copy and `ui-requests/` holds UI requests and `UI_LOG.md`. |
| `library.default_theme` | In a pinned project: the default theme (falls back to the copy's default). Without `library.source` the default theme stays in `library.json`. |
| `library.record_usage` | `true` (default) or `false`: whether selecting a page saves a usage example in the shared library. |
| `kind` | `"library"` in a shared library working folder (no pages; `format_version` 3). |
| `checks.library` | `"warn"` (default with a library) or `"off"`. Library warnings never fail a build. |
| `decks` | Named outputs: page order and file name in `decks/<name>/`. |

Edit both checks in `drafter.json`. Each accepts `"warn"` (default), `"error"` or `"off"`.

Change settings with `drafter config set <key> <value>` or the gallery's ⚙ Settings page (live mode). Both accept the same keys and validate values; the page saves atomically under the workspace lock. Settable keys: `gallery_mode`, `round_defaults` (also via `defaults`), `ui_agent`, `ui_visual_review`, `visual_review`, `checks.library`, `checks.type3_fonts`, `library.default_theme` (also via `theme default`; stored in `library.json`, or in `drafter.json` for a pinned project), `library.record_usage`, `lang`. Other keys are edited by hand or by their own commands.

## library/library.json

The catalog described in [library.md](library.md) may include `"required_files": ["assets/logo.svg"]`. These are workspace-relative paths. `lib check` reports any that are missing.

## library/contrast.json

`lib check` records low contrast on template, component and element base sheets in the default theme. The file is optional. Run `lib sheet` first to refresh the measurements.

```json
{
  "format_version": 1,
  "theme": "blue",
  "items": [
    {"component": "card", "template": "", "fg": "#999999", "bg": "#ffffff",
     "ratio": 2.85, "large": false, "count": 2}
  ]
}
```

Each group records the lowest ratio and the number of texts. The foreground includes an alpha byte when translucent. For text outside a component, the template name is used when available. Page builds show known component and foreground pairs as info, using the template for text outside a component. Missing data or a different theme also gives info.

## state.json (written only by the tool)

- `selections`: `{page: {attempt, at, note}}`
- `superseded`: `{page: [attempt…]}`
- `feedback`: `[{id, page, attempt, text, at, status: open|applied|dismissed, applied_in}]`
- `history`: `[{attempt, at, reason, snapshot | restored_from}]`

Change it only through `select`, `unselect`, `feedback`, `inplace`, `history` or the live gallery. Writes are locked and atomic.

## meta.json (per attempt)

```json
{
  "page": "s02", "id": "r02-b", "round": 2, "slot": "b", "variant": null,
  "parent": "r01-b", "refs": ["r01-c"],
  "producer": {"agent": "", "model": "", "effort": ""}, "assigned_producer": "Codex high",
  "resolved_producer": {"label": "Codex high", "ok": true, "cli": "codex", "provider": "OpenAI", "family": "GPT Sol",
    "version": "6.2", "model_id": "gpt-6.2-sol", "model_name": "GPT-6.2-Sol", "effort": "high",
    "effort_in_model": false, "pinned": false, "note": "no model family named; using GPT Sol"},
  "title": "", "summary": "",
  "created": "2026-12-08T13:00:00+09:00", "status": "pending",
  "exceptions": []
}
```

- `round new` creates it with `status: pending`. Producers fill `title`, `summary` and `producer`. `build` sets `status` to `done` or `failed`.
- `resolved_producer` (written by `round new`): what `assigned_producer` meant when the round started, as printed by `agents resolve`. `ok: false` with the reason in `note` when it could not be resolved; `null` without an assigned producer or with `--no-resolve`. `producer` is what actually made the draft.
- Library fields (with a library): `theme` (the theme the attempt uses), `library_rev` (the library rev it was last built with), `ui_requests` (request numbers), `targets` (sheet attempts only: the item IDs it may change), `sheet_items` (the IDs included on that sheet). `status` may also be `needs-ui` while a UI request is open.
- `exceptions` (orchestrator after the user approves, or `lib answer --action exception`): `[{"check": "min_font_px", "selector": ".tag", "value": 15, "reason": "approved by user on 2026-12-03"}]`. With `selector`, only matching items become warnings; without it, the whole check becomes a warning.
- For `contrast` and `word_break`, matching findings move to `info`, even at `"error"`.
- For `check: "library"`, a matching exception makes a finding informational. Match fields are `kind`, `selector` and `detail` when present.

## IDs

- Page: `^[a-z]+[0-9]{2}$`. The letter prefix is the group. Library sheets use the same form with reserved prefixes `tpl`, `cmp`, `thm`, `elm` and live in `library/sheets/`.
- Library items: `E01` element, `C01` component, `L01` layout, `T01` template. Themes are named.
- Attempt: `rRR-S[-variant]`, for example `r01-a` or `r07-a-full`. `r00-*` is reserved for base drafts.

## Generated folders

- `pages/<p>/attempts/<a>/out/`: `page.pdf`, `page.png`, `page@2x.png`, `build.json` (with `engine`, `engine_version`, `os`), and `standalone.html` (the draft with all CSS, fonts and images inlined, as it looked at build time). Always rebuildable.
- `references/<name>/`: `original.*` (read-only), `pages/` (images and HTML), `converted.pdf` (presentations), `facts.json`, `ANALYSIS.md`. See [references.md](references.md).
- `library/`: see [library.md](library.md) §2. `library.css` and the generated catalog part of `LIBRARY.md` are rewritten by the tool; `.history/` holds snapshots.
- `.drafter/`: server state (`serve.json`, with the stop token), session agent roster (`roster.json`), UI round-end state (`ui_state.json`), one-time export downloads (`exports/`), agent cursors (`cursor-ui-log`, `cursor-ui-log-ui`), and optional prompt files (`prompts/`). Not part of the work.
- `pages/<p>/attempts/.history/`: in-place snapshots. Hidden.
- `_gallery/`: regenerated by `gallery`, `build` and `serve`. Do not edit.
- `decks/<name>/`: deck PDF, `deck.json`, `archive/`.

## Shared libraries (d4.0)

`$PDF_DRAFTER_HOME/libraries/<name>/` (default `~/.pdf-drafter/libraries/<name>/`, never inside the skill) is a library working folder: `drafter.json` (`kind: library`), `references/`, `library/` (the original), `releases/<rev>/` (copies that never change, each with `release.json`: `release`, `created`, `size`, `note`, `previous`, `reasons`, `files` hashes, `previews`), `usage/` (`usage.jsonl` plus `<number>/page.png|index.html|page.css`) and `.drafter/edit.json` while someone is editing. Format versions 1, 2 and 3 are read; `migrate` only upgrades 1; pinned projects and library folders are 3, which older tools refuse.
