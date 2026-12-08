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

## 2. Writing a brief (round 1)

Before writing, collect:
- **Facts from the user** (ask in one batch): real values for placeholders, what is implemented vs planned, names that may appear, whether screenshots are already anonymized, which common elements (header, footer, grid) stay.
- **Context from the workspace:** `rules/`, other pages' selected drafts (`drafter status`), so headers, spacing and tables stay consistent across pages.

Write `pages/<id>/BRIEF.md` following [brief-format.md](brief-format.md). Put content (copy, facts, structure) in the brief; keep producer prompts short.

## 3. Running a round

1. Decide slots with the user: how many drafts, and which producer (model/agent) per slot if the environment offers a choice. If the user gave no instruction, propose the previous round's setup and confirm.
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
6. `drafter gallery` and report to the user:
   - gallery path (or `drafter serve --open` for live buttons),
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
- `drafter export png --selected --out DIR` for slide images; `export html <page>/<attempt> --out DIR` for a single self-contained HTML file.

## 8. Asking questions

Ask the user, batched, whenever the answer changes the output: facts, scope of a vague instruction ("remove the bottom UI" — the title block or the whole footer?), whether a common rule applies retroactively, deck order, and anything you would otherwise invent. Do not fill gaps with plausible content.
