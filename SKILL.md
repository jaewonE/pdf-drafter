---
name: pdf-drafter
description: Draft fixed-size pages (slides, portfolio sheets, posters, A4 documents) as HTML one page at a time, run rounds of several competing drafts per page, compare them in a local gallery, record the user's picks and feedback, and assemble the selected drafts into a PDF. Use when the user wants to build a deck, portfolio, or other paged PDF through iterative drafts ("make 3 drafts of page 2", "next round with my feedback", "select r03-a", "build the PDF", "open the gallery"), or mentions pdf-drafter, a drafter.json workspace, or attempt IDs like r02-b. macOS only.
---

# pdf-drafter

Iterative page drafting: **brief → round of drafts → gallery review → select → deck PDF**.
Every page is HTML at a fixed size, rendered to PDF by macOS WebKit. All state lives in the user's workspace folder, so any agent (or a person) can continue the work.

## Paths

`<skill>` is the folder containing this SKILL.md. Run every command as:

```bash
python3 "<skill>/scripts/drafter.py" <command> [args]
```

Always call through `python3` (never rely on execute bits). Commands find the workspace by walking up from the current folder to `drafter.json`. Add `--json` for machine-readable output. Exit codes: 0 ok, 1 checks failed, 2 usage or environment error.

## Ground rules

1. **Orchestrator vs producer.** You (talking with the user) write briefs, `shared/` and `rules/`. Draft HTML is written by producers, one attempt folder each: subagents if your environment has them, otherwise you do each slot yourself, one at a time, from its `PROMPT.md`.
2. **Never overwrite a draft.** Revisions are new attempts (`round new`). Only when the user explicitly asks to edit a draft *in place*, run `inplace` first (it snapshots the current state), then edit.
3. **The user does visual review.** Do not open rendered PNG/PDF images unless `drafter.json` has `"visual_review": "agent"`. Pass automatic checks (`build` exit 0) and let the user look in the gallery.
4. **Do not guess facts.** Ask the user about real values, implementation status, names, privacy. Quote the user's own words verbatim in the brief.
5. **Delegation follows the host.** How to launch subagents and which models to use is decided by the user or the host instructions (AGENTS.md, CLAUDE.md, …), not by this skill.
6. **Selection lives in `state.json`.** Use `select`, `feedback`, `unselect`; never hand-edit `state.json`.

## Commands at a glance

| Goal | Command |
|---|---|
| Check requirements | `doctor` |
| New workspace here | `init --size 16:9 --title "…" [--lang en\|ko]` |
| Add / list pages | `page add s02 "Problem"` · `page list` |
| Start a round | `round new s02 --slots 3 [--parent r01-b] [--ref r01-c]` |
| Variant of one draft | `round new s02 --variant full --from r02-a` |
| Slot instructions | `prompt s02 r02-b` |
| Build and check | `build pages/s02/attempts/r02-b` · `build --page s02` · `build --selected` |
| Overview | `status [s02]` |
| Select / feedback | `select s02 r02-b --note "…"` · `feedback add s02 r02-a "…"` · `feedback list --open` |
| In-place edit (user asked explicitly) | `inplace s02 r02-b --reason "<user's words>"` · `history s02 r02-b [--restore <time>]` |
| Deck PDF | `deck build [main] [--compress] [--copy-to ~/Downloads]` |
| Export | `export png --selected --out DIR` · `export html s02/r02-b --out DIR` |
| Gallery | `gallery` (static file) · `serve --open` (live: buttons write selections and feedback) |

When the user pastes a line starting with `pdf-drafter:` (copied from the read-only gallery), run the matching command; the second pasted line is the exact command.

Full options: [references/commands.md](references/commands.md). File formats: [references/config.md](references/config.md).

## Workflow

1. **Start:** `doctor` → `init` → write `shared/styles/tokens.css`, `base.css`, fonts in `shared/fonts/`, and format rules in `rules/` from the user's references → `page add` for each page → write each `BRIEF.md`.
2. **Round:** `round new` creates slot folders, `meta.json`, a self-contained `PROMPT.md` per slot, and a `## Round N` section in the brief (open gallery feedback is inserted verbatim). Fill in the round section, then hand each `PROMPT.md` to a producer.
3. **Verify:** `status <page>`; every attempt must have `build` exit 0, `REPORT.md`, and meta `title`/`summary`. Rebuild the gallery (`gallery`) and report: gallery path, a table of attempts (ID, producer, one-line idea, check result), and that visual review is the user's.
4. **Iterate:** the user picks a parent, leaves feedback in the gallery or in chat → next `round new --parent …`.
5. **Select:** `select` (or the user clicks *Select* in `serve` mode).
6. **Deliver:** `deck build`, optionally `--compress` and `--copy-to`.

Read before the first round: [references/workflow.md](references/workflow.md) (detailed steps, questions to ask, reporting), [references/brief-format.md](references/brief-format.md), and give producers [references/page-rules.md](references/page-rules.md) (the generated `PROMPT.md` already links it).

Problems: [references/troubleshooting.md](references/troubleshooting.md).

## Requirements

macOS 11+, Xcode Command Line Tools (`xcode-select --install`), which provide `python3` ≥ 3.9 and `swiftc`. No Chrome, Node, pip packages, or network access at build time. The WebKit renderer is compiled from source on first use into `~/Library/Caches/pdf-drafter/`.
