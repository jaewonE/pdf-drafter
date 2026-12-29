# Workflow (orchestrator)

You are the orchestrator: the agent talking with the user. You plan, write briefs, hand slots to producers, verify, and report. When the workspace has a design library, a separate **UI agent** is its only writer and keeps pages consistent ([library.md](library.md) §3); you never edit the library yourself. You do not write draft HTML yourself unless no subagents are available, in which case you act as the producer for one slot at a time, following that slot's `PROMPT.md` exactly.

Command prefix below: `drafter` = `python3 "<skill>/scripts/drafter.py"` (Windows: `py -3 "<skill>/scripts/drafter.py"`).

## 1. Starting a workspace

1. `drafter doctor`. If anything is missing, tell the user the exact fix it prints and stop.
2. Ask (once, batched): page size (16:9, A4, A4 landscape, Letter, or custom px), working title, gallery language (en/ko), and which deck(s) the pages belong to.
3. `drafter init --size … --title "…" --lang …` in the folder the user chose.
4. Design base, owned by the workspace:
   - `shared/styles/tokens.css`: colors, type scale, spacing as CSS variables.
   - `shared/styles/base.css`: page box (`.page` = exact size), fonts, shared components.
   - `shared/fonts/`: local font files (`@font-face` with relative URLs). No remote fonts.
   - `rules/`: written format rules every producer must follow (type roles, grid, color meaning, captions, sources). List them in `drafter.json` → `read_files`.
   With a design library (setup question 3), the library replaces `shared/styles/` as the style source: leave `shared/` minimal and let the UI agent build `library/` ([library.md](library.md)). Page-specific material still goes in that page's `refs/`.
5. `drafter page add <id> "<title>"` for each page. IDs are a lowercase prefix plus two digits; the prefix is the group (`s01` slides, `t01` templates…). Set group labels in `drafter.json`.
6. Edit `drafter.json` → `decks` with the page order of each output PDF.
7. Ask the setup questions, **in this order**, one at a time or batched (skip what the user already said). End by stating: "Unless you ask otherwise, I will apply these settings to all later work."
   1. **Gallery mode** (recommend live):
      - *live*: a local server on 127.0.0.1 opened in the default browser. Select, Feedback and Export save directly from the page; Export asks where to save.
      - *file*: open `_gallery/index.html` directly. Read-only: those buttons only copy a sentence to paste to you. No background process.
      Save: set `"gallery_mode": "live"` or `"file"` in `drafter.json`.
   2. **Round setup:** first run `drafter agents`. It lists only CLIs found on PATH (claude = Anthropic Claude Code, codex = OpenAI Codex, agy = Google Antigravity) with their model families (no version numbers) and login state, plus a suggested mix. Offer only installed, logged-in agents (mark "login unknown" when it cannot be checked), prefer different providers across slots, and copy the printed labels: provider + model family + CLI, e.g. `Anthropic Claude Sonnet (claude)`, `OpenAI GPT Sol (codex)`, `Google Gemini Hydrogen (agy)`. Never offer a bare provider ("Claude", "Codex"), "default model", "current model" or a version the user did not ask for. Say that a family runs on **its latest version with reasoning effort medium** unless the user names a version or effort. Ask for drafts per round and the producer of each slot. Save the user's answer, not the suggestion: `drafter defaults --slots 3 --producer a="…" --producer b="…" …` (labels as printed; add a version or `effort high` only when the user said so).
   3. **Style references:** First run `drafter lib list`. If shared libraries with this page size exist, ask: "Use an existing library (`navy`, `retail`, …), or make a new style?" An existing one → `drafter lib use <name>`; the library is ready, skip the rest of this question and the library build in step 8. Otherwise ask: "Do you have a template or references whose style this work should follow (images, PDFs, HTML, PowerPoint/Keynote, or anything else)?" and "Should this style be shared with later projects, or stay in this one?" Either way the workspace uses a design library ([library.md](library.md) §11 for shared, `drafter lib init` for local).
      - Yes → `drafter ref add <files…> [--name …]`, `drafter ref prep`, then analysis and integration ([references.md](references.md)). Formats other than the four prepared ones are analyzed by the agents directly.
      - No, and `drafter pack source list` shows a usable source → offer two or three style packs that fit the brief, each with one line of reason and its preview path ([references.md](references.md) §4). A chosen pack is a reference like any other: `drafter ref add --pack <slug>`. Without a registered source do not bring packs up; if the user asks for them, explain that they need a downloaded pack folder.
      - No to both → the UI agent builds a minimal library from the briefs before round 1 (step 8).
   4. **UI agent:** which agent keeps the library consistent (use the `drafter agents` options, same wording as question 2, latest version and effort medium by default). Save: `drafter config set ui_agent "…"`.
   Then confirm what was saved:
   - Any answer outside the offered options (another model, a version, a theme color, a font, a mode) is saved as the user said it.
   - Style wishes from the setup (theme color, font, light/dark, …) go into the UI agent's `lib prompt init` task as fixed requirements. After the library is built, run `drafter theme list`; if the default theme does not match the wish, set it with `drafter theme default <name>` (or ask the UI agent to add the theme first).
   - Run `drafter config get` and show the saved values in your setup summary: gallery mode, drafts per round, the producer of each slot, UI agent and default theme. Fix any mismatch before the first round.
8. Build the library (right after setup when references were given; after the briefs exist when not). With an existing shared library there is nothing to build: start the UI agent with `drafter lib prompt session` only, run in the project, so it can answer requests. For a new shared library, follow [library.md](library.md) §11 "Getting one". Start **one** UI agent and keep it for the whole session (rule 1 of SKILL.md):
   - Its first message is `drafter lib prompt session` (standing instructions: how it receives tasks) followed by the task `drafter lib prompt init`. Pass the printed text directly; do not save prompts as files in `library/` (if your host needs a file, write it under `.drafter/prompts/`).
   - If the host gives agents addresses, register it: `drafter roster set ui <address> --contact "<command that messages it, with {address} and {message}>"` (Herdr example: `--contact 'hc send {address} "{message}"'`). Do it before the first round, so slot prompts carry the contact.
   - Later tasks are one-line messages to the same agent: `UI request #N`, `round end`, `apply cmp01 r02-b`. The agent runs the matching `drafter lib prompt …` itself.
   - If the agent stops responding or the user asks, start a new one with the same two prompts (without `init`), register its new address, tell every producer that is still working or waiting the new contact line (`drafter prompt <page> <attempt>` prints it), send the new agent `UI request #N` for any open request (`drafter lib queue`), and continue.
   If the UI agent reports contrast problems in a library that is already in use, ask the user whether to change those colors; name the color pairs and say that every page made from the library later will look different. Do not let the UI agent change them without that answer.
   Before `init`, run the reference analysts (`drafter ref prompt <name>`, one per reference, in parallel; skip them for one small reference: the UI agent analyzes it). When `init` finishes, tell the user the library is in the gallery's **Library** space. **Do not ask the user to approve it**; move on. Relay any "Needs from user" items and ask the user. A theme font that is not a local file in `library/fonts/` is always such an item: ask the user to provide font files, or to accept system fonts (`drafter config set checks.type3_fonts allow-outlines`; the PDF then keeps them as Type 3 outlines without a warning).
9. Open the gallery:
   - live: start `drafter serve --open` as a background process. If a server for this workspace is already running it is reused (`serve --status` prints its URL; `serve --stop` stops it). Other workspaces may run their own servers at the same time on other ports.
   - file: `drafter gallery --open`.
   In both cases tell the user the file path `<workspace>/_gallery/index.html` too. PDF builds never need the server.

## 2. Writing a brief (round 1)

Before writing, collect:
- **Facts from the user** (ask in one batch): real values for placeholders, what is implemented vs planned, names that may appear, whether screenshots are already anonymized, which common elements (header, footer, grid) stay.
- **Context from the workspace:** `rules/`, other pages' selected drafts (`drafter status`), so headers, spacing and tables stay consistent across pages.

Write `pages/<id>/BRIEF.md` following [brief-format.md](brief-format.md). Put content (copy, facts, structure) in the brief; keep producer prompts short.

## 3. Running a round

0. Before the round:
   - Read new library activity: `drafter lib log --since-last` (prints `UI_LOG.md` entries you have not read and moves your cursor).
   - If a theme was added since the last round and the user has not said where to use it, ask: "Use the new theme `<name>` for all work from now on?" A yes: `drafter theme default <name>`, and then ask about selected pages ([library.md](library.md) §9). Pass `--theme` to `round new` when the round should use a non-default theme.
1. Slots and producers:
   - If the user said how many drafts and who produces each, use that, and **save it as the new default** (`drafter defaults …`) unless they marked it as one-off ("this time only", "이번만"). Tell the user in one line: "Saved as the default for later rounds: a = …, b = …".
   - Otherwise use `drafter defaults` (the saved `round_defaults`).
   - If neither exists (setup question 2 was skipped; `round new` exits 2 and says so), ask it now: how many drafts per round, and which agent/model (and effort) produces each slot. State explicitly: "Unless you ask otherwise, I will apply this setup to every later round." Save the answer: `drafter defaults --slots 3 --producer a="Anthropic Claude Sonnet (claude), effort medium" --producer b="…" …`.
   - Only a one-off instruction ("this time 5 drafts", "use Codex for b just this round") stays out of the defaults: `round new --slots 5 --producer b="…"`. The same rule holds for the default theme and the gallery mode: a stated change is saved (`theme default`, `config set gallery_mode`) unless it is marked one-off.
   - Models: a label without a version means the family's latest version, effort medium. `round new` resolves each slot (`resolved` in its output, in `meta.json` and in the brief's slot table); launch each producer with that model ID and effort. To check one label by hand: `drafter agents resolve "<label>"`. If a slot cannot be resolved (CLI missing, unknown family), the output says why: ask the user, do not pick another model yourself.
2. Decide one direction per slot (§3a), then `drafter round new <page> --slots N --direction a="…" --direction b="…" [--parent <id>] [--ref <id> …]`
   - Writes each direction into the slot table of the brief.
   - Creates `attempts/rRR-a…`, copying the parent's source into each slot when `--parent` is given.
   - Appends a `## Round N` skeleton to the brief and moves open gallery feedback into it verbatim.
   - Writes `PROMPT.md` and a pending `meta.json` per slot.
3. Complete the round section: base and what to keep, the slot table (slot | producer | slot-specific direction; every slot filled), user requests (verbatim, numbered), and anything that must not change.
4. Hand each slot's `PROMPT.md` to its producer (`drafter prompt <page> <attempt>` prints it). Producers work in parallel; each touches only its own attempt folder. **One agent, one attempt:** start a new producer for every slot and every round, and close it when its report is in. What the next one needs is in the brief, `--parent` and `REPORT.md`, not in the old conversation. Tell each producer its own address for replies if the host has one (the prompt asks for it in `lib request --reply-to`). Do not tell producers to report UI waits to you: the prompt already says whom to tell.
5. UI requests run between the producer and the UI agent ([library.md](library.md) §6). You are involved only when:
   - no UI agent address is registered: relay the request number as a one-line message (`UI request #N`); do not judge it and do not write prompt files;
   - a producer reports "UI request #N unanswered" (`lib wait` timed out): check the UI agent; if it is gone or stuck, replace it (step 8 of §1) and send it `UI request #N`;
   - the UI agent reports "Needs from user": ask the user, then pass the answer back to the UI agent;
   - with a shared library: the UI agent reports that `lib update` was refused because existing items changed (ask the user whether to take the changes now, `--allow-changes`, or after the round), or that another session is editing the library (check whether that session still runs; only if it is gone, tell the UI agent to use `--take-over`).
   Producers that wait for an answer are still working: do not close them.
6. When producers finish: `drafter status <page>`.
   - Every attempt: `build` ok, `REPORT.md` present, `meta.json` title/summary/producer filled.
   - Check that requested removals are gone and requested copy is present (`grep` in `index.html`).
   - A failed slot stays as `failed`; do not delete it. Re-run or report it.
   - Collect "Questions" from each `REPORT.md` and ask the user in one batch.
7. Close the round once, for all pages of the round: run `drafter lib prompt round-end`. If it prints "nothing to do" (no UI requests, deferred changes or new items since the last close), skip the UI agent. Otherwise send the UI agent `round end`. Then `drafter lib log --since-last` and include the library changes in your report.
8. Report to the user (the live gallery picks up new builds on reload; run `drafter gallery` if you need to regenerate the file version):
   - the live gallery URL and the `_gallery/index.html` path,
   - a table: attempt, producer, direction, one-line idea, check result (warnings included; contrast `info` that comes from the library is not a problem of the draft),
   - that you did not review images (unless `visual_review` is `agent`),
   - any change you made to `rules/` or `shared/` this round, and the library changes from `UI_LOG.md` (items added or changed, exceptions allowed, library warnings still open). Selected pages built with an older library are listed by `status`, `select` and `deck build`; mention them when present.

## 3a. Directions: making the drafts of a round differ

All slots share one library and one brief, so without a direction they tend to come out alike and the user has nothing to choose between. You set the directions from the brief; do not ask the user for them.

Vary these four things:

| Item | Examples |
|---|---|
| **Composition** | Which template; what is read first, second, third |
| **Density** | A few large things, or everything visible at once |
| **Emphasis** | A big number, a sentence, a picture, a table |
| **Form of the data** | Which chart or diagram: bars, a slope, a timeline, a flow, a matrix |

Colors, fonts and tokens belong to the library and are never a direction. Every direction must respect the library's `Signature` and `Avoid`.

| Round | Rule |
|---|---|
| No parent | Any two slots differ in **at least two** of the four items |
| With `--parent` | What the user wants to keep is fixed. Within what is open, slots differ in **at least one** item |
| Narrow request ("only make the badge smaller") | Do not force a difference. Write `same request, compare producers` for every slot |
| The user named the directions | Use them as said |

Write one concrete sentence per slot, something a producer can draw:
- Good: `one dominant figure, evidence in a thin strip below; low density`
- Not enough: `bolder`, `more modern`, `option B`

The content does not change with the direction: every draft carries the same copy and facts. Whatever the brief requires, every direction keeps: if the page must compare two values, each draft shows that comparison as a readable chart or table, and only its form, size or place differs. Before starting the round, read each direction against the brief's Goal and Done when; rewrite one that would push a required item into a footnote. If the content allows only one sensible form, vary the reading order and density instead of inventing a chart.

`drafter status <page>` lists slots whose direction is still empty. Sheet rounds may use `--direction` too, but do not need it.

## 4. Revision rounds

- The user's pick becomes `--parent`. When they want elements of several drafts, choose one main parent and pass the others with `--ref`; say in the brief which element comes from which.
- If the user corrects an earlier instruction ("I meant the whole footer, not just the title block"), write that correction explicitly in the new round section.
- If an instruction applies to **every page** (a header format, a spacing rule), update `rules/` (and `shared/` if needed) first, then reference the rule in the brief. Ask whether already-selected pages should be updated; if yes, that is either a new round on those pages or an explicit in-place edit.

## 4b. Library sheet rounds

The user may ask to change library items, in chat or as gallery feedback on a sheet ("C03: smaller badge").
1. Ask how many drafts and which agents, suggesting `round_defaults`, unless the user already said.
2. `drafter round new <sheet> --target C03 [--target …] --slots N`, then hand out the prompts like a page round.
3. When the user selects a sheet draft, send the UI agent `apply <sheet> <attempt>` (it runs `drafter lib prompt apply <sheet> <attempt>` itself). If a page round is running, do it when that round ends.
4. Report the new library rev and which selected pages now differ from the library.

For a shared library, sheet rounds run in the library workspace (`--workspace <library>`), not in the project. After the apply and `lib release`, ask the user whether to update this project now.

## 5. Selecting

- `drafter select <page> <attempt> [--note "<user's words>"]`, or the user clicks *Select* in the live gallery.
- With a shared library, selecting also saves the page (image, HTML, item names) as a usage example in the library folder on this computer. Tell the user once per project, at the first selection, and that `config set library.record_usage false` turns it off. If the user calls the work confidential, turn it off before the first selection.
- File-mode gallery buttons copy a line such as `pdf-drafter: select p06 r07-a (note: …)` or `pdf-drafter: feedback p06 r07-a "…"`. When the user pastes one, run the matching command.

## 6. In-place edits (only on explicit request)

Use only when the user explicitly asks to change an existing draft without a new attempt ("fix it in place", "edit the selected one directly").

1. `drafter inplace <page> <attempt> --reason "<user's words>"` (snapshots the folder into `.history/`, hidden from the gallery).
2. Edit, then `drafter build <attempt>` until exit 0.
3. `drafter history <page> <attempt>` lists snapshots; `--restore <time>` rolls back (the current state is snapshotted first).

## 7. Delivering

- Before building, `drafter status --library` lists selected pages built with an older library rev. If there are any, ask the user whether to rebuild them with the current library (a rebuild may change their look).
- `deck build` never re-renders selected drafts that were built with another engine (for example WebKit drafts from pdf-drafter 2.x); it merges their existing PDFs and lists them. Ask the user whether to rebuild them with the current engine (`deck build --rebuild-engine`); a rebuild may change line breaks and spacing.
- `drafter deck build [<deck>]`. It refuses when a page has no selection and lists them; ask the user, or use `--allow-unselected` only if they agree (latest attempt is used and reported).
- Previous deck files are archived automatically.
- `--compress` applies lossless compression only (compressed streams, duplicate objects removed). To make a deck much smaller, shrink the images in the drafts (`drafter image fit`) and rebuild.
- `--copy-to DIR` also copies the result (e.g. `~/Downloads`).
- `drafter export pdf [--deck NAME] --out FILE.pdf` builds the deck and writes it where the user wants it.
- `drafter export zip [--deck NAME] --out FILE.zip`: selected drafts as 2x PNG in deck order; `export zip --all --out FILE.zip`: every built version.
- In the live gallery the user can do the same with the Export button; it opens a save dialog each time (or a browser download where no dialog is available).
- `drafter export png --selected --out DIR` for loose slide images; `export html <page>/<attempt> --out DIR` for a single self-contained HTML file.

## 8. Asking questions

**Default principle: when something is ambiguous or needs a judgment, ask the user** (batched, through you; producers and the UI agent never ask the user directly).

**The one exception:** style values for the library (colors, sizes, spacing, radii, choosing a similar font) are decided by the analysts and the UI agent without asking and without marking them as guesses, so the user does not spend attention on template setup. Missing resources are not style values: if a required font or file is not available, ask the user to provide it.

Ask the user, batched, whenever the answer changes the output: facts, scope of a vague instruction ("remove the bottom UI" — the title block or the whole footer?), whether a common rule applies retroactively, deck order, and anything you would otherwise invent. Do not fill gaps with plausible content.
