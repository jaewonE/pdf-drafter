# Design library

A workspace can keep a **design library**: the one place where its visual style is defined. Page drafts are assembled from it instead of styling each page from scratch. The library is built from the user's references ([references.md](references.md)) or, without references, from the briefs.

Command prefix below: `drafter` = `python3 "<skill>/scripts/drafter.py"` (Windows: `py -3 "<skill>/scripts/drafter.py"`).

## 1. Layers

| Layer | What it is | Example (a blue business deck) | Shown to the user |
|---|---|---|---|
| **Token** | A named value. The fixed list of variable names every theme must define (the token contract). | `--color-primary`, `--font-heading`, `--radius-card`, `--gap`, `--page-pad` | No |
| **Theme** | Values for every token, plus background treatments. | `blue`: dark-blue diagonal cover background, white page with corner triangles | Yes, collapsed |
| **Element** | One visual piece with no role on its own. | Round letter badge (A/B/C), one STEP chevron, rounded card frame, line icon, diagonal photo frame | Yes, collapsed |
| **Component** | Elements combined into one unit with a role. | Objective row = letter badge + title + body text box + card frame | **Emphasized** |
| **Layout** | Placement of regions on the page (grid classes). | Title band + 4 columns; three horizontal bands | No (seen through templates) |
| **Template** | Theme + layout + named slots. Holds no content. | Title band + 4 column slots | **Emphasized** |

Rules:

1. Elements, components and layouts use **token names only** (`var(--color-primary)`), never literal colors, fonts or sizes. Changing the theme then restyles everything.
2. Pages never use elements or themes directly. A page is **one template + one component per slot**. The template decides *where*, components decide *what*. Components must stretch or shrink to fit the slot they are put in.
3. A page picks its theme with one attribute: `<section class="page" data-theme="blue" data-template="title-4col">`. Templates are not duplicated per theme.

## 2. Files

```
library/
├── library.json          # machine catalog: source of truth for IDs, names, classes, tokens, themes
├── LIBRARY.md            # catalog for agents (generated part) + principles and precedents (hand-written part)
├── UI_LOG.md             # append-only log of the UI agent's changes and verdicts
├── library.css           # generated: @imports every file below in order. Pages link only this.
├── themes/<theme>.css    # one file per theme
├── fonts/                # local font files used by themes
├── elements.css
├── components.css
├── layouts.css
├── examples/             # one HTML fragment per item: E05-letter-badge.html, C03-objective-row.html, T02-title-4col.html
├── requests/<NNNN>.md    # UI requests from producers, with the answer appended
├── sheets/<sheet>/       # Library-space pages (BRIEF.md, attempts/), same structure as pages/<page>/
└── .history/<stamp>/     # copies taken before each library change
```

### library.json

```json
{
  "format_version": 1,
  "rev": "20261209T101500",
  "tokens": ["--color-primary", "--color-primary-dark", "--color-accent", "--color-text", "--color-muted",
             "--color-surface", "--color-line", "--font-heading", "--font-body",
             "--size-title", "--size-h2", "--size-body", "--size-caption",
             "--gap", "--page-pad", "--radius-card", "--line-width"],
  "layout_vars": ["--cols", "--rows", "--span"],
  "themes": {"blue": {"file": "themes/blue.css", "source": "references/business-blue"}},
  "default_theme": "blue",
  "items": [
    {"id": "E05", "kind": "element", "name": "letter-badge", "class": "el-letter-badge",
     "purpose": "Round badge holding one letter or number that orders a list.", "example": "examples/E05-letter-badge.html"},
    {"id": "C03", "kind": "component", "name": "objective-row", "class": "c-objective-row",
     "purpose": "One objective: ordered badge, short title, one or two lines of body.",
     "uses": ["E05", "E02"], "fits": "any slot at least 600 px wide", "example": "examples/C03-objective-row.html"},
    {"id": "L02", "kind": "layout", "name": "3band", "class": "layout-3band",
     "areas": ["a", "b", "c", "d", "e", "f", "g"], "purpose": "Three horizontal bands split 2:1, 1:2, 1:1:1."},
    {"id": "T02", "kind": "template", "name": "title-4col", "layout": "L04",
     "slots": ["title", "col1", "col2", "col3", "col4"], "purpose": "Section title band over four equal columns.",
     "example": "examples/T02-title-4col.html"}
  ]
}
```

- IDs: `E` element, `C` component, `L` layout, `T` template, two digits, never reused after deletion. Themes are named (`blue`, `red-punk`).
- `name` is what HTML uses (`data-component="objective-row"`, `data-template="title-4col"`). The ID is what people use ("make C03's badge smaller").
- `rev` changes on every library change (`lib snapshot` sets it).
- Only the UI agent edits `library.json`, the CSS files and `examples/`. Everyone else reads them.

### Theme files

```css
/* themes/blue.css */
[data-theme="blue"] {
  --color-primary: #0b5394;
  --font-heading: "Montserrat", "Apple SD Gothic Neo", sans-serif;
  /* … every token in library.json "tokens" … */
}
[data-theme="blue"] .bg-cover   { /* background treatment */ }
[data-theme="blue"] .bg-content { /* … */ }
```

Every theme defines **every** token. `@font-face` rules for theme fonts go in the theme file with relative URLs into `fonts/`.

### Layouts

Recurring arrangements get a named class with `grid-template-areas`, so the arrangement is readable as text:

```css
.layout-3band {            /* three bands: 2:1 / 1:2 / 1:1:1 */
  display: grid; gap: var(--gap);
  grid-template-rows: 1fr 1fr 1fr;
  grid-template-columns: repeat(6, 1fr);
  grid-template-areas: "a a a a b b" "c c d d d d" "e e f f g g";
}
```

One-off arrangements use the generic rows primitive and layout variables:

```html
<div class="l-rows">
  <div class="l-row" style="--cols: 2fr 1fr">…</div>
  <div class="l-row" style="--cols: 1fr 1fr 1fr">…</div>
</div>
```

Gaps and outer padding come only from tokens, so pages differ only in proportions. Inline `style` may set **only the variables listed in `layout_vars`**.

### Example fragments

Each element, component and template has one fragment in `examples/`: plain HTML using only library classes, with realistic placeholder copy. `lib sheet` assembles the sheets from these fragments, and producers copy them as a starting point. A fragment must render correctly inside any theme.

### LIBRARY.md

```markdown
# Library

<!-- generated:catalog — rewritten by `lib sheet` / `lib check`; do not edit by hand -->
| ID | Kind | Name | Purpose | Slots / fits | Example |
…
<!-- /generated:catalog -->

## Principles
Short rules the UI agent wrote for this library (spacing rhythm, when to use which emphasis, icon style).

## Precedents
- 2026-12-09 #0007 (s04/r02-b): dense tables may use C07 `table-compact` variant; do not create new table styles.
```

Precedents record every verdict that should guide later verdicts. Keep each to one line with the request number.

### UI_LOG.md

Append only. One entry per change or verdict:

```markdown
## 2026-12-09T10:15:00+09:00 · rev 20261209T101500 · request #0007
- action: generalize C07 (added `--density: compact`)
- why: s04 needs 9 rows; existing table overflowed
- affects: s04/r02-b (rebuild), s06 selected (now differs from library)
```

## 3. Roles

| Role | Lifetime | Does | Never does |
|---|---|---|---|
| **Orchestrator** | Whole session | Talks with the user, asks the setup questions, writes briefs, starts rounds for pages and sheets, forwards UI requests, reads new `UI_LOG.md` entries after each round and reports them | Edits the library; judges UI requests |
| **UI agent** | Kept for the session if the host allows; can be replaced at any time | The **only writer** of the library: adds themes, creates/updates/deletes elements, components, layouts and templates, integrates references, answers UI requests, applies selected sheet patches, runs `lib check` | Writes page drafts; asks the user directly |
| **Producer** | One task | Writes one page draft, one sheet draft (as a patch), or one reference analysis | Edits the library |

The UI agent keeps no memory between tasks. Every task starts by reading `library.json`, `LIBRARY.md` (principles and precedents) and the end of `UI_LOG.md`. Its judgment stays consistent because it follows the recorded precedents.

Neither the UI agent nor producers ask the user directly. When they need a decision, they write the question into their request answer or `REPORT.md` and stop; the orchestrator asks the user.

How agents are started, and which model plays which role, is decided by the host environment and the user. `drafter.json` → `ui_agent` only records the user's choice.

## 4. Creating the first library

Run by the UI agent (prompt: `drafter lib prompt init`).

1. With references: read every `references/<name>/ANALYSIS.md` and `facts.json`. Without references: read every page brief and the workspace rules.
2. Define the token contract (`library.json` → `tokens`) and one theme per consistent style. When references disagree on token values, make separate themes instead of averaging them. Components are shared across themes.
3. Define elements, then components from them, then layouts, then templates. Prefer few, general items over many specific ones. Every item gets an example fragment.
4. **Decide style values directly.** Values the references do not show clearly (exact colors, sizes, spacing, radii, which similar font) are decided by you and not marked as guesses and not asked about. This is deliberate: the user should not spend attention on template setup.
5. **Check resources that must exist.** For each font a theme names, there must be a file in `library/fonts/` or an installed system font (`lib check` verifies). If a required font or a file the user said to use is missing, do not substitute silently: write it under "Needs from user" in `UI_LOG.md` and report it. The orchestrator asks the user to provide it or approve a substitute.
6. Do not copy photos, illustrations, logos or icons from references into the library. Draw equivalent shapes with CSS/SVG and use neutral placeholders for photos.
7. The very first build needs no snapshot. Every later change starts with `drafter lib snapshot --reason "…"`.
8. `drafter lib sheet` (assembles and builds all sheets), then `drafter lib check` until exit 0. Log the result in `UI_LOG.md`.

The orchestrator then tells the user where the library can be seen (the gallery's Library space) and moves on. **There is no approval step.** The user may later ask for changes.

## 5. Library check in page builds

With `checks.library` = `"warn"` (default when the library is enabled), `build` warns when a page:

- has no `data-template`, or uses a `data-template` / `data-component` name not in `library.json`;
- has content inside a template slot that is not marked with `data-component`;
- writes literal colors, font families or font sizes in `page.css` or inline styles instead of tokens;
- uses an inline `style` with anything other than the `layout_vars`;
- links styles other than `library/library.css` and its own `page.css`.

Warnings do not fail the build. They are the trigger for a UI request.

## 6. UI requests and verdicts

When a producer's build has library warnings it cannot fix by using existing items:

1. The producer runs `drafter lib request <page> <attempt> --reason "<what the page needs and why>"`. This writes `library/requests/<NNNN>.md` (warnings, reason, the producer's wish) and sets the attempt's meta `status` to `needs-ui`. The producer stops and reports "waiting for UI request #NNNN".
2. Delivery: if the host lets agents message each other, the producer tells the UI agent the request number directly. Otherwise the orchestrator passes only the request number to the UI agent, without judging it.
3. The UI agent (prompt: `drafter lib prompt answer <NNNN>`) reads the request, the draft source and the precedents, and answers with **exactly one** action:

| Action | Meaning | UI agent does |
|---|---|---|
| `use` | An existing item fits. | Names the item(s) and how to use them. |
| `generalize` | An existing item almost fits; widen it so it serves this and future pages. | Snapshots, edits the item (rules in §7), updates its example, names it. |
| `define` | A new item is needed. | Snapshots, adds the item with an example fragment, names it. |
| `exception` | The user's request genuinely needs a one-off design outside the library. | Allows it; `lib answer` records it in the attempt's `meta.exceptions` with the reason. |

   Record it with `drafter lib answer <NNNN> --action <action> --note "…" [--items C03,E05]`. This appends the answer to the request file, adds a `UI_LOG.md` entry, and sets the attempt back to `pending`. Add a precedent line to `LIBRARY.md` when the verdict should guide later requests.
4. The producer follows the answer, rebuilds, and reports completion to the orchestrator. Individual requests are not reported to the orchestrator.
5. When a build has no library warnings, the UI agent is not involved at all.

## 7. Changing the library

- **Themes are add-only.** To change a theme, copy it to a new name (`drafter theme add red-punk --from blue`) and edit the copy. Pages built with the old theme keep it.
- **Elements, components, layouts and templates** may be created, updated or deleted by the UI agent's judgment. Before any change: `drafter lib snapshot --reason "…"` (copies the library to `.history/<stamp>/` and bumps `rev`). After it: `drafter lib sheet` and `drafter lib check`, then a `UI_LOG.md` entry.
- **During a round** (any page round still has pending or needs-ui attempts): only additions take effect immediately (new items, new variants of an item). Changes to or deletions of existing items are queued in `UI_LOG.md` under "Deferred" and applied when the round ends.
- Deleting an item still used by a selected page: do not delete; mark it `"deprecated": true` in `library.json` and say which pages use it.
- **Old drafts keep their look.** Every build also writes `out/standalone.html` with the library inlined and records `meta.library_rev`. Selected pages whose `library_rev` differs from the current one are flagged in the gallery; nothing is rebuilt automatically. Before `deck build`, the orchestrator asks whether to rebuild them.

## 8. Sheets (the Library space)

Sheets are pages that show the library. They live in `library/sheets/<sheet>/` and appear in the gallery's **Library** space.

| Sheet ID | Shows | In the gallery |
|---|---|---|
| `tpl01`… | Templates, each with example components in its slots | Emphasized |
| `cmp01`… | Components grouped by kind (one sheet per group if needed) | Emphasized |
| `thm01` | Themes side by side: color swatches, type scale, backgrounds | Collapsed |
| `elm01` | Element catalog | Collapsed |

- Every item on a sheet carries its ID label, so the user can point at it.
- `drafter lib sheet` assembles each sheet's **base draft** (`r00-a`) from the example fragments. The UI agent does not draw sheets by hand, so sheets always match the CSS.

### Changing items through sheet rounds

Requests to change library items ("C03: smaller badge, tighter title") go through the orchestrator like any page:

1. The orchestrator asks how many drafts and which agents (suggest `round_defaults`), unless the user already said.
2. `drafter round new cmp01 --target C03 [--target E05] --slots N`. Each slot gets the current library plus an empty `lib-patch/` folder.
3. Sheet producers write their proposal **only** in `lib-patch/` (changed CSS rules and changed example fragments for the target items). The build renders the sheet with library + patch. Other items must not change.
4. The user selects one draft. The UI agent then applies it: `drafter lib apply cmp01 <attempt>` (snapshot, merge, rev bump, sheet rebuild, check), and logs it. During a page round, apply after the round ends.

## 9. Themes over time

- When a new theme is added and the user did not say where to use it, the orchestrator asks at the start of the next round: "Use the new theme `red-punk` for all work from now on?" A yes sets `drafter theme default red-punk`; the round records its theme in meta.
- When the default theme changes, the orchestrator **must ask** about already-selected pages: (1) only the page being worked on, (2) every selected page, or (3) none. For the pages chosen, it creates new variant attempts that only switch `data-theme` (`drafter round new <page> --variant theme-red-punk --from <selected attempt> --theme red-punk`). Existing drafts are never edited.
- An explicit user instruction always wins over these defaults.
