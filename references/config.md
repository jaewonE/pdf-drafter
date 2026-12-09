# Workspace files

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
    "type3_fonts": true, "external_requests": true,
    "blur_effects": "warn", "library": "warn"
  },
  "visual_review": "user",
  "gallery_mode": "live",
  "round_defaults": {"slots": 3, "producers": {"a": "Claude Sonnet medium", "b": "Codex high", "c": "Gemini via agy"}},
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
| `checks` | `true`/`false` per check; `min_font_px` is a number; `blur_effects` is `"error"`, `"warn"` or `"off"`. `gradient_alpha` (before 3.0) is ignored and removed by `migrate`. |
| `visual_review` | `"user"` (default: agents must not open rendered images) or `"agent"`. |
| `gallery_mode` | `"live"` (default when absent) or `"file"`. Set from the user's answer to the first setup question; decides how the agent opens the gallery. |
| `round_defaults` | Optional. Drafts per round (`slots`, 1–26) and the producer of each slot letter (free text). Absent until the user answers the round-setup question; change it with `drafter defaults`. |
| `ui_agent` | Optional. Free text: the agent the user chose for the UI agent role (setup question 4). |
| `ui_visual_review` | `false` (default) or `true`: at the end of a round the UI agent may compare the round's rendered drafts with the library sheets and log visual inconsistencies. |
| `library.enabled` | `true` when the workspace uses a design library (default for new workspaces). Themes, the default theme and the catalog live in `library/library.json`, not here. Workspaces created before the library keep working without it. |
| `checks.library` | `"warn"` (default with a library) or `"off"`. Library warnings never fail a build. |
| `decks` | Named outputs: page order and file name in `decks/<name>/`. |

Change settings with `drafter config set <key> <value>` or the gallery's ⚙ Settings page (live mode). Both accept the same keys and validate values; the page saves atomically under the workspace lock. Settable keys: `gallery_mode`, `round_defaults` (also via `defaults`), `ui_agent`, `ui_visual_review`, `visual_review`, `checks.library`, `library.default_theme` (also via `theme default`; stored in `library.json`), `lang`. Other keys are edited by hand or by their own commands.

## library/library.json

The catalog described in [library.md](library.md) may include `"required_files": ["assets/logo.svg"]`. These are workspace-relative paths. `lib check` reports any that are missing.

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
  "title": "", "summary": "",
  "created": "2026-12-08T13:00:00+09:00", "status": "pending",
  "exceptions": []
}
```

- `round new` creates it with `status: pending`. Producers fill `title`, `summary` and `producer`. `build` sets `status` to `done` or `failed`.
- Library fields (with a library): `theme` (the theme the attempt uses), `library_rev` (the library rev it was last built with), `ui_requests` (request numbers), `targets` (sheet attempts only: the item IDs it may change), `sheet_items` (the IDs included on that sheet). `status` may also be `needs-ui` while a UI request is open.
- `exceptions` (orchestrator after the user approves, or `lib answer --action exception`): `[{"check": "min_font_px", "selector": ".tag", "value": 15, "reason": "approved by user on 2026-12-03"}]`. With `selector`, only matching items become warnings; without it, the whole check becomes a warning.
- For `check: "library"`, a matching exception makes a finding informational. Match fields are `kind`, `selector` and `detail` when present.

## IDs

- Page: `^[a-z]+[0-9]{2}$`. The letter prefix is the group. Library sheets use the same form with reserved prefixes `tpl`, `cmp`, `thm`, `elm` and live in `library/sheets/`.
- Library items: `E01` element, `C01` component, `L01` layout, `T01` template. Themes are named.
- Attempt: `rRR-S[-variant]`, for example `r01-a` or `r07-a-full`. `r00-*` is reserved for base drafts.

## Generated folders

- `pages/<p>/attempts/<a>/out/`: `page.pdf`, `page.png`, `page@2x.png`, `build.json` (with `engine`, `engine_version`, `os`), and `standalone.html` (the draft with all CSS, fonts and images inlined, as it looked at build time). Always rebuildable.
- `references/<name>/`: `original.*` (read-only), `pages/` (images and HTML), `converted.pdf` (presentations), `facts.json`, `ANALYSIS.md`. See [references.md](references.md).
- `library/`: see [library.md](library.md) §2. `library.css` and the generated catalog part of `LIBRARY.md` are rewritten by the tool; `.history/` holds snapshots.
- `.drafter/`: server state (`serve.json`, with the stop token), one-time export downloads (`exports/`) and agent cursors (`cursor-ui-log`). Not part of the work.
- `pages/<p>/attempts/.history/`: in-place snapshots. Hidden.
- `_gallery/`: regenerated by `gallery`, `build` and `serve`. Do not edit.
- `decks/<name>/`: deck PDF, `deck.json`, `archive/`.
