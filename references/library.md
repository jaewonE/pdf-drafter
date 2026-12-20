# Design library

A workspace can keep a **design library**: the one place where its visual style is defined. Page drafts are assembled from it instead of styling each page from scratch. The library is built from the user's references ([references.md](references.md)) or, without references, from the briefs.

Command prefix below: `drafter` = `python3 "<skill>/scripts/drafter.py"` (Windows: `py -3 "<skill>/scripts/drafter.py"`).

A library is either **local** (it lives in one workspace; sections 1–10 describe it) or **shared** (one original on this computer, used by several projects through pinned copies). Sections 1–10 hold for both; §11 says what is different for a shared one.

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

Each element, component and template has one fragment in `examples/`: plain HTML using only library classes, with realistic placeholder copy. `lib sheet` assembles the sheets from these fragments, and producers copy them as a starting point. A fragment must render correctly inside any theme. A template's fragment is either a whole `<section class="page …" data-template="…">` or only its `data-template` root; on the sheet that root becomes the `.page` element, and `data-theme` is set to the draft's theme.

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
| **Orchestrator** | Whole session | Talks with the user, asks the setup questions, writes briefs, starts rounds for pages and sheets, starts the UI agent once and registers its address, relays a UI request only when no address exists, asks the user what the UI agent needs, reads new `UI_LOG.md` entries after each round and reports them | Edits the library or writes files in it; judges UI requests |
| **UI agent** | **The whole session**, started once when the library is built; not closed between tasks; replaced only when it stops responding, its context grows too large or the user asks | The **only writer** of the library: adds themes, creates/updates/deletes elements, components, layouts and templates, integrates references, answers UI requests, applies selected sheet patches, runs `lib check` | Writes page drafts; asks the user directly |
| **Producer** | One task (including any wait for a UI answer) | Writes one page draft, one sheet draft (as a patch), or one reference analysis; sends its UI requests to the UI agent; reports to the orchestrator once, when done | Edits the library |

The files are the UI agent's memory; its conversation is only a cache. A new UI agent reads `library.json`, `LIBRARY.md` (principles and precedents) and the recent `UI_LOG.md` entries before its first task. A UI agent that is kept running starts each task with `drafter lib log --since-last --reader ui` (entries it has not seen, for example after a replacement) and re-reads `library.json` only when `rev` changed since its last task. Its judgment stays consistent because it follows the recorded precedents, not its recollection.

### Messages and the request queue

- **Addresses.** If the host lets agents message each other, the orchestrator registers the UI agent: `drafter roster set ui <address> --contact "<command with {address} and {message}>"`. The roster lives in `.drafter/roster.json` (session data, not part of the workspace's settings). Slot prompts and UI prompts print the contact. Producers give their own address with `lib request --reply-to <address>`.
- **Queue.** `library/requests/` is the queue: `drafter lib queue` lists unanswered requests, oldest first. A message to the UI agent is only a doorbell. At every task the UI agent answers **every** queued request in number order, so messages that arrive while it is busy are never lost or reordered.
- **Who tells whom.**

| Event | Sender → receiver | Message |
|---|---|---|
| Producer needs a library change | producer → UI agent | `UI request #N` (falls back to the orchestrator when no UI address is registered) |
| Request answered | UI agent → producer (`reply-to`) | `UI request #N answered: <action>`; without `reply-to`, to the orchestrator |
| Draft done | producer → orchestrator | one line, including the UI request numbers it used |
| Library built, round closed, sheet applied | UI agent → orchestrator | one line: what changed, new rev, open warnings, "Needs from user" |
| A decision belongs to the user | UI agent → orchestrator | "Needs from user: …"; the producer keeps waiting |
| No answer in time (`lib wait` timeout) | producer → orchestrator | `UI request #N unanswered` |

- **Waiting.** After sending a request, the producer runs `drafter lib wait N` (returns as soon as the answer is appended; prints it). On a timeout it runs it again, up to three times, then reports `UI request #N unanswered` to the orchestrator and keeps waiting. A message from the UI agent may arrive first; either way the producer reads the answer from the request file.

Neither the UI agent nor producers ask the user directly. When they need a decision, they write the question into their request answer or `REPORT.md` and stop; the orchestrator asks the user.

How agents are started, and which model plays which role, is decided by the host environment and the user. `drafter.json` → `ui_agent` only records the user's choice.

## 4. Creating the first library

Run by the UI agent (prompt: `drafter lib prompt init`).

1. With references: read every `references/<name>/ANALYSIS.md` and `facts.json`. Without references: read every page brief and the workspace rules.
2. Define the token contract (`library.json` → `tokens`) and one theme per consistent style. When references disagree on token values, make separate themes instead of averaging them. Components are shared across themes.
3. Define elements, then components from them, then layouts, then templates. Prefer few, general items over many specific ones. Every item gets an example fragment.
4. **Decide style values directly.** Values the references do not show clearly (exact colors, sizes, spacing, radii, which similar font) are decided by you and not marked as guesses and not asked about. This is deliberate: the user should not spend attention on template setup.
5. **Check resources that must exist.** Every font a theme names must be a local file in `library/fonts/` with an `@font-face` rule, so PDFs embed it normally. A system font (installed but not in `library/fonts/`) is written into PDFs as Type 3 outlines and warns on every page. So when a theme uses a font that is not a local file, or a required font or a file the user said to use is missing, do not substitute silently: write it under "Needs from user" in `UI_LOG.md` ("provide font files for X, or accept system fonts as Type 3 outlines") and report it. The orchestrator asks the user. If the user accepts system fonts, the orchestrator sets `checks.type3_fonts` to `"allow-outlines"` and the warning stops. Do not copy font files from the system into the library.
6. Do not copy photos, illustrations, logos or icons from references into the library. Draw equivalent shapes with CSS/SVG and use neutral placeholders for photos.
7. The very first build needs no snapshot. Every later change starts with `drafter lib snapshot --reason "…"`.
8. `drafter lib sheet` (assembles and builds all sheets), then `drafter lib check` until exit 0. Log the result in `UI_LOG.md`, and list every warning `lib check` still prints: exit 0 with warnings is not a clean result. Report open warnings in your reply.
9. You may look at the rendered sheets you built (`library/sheets/*/attempts/r00-a/out/page.png`) when you judge it useful. `visual_review` and `ui_visual_review` do not apply to your own sheets.

The orchestrator then tells the user where the library can be seen (the gallery's Library space) and moves on. **There is no approval step.** The user may later ask for changes.

## 5. Library check in page builds

With `checks.library` = `"warn"` (default when the library is enabled), `build` warns when a page:

- has no `data-template` on `.page`, uses a `data-template` or `data-component` name not in `library.json`, or nests another `data-template` inside `.page`;
- has content (text or element without `data-component`) inside a `[data-slot]` that is not itself marked with `data-component`;
- writes literal colors (hex, color functions, or CSS color keywords), font families or font sizes in `page.css`, `<style>` blocks or inline `style` instead of tokens (`var(...)` / `calc(...var(...)...)`);
- uses an inline `style` with any CSS property other than `layout_vars`;
- links a stylesheet other than `library/library.css` and its own `page.css`, uses `@import` in `page.css` or `<style>`, or contains unparseable CSS rules (`invalid-css`).

This list is complete: `build` warns about nothing else under `library`. Warnings do not fail the build. They are the trigger for a UI request.

## 6. UI requests and verdicts

When a producer's build has library warnings it cannot fix by using existing items:

1. The producer runs `drafter lib request <page> <attempt> --reason "<what the page needs and why>" [--reply-to <its address>]`. This writes `library/requests/<NNNN>.md` (warnings, reason, the producer's wish, reply-to) and sets the attempt's meta `status` to `needs-ui`.
2. Delivery (§3, Messages): the producer messages the UI agent `UI request #N` using the contact in its prompt, then waits with `drafter lib wait N`. Without a registered UI agent, it sends the same line to the orchestrator, which relays only the number. Request numbers may be written `7` or `0007`.
3. The UI agent (prompt: `drafter lib prompt answer <N>`, which it runs itself) answers the whole queue in order (`drafter lib queue`). For each request it reads the request, the draft source and the precedents, and answers with **exactly one** action:

| Action | Meaning | UI agent does |
|---|---|---|
| `use` | An existing item fits. | Names the item(s) and how to use them. |
| `generalize` | An existing item almost fits; widen it so it serves this and future pages. | Snapshots, edits the item (rules in §7), updates its example, names it. |
| `define` | A new item is needed. | Snapshots, adds the item with an example fragment, names it. |
| `exception` | The user's request genuinely needs a one-off design outside the library. | Allows it; `lib answer` records it in the attempt's `meta.exceptions` with the reason. |

   Record it with `drafter lib answer <NNNN> --action <action> --note "…" [--items C03,E05]`. This appends the answer to the request file, adds a `UI_LOG.md` entry, and sets the attempt back to `pending`. Add a precedent line to `LIBRARY.md` when the verdict should guide later requests.
   After `lib answer`, it tells the producer (`reply-to`) `UI request #N answered: <action>`.
4. The producer follows the answer, rebuilds, and reports completion to the orchestrator, naming the request numbers it used. Individual requests are not reported to the orchestrator by anyone.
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
| `tpl01`… | One template per sheet at full page size, with example components in its slots | Emphasized |
| `cmp01`… | Components grouped by kind (one sheet per group if needed) | Emphasized |
| `thm01` | Themes side by side: color swatches, type scale, backgrounds | Collapsed |
| `elm01` | Element catalog | Collapsed |

- A template sheet looks exactly like a page made from that template: no scaling, sheet title or label. The gallery shows the item's ID and name (`T07 · content-2col`) in the Library tile, the sidebar and the viewer title.
- On the other sheets every item carries its ID label. Either way the user can point at an item by its ID.
- Overflow and the other page checks apply to a template sheet at its real size.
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

## 10. Checks (exact rules enforced by code)

### `drafter lib check` (`library.py`, `sheets.py`)

Errors (exit 1; `library.css` and `LIBRARY.md` are not regenerated while errors remain):

1. **Catalog schema (`library.json`):** `format_version` must be `1`; `rev` (string), `items` (list of objects), `themes` (object), `tokens` (list), `layout_vars` (list) must exist; `default_theme` must be a key in `themes`.
2. **Item IDs and names:** Each item must have `kind` in `element | component | layout | template`, a unique `id` matching `E\d{2}`, `C\d{2}`, `L\d{2}` or `T\d{2}`, and a unique `(kind, name)` pair with kebab-case `name` (`[a-z0-9]+(?:-[a-z0-9]+)*`).
3. **CSS files and class registration:** `elements.css`, `components.css` and `layouts.css` must exist and parse without CSS syntax errors. Every `element`, `component` and `layout` item's `class` must appear in a selector in its corresponding CSS file. Conversely, any class in those files starting with the reserved prefix (`el-` in `elements.css`, `c-` in `components.css`, `layout-` in `layouts.css`) must be registered on an item in `library.json`.
4. **Example fragments:** Every `element`, `component` and `template` (and any `layout` that sets `example`) must point to an existing file `library/examples/<ID>-<name>.html`.
   - `element`, `component`, `layout`: the fragment must use the item's `class`.
   - `component`: the fragment must have `data-component="<name>"`.
   - `template`: its `layout` must reference a `layout` item in `library.json`; the fragment must use that layout's `class`, include `data-template="<name>"`, and define `data-slot` attributes matching `item.slots` (and matching `layout.areas` when `areas` is set).
5. **Themes and token contract:** Each theme name must be kebab-case and its `file` must resolve inside `library/themes/` and parse cleanly. The theme's `[data-theme="<name>"]` rule must define every token listed in `library.json` → `tokens` with a non-empty value other than `initial`.
6. **Theme `@font-face` files:** Every local (non-`http:`, non-`data:`) `url(...)` in a theme's `@font-face` `src` must resolve to an existing file inside `library/fonts/`.
7. **Theme font availability:** Every non-generic, non-`var(...)`, non-`initial` font family referenced by a `--font-*` token in any theme that is not declared by a local `@font-face` in `library/fonts/` is probed in the headless browser; any font that is neither local nor installed on the system is an **error**.
8. **Required files:** Every workspace-relative path in `library.json` → `required_files` must exist inside the workspace.
9. **Library sheets (`check_sheets`):** For each sheet group (`tpl`, `cmp`, `thm`, `elm`), every sheet's base draft `r00-a` must have a passing build with no `sheet_overflow`, its `meta.library_rev` must equal `catalog.rev`, the `data-sheet-item` marks in `index.html` must match `meta.sheet_items`, and the union of `sheet_items` across sheets in that group must match the non-deprecated items (or themes) in `library.json`.

Warnings / info (exit 0):

- **System font not in `library/fonts/`:** A `--font-*` font that is installed on the host OS but not a local `@font-face` file in `library/fonts/` produces a **warning** (advising to provide a font file in `library/fonts/` or run `config set checks.type3_fonts allow-outlines`). When `checks.type3_fonts` is `"allow-outlines"`, this is downgraded to **info**.

### Page build `library` check (`library_checks.py`, `check.js`)

Runs on non-sheet page drafts when `library.enabled` is true and `checks.library` is `"warn"`. Findings are warnings (never fail `build`; matching `meta.exceptions` turn individual findings into `info`):

| Kind | Trigger |
|---|---|
| `template` | `.page` has no `data-template`, uses an unregistered template name, or contains a nested `[data-template]` |
| `component` | Any `[data-component]` uses a name not in `library.json` |
| `slot-content` | A `[data-slot]` (without `data-component` itself) contains non-empty text or a child element without `data-component` |
| `stylesheet` | A `<link rel="stylesheet">` points to anything other than `library/library.css` or `page.css`, or `page.css` / `<style>` contains `@import` |
| `inline-style` | An inline `style="…"` sets any CSS property not listed in `library.json` → `layout_vars` |
| `literal-color` | A color property (or `--*` custom property) in `page.css`, `<style>` or inline `style` uses a hex color, color function (`rgb`/`rgba`/`hsl`/`hsla`/`hwb`/`lab`/`lch`/`oklab`/`oklch`/`color`), or CSS color keyword (verified with `CSS.supports("color", word)`) outside `var(...)`/`calc(...var(...)...)` |
| `literal-font` | `font-family`, `font` or `--font-*` in `page.css`, `<style>` or inline `style` uses a non-token value |
| `literal-font-size` | `font-size` or `--size-*` in `page.css`, `<style>` or inline `style` uses a literal size or `0` outside tokens |
| `invalid-css` | A CSS block in `page.css` or `<style>` cannot be parsed |

## 11. Shared libraries

One original, many projects. Each project works with a copy of one release, so a change made for one project never alters another project's pages until that project updates.

```
~/.pdf-drafter/libraries/<name>/     # PDF_DRAFTER_HOME changes the location; never inside the skill folder
├── drafter.json                     # "kind": "library", page size
├── references/
├── library/                         # the original, laid out as in §2
├── releases/<rev>/                  # finished versions; never edited
└── usage/                           # past pages that used the library, saved as examples

<project>/
├── drafter.json                     # "library": {"enabled": true, "source": {"name": "navy", "release": "<rev>"}}
├── library/                         # copy of that release; nobody edits it
└── ui-requests/                     # this project's UI requests, answers and UI_LOG.md
```

### Choosing local or shared

- **Shared:** the style will be used again (a company template, a series of decks). One library has one page size and one token list. Differently styled libraries stay separate; items are not mixed between libraries.
- **Local:** a one-off design, or work whose template must not be reused elsewhere.

### Getting one

| Situation | Do |
|---|---|
| A shared library fits | `drafter lib use <name>` in the project |
| Build a new shared one | `drafter lib create <name> --size …`, add references there (`ref add`, `ref prep`), give the UI agent `lib prompt session` + `init` **run with `--workspace <library>`**, name the project whose briefs it should read; after its first release, run `lib use <name>` in the project and give the same UI agent the project's own `lib prompt session`, so it knows both folders |
| A project already has a good local library | `drafter lib adopt <name> --from <project>` copies it and makes the first release. The project is not changed; run `lib use <name>` there to switch it (its old `library/` is moved to `.drafter/library-backup/`) |

### Changing it

- Edits happen only in the original: `lib snapshot` → change → `lib sheet` → `lib check` → `lib release`. One session edits at a time: `lib snapshot --by <who>` marks the library as being edited and `lib release` clears the mark. `--take-over` continues an edit that another session abandoned; only the orchestrator decides that, after checking that the session is gone.
- `rev` changes when an edit **starts**. A release is the finished, checked state of that `rev`, and a page's `meta.library_rev` names the release it was built with.
- A UI request in a project adds to the original directly (then `lib update` in the project). One-off designs are an `exception`, not an item.
- Items, examples, principles and precedents must stay general: no project names, product names or real copy.

### Updating a project

- `drafter lib update` is always deliberate. It prints added, changed and removed items and the selected pages that now differ. Nothing is rebuilt. Before `deck build`, the usual question applies (§7): rebuild them or keep their look.
- While a round is running, an update that only adds is applied at once; one that changes or removes items is refused. `--allow-changes` is for the case where the user agreed.
- `lib update --to <release>` also goes back to an earlier release.
- `lib check` in a project verifies that the copy is untouched. If it is not, restore it with `lib use <name> --release <rev>`; a wanted change belongs in the original.

### Usage examples

Selecting a page in a project records it once in the library's `usage/`: project, page, attempt, title, release, theme, template, components, plus the page image and HTML of that moment. The purpose is to see later what real pages made with this library look like (`drafter lib usage [--item C36]`, or the library's gallery).

- **It is a record, not tracking.** Unselecting, editing, moving or deleting the project changes nothing here. "Recorded" means "was used once", never "is in use now".
- Producers and the UI agent may study examples for structure. Never copy their text, numbers or images into other work.
- The examples contain the project's real content. They are never part of a release. For confidential work turn recording off (`drafter config set library.record_usage false`); `drafter lib usage remove <id>` deletes one.
