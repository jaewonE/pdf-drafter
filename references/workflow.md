# Workflow (orchestrator)

You are the orchestrator: the agent talking with the user. You plan, write briefs, hand slots to producers, verify, and report. You do not write draft HTML yourself unless no subagents are available, in which case you act as the producer for one slot at a time, following that slot's `PROMPT.md` exactly.

Command prefix below: `drafter` = `python3 "<skill>/scripts/drafter.py"`.

## 1. Starting a workspace

1. `drafter doctor`. If anything is missing, tell the user the exact fix it prints and stop.
2. Ask (once, batched): page size (16:9, A4, A4 landscape, Letter, or custom px), working title, gallery language (en/ko), and which deck(s) the pages belong to.
3. `drafter init --size … --title "…" --lang …` in the folder the user chose.
4. Design base, owned by the workspace:
   - `shared/styles/tokens.css`: colors, type scale, spacing as CSS variables.
   - `shared/styles/base.css`: page box (`.page` = exact size), fonts, shared components.
   - `shared/fonts/`: local font files (`@font-face` with relative URLs). No remote fonts.
   - `rules/`: written format rules every producer must follow (type roles, grid, color meaning, captions, sources). List them in `drafter.json` → `read_files`.
   If the user gives references (PDFs, screenshots, a brand guide), put them in a page's `refs/` or a `rules/refs/` folder and derive the rules from them. Ask when a rule is a matter of taste.
5. `drafter page add <id> "<title>"` for each page. IDs are a lowercase prefix plus two digits; the prefix is the group (`s01` slides, `t01` templates…). Set group labels in `drafter.json`.
6. Edit `drafter.json` → `decks` with the page order of each output PDF.
7. Ask the setup questions, **in this order**, one at a time or batched (skip what the user already said). End by stating: "Unless you ask otherwise, I will apply these settings to all later work."
   1. **Gallery mode** (recommend live):
      - *live*: a local server on 127.0.0.1 opened in the default browser. Select, Feedback and Export save directly from the page; Export asks where to save.
      - *file*: open `_gallery/index.html` directly. Read-only: those buttons only copy a sentence to paste to you. No background process.
      Save: set `"gallery_mode": "live"` or `"file"` in `drafter.json`.
   2. **Round setup:** first run `drafter agents`. It lists only CLIs found on PATH (claude = Anthropic Claude Code, codex = OpenAI Codex, agy = Google Antigravity) with their listed models and login state, plus a suggested mix. Offer only installed, logged-in agents (mark "login unknown" when it cannot be checked), prefer different providers across slots, and write every option as provider + model + CLI (e.g. `OpenAI GPT sol (codex)`, `Google Gemini flash (agy)`), never just "current model" or "pro". Say that the default reasoning effort is **medium** for every slot unless the user picks another. Ask for drafts per round and the producer of each slot. Save: `drafter defaults --slots 3 --producer a="…" --producer b="…" …`.
8. Open the gallery:
   - live: start `drafter serve --open` as a background process. If a server for this workspace is already running it is reused (`serve --status` prints its URL; `serve --stop` stops it). Other workspaces may run their own servers at the same time on other ports.
   - file: `drafter gallery --open`.
   In both cases tell the user the file path `<workspace>/_gallery/index.html` too. PDF builds never need the server.

## 2. Writing a brief (round 1)

Before writing, collect:
- **Facts from the user** (ask in one batch): real values for placeholders, what is implemented vs planned, names that may appear, whether screenshots are already anonymized, which common elements (header, footer, grid) stay.
- **Context from the workspace:** `rules/`, other pages' selected drafts (`drafter status`), so headers, spacing and tables stay consistent across pages.

Write `pages/<id>/BRIEF.md` following [brief-format.md](brief-format.md). Put content (copy, facts, structure) in the brief; keep producer prompts short.

## 3. Running a round

1. Slots and producers:
   - If the user said how many drafts and who produces each, use that for this round.
   - Otherwise use `drafter defaults` (the saved `round_defaults`).
   - If neither exists (setup question 2 was skipped; `round new` exits 2 and says so), ask it now: how many drafts per round, and which agent/model (and effort) produces each slot. State explicitly: "Unless you ask otherwise, I will apply this setup to every later round." Save the answer: `drafter defaults --slots 3 --producer a="Claude Sonnet medium" --producer b="…" …`.
   - A later instruction that differs ("this time 5 drafts", "use Codex for b") applies to that round only (`round new --slots 5 --producer b="…"`), unless the user says to keep it; then update `defaults`.
2. `drafter round new <page> --slots N [--parent <id>] [--ref <id> …]`
   - Creates `attempts/rRR-a…`, copying the parent's source into each slot when `--parent` is given.
   - Appends a `## Round N` skeleton to the brief and moves open gallery feedback into it verbatim.
   - Writes `PROMPT.md` and a pending `meta.json` per slot.
3. Complete the round section: base and what to keep, the slot table (slot | producer | slot-specific instruction), user requests (verbatim, numbered), and anything that must not change.
4. Hand each slot's `PROMPT.md` to its producer (`drafter prompt <page> <attempt>` prints it). Producers work in parallel; each touches only its own attempt folder.
5. When producers finish: `drafter status <page>`.
   - Every attempt: `build` ok, `REPORT.md` present, `meta.json` title/summary/producer filled.
   - Check that requested removals are gone and requested copy is present (`grep` in `index.html`).
   - A failed slot stays as `failed`; do not delete it. Re-run or report it.
6. Report to the user (the live gallery picks up new builds on reload; run `drafter gallery` if you need to regenerate the file version):
   - the live gallery URL and the `_gallery/index.html` path,
   - a table: attempt, producer, one-line idea, check result (warnings included),
   - that you did not review images (unless `visual_review` is `agent`),
   - any change you made to `rules/` or `shared/` this round.

## 4. Revision rounds

- The user's pick becomes `--parent`. When they want elements of several drafts, choose one main parent and pass the others with `--ref`; say in the brief which element comes from which.
- If the user corrects an earlier instruction ("I meant the whole footer, not just the title block"), write that correction explicitly in the new round section.
- If an instruction applies to **every page** (a header format, a spacing rule), update `rules/` (and `shared/` if needed) first, then reference the rule in the brief. Ask whether already-selected pages should be updated; if yes, that is either a new round on those pages or an explicit in-place edit.

## 5. Selecting

- `drafter select <page> <attempt> [--note "<user's words>"]`, or the user clicks *Select* in the live gallery.
- File-mode gallery buttons copy a line such as `pdf-drafter: select p06 r07-a (note: …)` or `pdf-drafter: feedback p06 r07-a "…"`. When the user pastes one, run the matching command.

## 6. In-place edits (only on explicit request)

Use only when the user explicitly asks to change an existing draft without a new attempt ("fix it in place", "edit the selected one directly").

1. `drafter inplace <page> <attempt> --reason "<user's words>"` (snapshots the folder into `.history/`, hidden from the gallery).
2. Edit, then `drafter build <attempt>` until exit 0.
3. `drafter history <page> <attempt>` lists snapshots; `--restore <time>` rolls back (the current state is snapshotted first).

## 7. Delivering

- `drafter deck build [<deck>]`. It refuses when a page has no selection and lists them; ask the user, or use `--allow-unselected` only if they agree (latest attempt is used and reported).
- Previous deck files are archived automatically.
- `--compress` re-encodes images (smaller file, lossy). Use when the user needs a size limit.
- `--copy-to DIR` also copies the result (e.g. `~/Downloads`).
- `drafter export pdf [--deck NAME] --out FILE.pdf` builds the deck and writes it where the user wants it.
- `drafter export zip [--deck NAME] --out FILE.zip`: selected drafts as 2x PNG in deck order; `export zip --all --out FILE.zip`: every built version.
- In the live gallery the user can do the same with the Export button; it opens a macOS save dialog each time.
- `drafter export png --selected --out DIR` for loose slide images; `export html <page>/<attempt> --out DIR` for a single self-contained HTML file.

## 8. Asking questions

Ask the user, batched, whenever the answer changes the output: facts, scope of a vague instruction ("remove the bottom UI" — the title block or the whole footer?), whether a common rule applies retroactively, deck order, and anything you would otherwise invent. Do not fill gaps with plausible content.
