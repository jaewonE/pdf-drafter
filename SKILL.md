---
name: pdf-drafter
description: Draft fixed-size pages (slides, portfolio sheets, posters, A4 documents) as HTML one page at a time, run rounds of several competing drafts per page, compare them in a local gallery, record the user's picks and feedback, and assemble the selected drafts into a PDF. Use when the user wants to build a deck, portfolio, or other paged PDF through iterative drafts ("make 3 drafts of page 2", "next round with my feedback", "select r03-a", "build the PDF", "open the gallery", "갤러리 열어줘", "set up the gallery", "갤러리 세팅해줘"), or mentions pdf-drafter, a drafter.json workspace, or attempt IDs like r02-b. Also use it to make pages follow the style of a template or reference the user provides (images, PDF, HTML, PowerPoint; for example "use this template's style", "이 레퍼런스 스타일로"), to change the design library's themes, components or templates ("C03 badge smaller", "switch to a red theme"), and to share one library between projects ("use the navy library", "share this template", "공용 라이브러리로 등록해줘"). macOS and Windows.
---

# pdf-drafter

Iterative page drafting: **brief → round of drafts → gallery review → select → deck PDF**.
Every page is HTML at a fixed size, rendered to PDF by a headless Chromium browser (Chrome, Edge or Chromium) on macOS or Windows. All state lives in the user's workspace folder, so any agent (or a person) can continue the work. Design libraries can be shared between workspaces; each project then holds its own checked copy.

## Paths

`<skill>` is the folder containing this SKILL.md. Run every command as:

```bash
python3 "<skill>/scripts/drafter.py" <command> [args]      # macOS / Linux
py -3 "<skill>/scripts/drafter.py" <command> [args]        # Windows
```

Always call through the Python launcher (`python3`, or `py -3` on Windows; never rely on execute bits). Commands that the tool prints for you (prompts, gallery lines) already contain the exact interpreter and paths: run them as printed. Use forward slashes and double quotes in paths on every OS. In PowerShell, put `& ` before a command that starts with a quoted path (`& "C:/…/python.exe" "…/drafter.py" build …`); Git Bash and cmd run printed commands as they are. Commands find the workspace by walking up from the current folder to `drafter.json`. Add `--json` for machine-readable output. Exit codes: 0 ok, 1 checks failed, 2 usage or environment error, 3 `lib wait` timed out.

## Ground rules

1. **Orchestrator, UI agent, producers.** You (talking with the user) write briefs, `shared/` and `rules/`. Draft HTML is written by producers, one attempt folder each: subagents if your environment has them, otherwise you do each slot yourself, one at a time, from its `PROMPT.md`. The design library (`library/`) is written only by the **UI agent** ([references/library.md](references/library.md) §3); without subagents, you play the UI agent from its prompts (`lib prompt …`), one task at a time.
   **The UI agent stays for the whole session.** Start it once, when the library is built, keep it running until the user's work on this workspace ends, and give every later library task to the same agent. It is not "finished" between tasks, so host rules that close finished agents do not apply to it; the same holds for a producer waiting on a UI request. Replace it when it stops responding, when the user asks, or **between rounds when its context has grown**: after it built a whole library, or after it looked at about ten images. A new UI agent loses nothing, because its state is in `library/`. Never replace it while a request is open.
   **Keep contexts small.** Every other agent gets one task (one analysis, one draft, one check) and is closed when it reports. Hand over files (`ANALYSIS.md`, `BRIEF.md`, `REPORT.md`), not conversations or image folders. An agent looks at ten images at most, starting from an overview sheet ([references/references.md](references/references.md) §2). Ask for reports of a few lines; details stay in files.
   **Producers and the UI agent talk directly** when the host lets agents message each other: register the UI agent's address with `roster set ui <address> --contact "<how to message it>"` right after starting it; `round new` then writes that contact into every slot prompt. A producer sends its UI request to the UI agent, the UI agent answers the producer, and the producer reports to you once, when its draft is done. You relay a request number only when no address exists. You never write prompt files into `library/`.
2. **Never overwrite a draft.** Revisions are new attempts (`round new`). Only when the user explicitly asks to edit a draft *in place*, run `inplace` first (it snapshots the current state), then edit.
3. **The user does visual review.** Do not open rendered PNG/PDF images of page drafts unless `drafter.json` has `"visual_review": "agent"`. Pass automatic checks (`build` exit 0) and let the user look in the gallery. (`visual_review` covers page drafts; `ui_visual_review` covers the round-end comparison of drafts with the library. The UI agent may look at the library sheets it builds when it judges it useful.)
4. **When something is ambiguous or needs a judgment, ask the user.** Do not guess facts: ask about real values, implementation status, names, privacy, and the scope of vague instructions. Quote the user's own words verbatim in the brief. Producers and the UI agent never ask the user; they write questions down and you ask, batched.
   **One exception:** library style values (colors, sizes, spacing, radii, a similar font) are decided without asking and without "estimated" marks, so template setup does not consume the user's attention. Missing resources (a font that is not installed, a file the user said to use) are not style values: ask for them.
5. **Delegation follows the host.** How to launch subagents and which models to use is decided by the user or the host instructions (AGENTS.md, CLAUDE.md, …), not by this skill.
6. **Four setup questions, in this order, right after `init`** (skip any the user already answered; save each answer; tell the user that **unless they ask otherwise, these settings apply to all later work**):
   1. **Gallery mode.** Recommend *live* (a local server; Select, Feedback and Export save directly from the page). *File* mode opens `_gallery/index.html` directly and is **read-only**: those buttons only copy a sentence to paste to the agent. Save with `drafter.json` → `"gallery_mode": "live" | "file"`.
   2. **Round setup.** First run `agents` to see which CLIs (Claude Code, Codex, Antigravity) are really installed, which model families they offer and whether they are logged in; only offer what is usable, mixing providers when possible. Name every option as **provider + model family + CLI, without a version number**, copying the labels `agents` prints, e.g. `a: Anthropic Claude Sonnet (claude)`, `b: OpenAI GPT Sol (codex)`, `c: Google Gemini Hydrogen (agy)`. Never offer a bare provider ("Claude", "Codex") or a version the user did not ask for. State that **a family means its latest version at run time, and the reasoning effort is medium** unless the user names another version or effort. Ask how many drafts per round and which producer per slot. Save with `defaults --slots N --producer a="…" …` using the labels, and keep a version or effort only when the user named it.
   3. **Style.** Run `lib list` first. If shared libraries with this page size exist, offer them; a chosen one (`lib use <name>`) settles this question. Otherwise ask whether the new style should be shared with later projects or stay in this one ([references/library.md](references/library.md) §11), and whether there is a template or references to follow (images, PDFs, HTML, PowerPoint/Keynote, or anything else). Yes → `ref add`, `ref prep`, analysis, then the UI agent builds the library ([references/references.md](references/references.md)). No, but a style-pack folder is registered (`pack source list`) → offer two or three packs that fit the brief ([references/references.md](references/references.md) §4). Otherwise the UI agent builds a minimal library from the briefs before round 1. Formats the skill does not prepare are analyzed by the agents directly; the skill adds no tools for them.
   4. **UI agent.** Which agent keeps the library consistent (options from `agents`, same wording, effort medium). Save with `config set ui_agent "…"`.
   After the library is built, tell the user where to see it (gallery → Library). **No approval step.**
   **Save what the user said, not what was suggested.** If an answer names something other than the offered options (a model, a theme color, a font, a mode), save the user's choice. Style wishes given during setup (a theme color, a font, "dark", …) are passed to the UI agent as fixed requirements of `lib prompt init`; after the library is built, check `theme list` and set `theme default` to match them. End the setup by running `config get` and showing the saved values (gallery mode, drafts per round, each slot's producer, UI agent, default theme) so the user can catch a mismatch.
   If a round is requested while `round_defaults` is still missing, ask question 2 then. **A setting the user states later (drafts per round, a slot's producer, the default theme, the gallery mode) becomes the new saved value** (`defaults`, `theme default`, `config set`), and you say so in one line, unless the user marks it as one-off ("this time only", "이번만"); one-off producers go to `round new --producer`.
7. **A shared library belongs to every project that uses it.** Its original is in `~/.pdf-drafter/libraries/<name>/`. Never edit a project's copy, never put project-specific names or text in the original, and never run `lib update` in a project other than the one being worked on. Do not delete or rename a shared library unless the user asks.
8. **Selection lives in `state.json`.** Use `select`, `feedback`, `unselect`; never hand-edit `state.json`.
9. **Models.** A producer or UI agent named by family ("Claude Sonnet", "GPT Sol", "Gemini Hydrogen") runs on that family's latest version with effort medium. Before launching one, run `agents resolve "<label>"`: it prints the CLI, the exact model ID to pass and the effort (`round new` also records this per slot). Use a specific version only when the user named it. Pass the resolved model and effort to whatever launches the agent (host instructions decide how, rule 5).

## Commands at a glance

| Goal | Command |
|---|---|
| Check requirements | `doctor` |
| New workspace here | `init --size 16:9 --title "…" [--lang en\|ko]` |
| Add / list pages | `page add s02 "Problem"` · `page list` |
| Available agents (CLI, model families, login) | `agents` |
| Round setup (count, producers) | `defaults` · `defaults --slots 3 --producer a="…" --producer b="…"` |
| Model to launch for a label | `agents resolve "Anthropic Claude Sonnet (claude)"` |
| Start a round | `round new s02 [--slots 3] [--direction a="…" --direction b="…"] [--producer b="…"] [--parent r01-b] [--ref r01-c]` |
| Variant of one draft | `round new s02 --variant full --from r02-a` |
| Slot instructions | `prompt s02 r02-b` |
| Build and check | `build pages/s02/attempts/r02-b` · `build --page s02` · `build --selected` |
| Overview | `status [s02]` |
| Select / feedback | `select s02 r02-b --note "…"` · `feedback add s02 r02-a "…"` · `feedback list --open` |
| In-place edit (user asked explicitly) | `inplace s02 r02-b --reason "<user's words>"` · `history s02 r02-b [--restore <time>]` |
| Deck PDF | `deck build [main] [--compress] [--copy-to ~/Downloads]` · `export pdf [--deck main] --out FILE.pdf` |
| Export | `export zip [--deck main] --out FILE.zip` (selected, 2x PNG) · `export zip --all --out FILE.zip` · `export png --selected --out DIR` · `export html s02/r02-b --out DIR` |
| Gallery | `serve --open` (live, default; run it in the background) · `gallery` (regenerate the static file) |
| Settings | `config get [key]` · `config set <key> <value>` (same keys as the gallery's ⚙ Settings page) |
| Style packs | `pack source add\|list\|remove DIR` · `pack list [--track ppt] [--text "…"]` · `pack show SLUG` · `ref add --pack SLUG` |
| References | `ref add <files…> [--name N] [--group]` · `ref prep [N]` · `ref crop N p01 --rect x,y,w,h` · `ref list` · `ref prompt N` |
| Library | `lib init` · `lib prompt session\|init\|answer N\|apply SHEET ID\|round-end` · `lib request PAGE ID --reason "…" [--reply-to ADDR]` · `lib wait N` · `lib queue` · `lib answer N --action use\|generalize\|define\|exception --note "…"` · `lib snapshot --reason "…"` · `lib sheet` · `lib check` · `lib apply SHEET ID` · `lib log --since-last [--reader ui]` |
| Shared libraries | `lib list` · `lib create NAME --size …` · `lib adopt NAME [--from DIR]` · `lib use NAME` · `lib update` (in a project) · `lib release --note "…"` (in the library) |
| Usage examples | `lib usage [--item C36]` · `lib usage add --selected` · `lib usage remove ID` |
| Agent addresses (this session) | `roster set ui <address> --contact "…"` · `roster` · `roster clear [ui]` |
| Themes | `theme add NAME [--from OLD]` · `theme list` · `theme default NAME` · `round new … --theme NAME` |
| Sheet round | `round new cmp01 --target C03 --slots N` |

**"Set up the gallery" / "갤러리 세팅해줘"** means: run the whole setup in the current folder (`doctor` → `init` → the four setup questions → library → open the gallery); ask for page size, title and pages if unknown. **"Open the gallery" / "갤러리 열어줘"** always means: open the **live** gallery (`serve --open`, background), whatever `gallery_mode` says, and give the file path too. If no `drafter.json` is found from the current folder, ask which workspace to open. When you open the gallery on your own initiative (after setup or a round), follow `gallery_mode` (absent = live). *live:* `serve --open` in the background; it reuses a server already running for this workspace (`serve --status` shows the URL, `serve --stop` stops it), and several workspaces can run side by side on different ports. Also give the user the file path `<workspace>/_gallery/index.html`. *file:* `gallery --open`, and mention that live mode enables the buttons. In file mode the page shows a "File mode · read-only" badge; interactive buttons look disabled, explain themselves on hover and copy a sentence on click. PDFs can always be built from the CLI (`deck build`, `export pdf`) in either mode.

When the user pastes a line starting with `pdf-drafter:` (copied from the read-only gallery), run the matching command; the second pasted line is the exact command.

Full options: [references/commands.md](references/commands.md). File formats: [references/config.md](references/config.md). Design library and roles: [references/library.md](references/library.md). Style references: [references/references.md](references/references.md).

## Workflow

1. **Start:** `doctor` → `init` → format rules in `rules/` → `page add` for each page → the four setup questions (gallery mode, round setup, style references, UI agent) → write each `BRIEF.md` → start the UI agent (kept for the session) and register it with `roster set ui …` → it builds the library (from the references, or from the briefs) → relay its "Needs from user" (for example fonts) → tell the user where the library is (no approval) → open the gallery according to `gallery_mode`.
2. **Round:** give every slot its own direction, so that the drafts are real alternatives (`round new --direction a="…"`; rules in [references/workflow.md](references/workflow.md) §3a). Decide the directions yourself from the brief. `round new` creates slot folders, `meta.json`, a self-contained `PROMPT.md` per slot, and a `## Round N` section in the brief (open gallery feedback is inserted verbatim). Fill in the round section, then hand each `PROMPT.md` to a producer. UI requests go between producers and the UI agent; producers report to you when done. When all slots are done, ask the UI agent to close the round once (`lib prompt round-end` says when there is nothing to close).
3. **Verify:** `status <page>`; every attempt must have `build` exit 0, `REPORT.md`, and meta `title`/`summary`. The gallery shows new builds on reload; report: gallery URL and file path, a table of attempts (ID, producer, direction, one-line idea, check result), and that visual review is the user's.
4. **Iterate:** the user picks a parent, leaves feedback in the gallery or in chat → next `round new --parent …`.
5. **Select:** `select` (or the user clicks *Select* in `serve` mode).
6. **Deliver:** `deck build` (optionally `--compress`, `--copy-to`) or `export pdf --out FILE`; the user can also use the gallery's Export button in live mode (it asks where to save).

Read before the first round: [references/workflow.md](references/workflow.md) (detailed steps, questions to ask, reporting), [references/brief-format.md](references/brief-format.md), and give producers [references/page-rules.md](references/page-rules.md) (the generated `PROMPT.md` already links it).

Problems: [references/troubleshooting.md](references/troubleshooting.md).

## Requirements

- macOS 11+ or Windows 10/11.
- Python ≥ 3.9 (macOS: the Command Line Tools' `python3` is enough; Windows: python.org installer, run with `py -3`).
- A Chromium browser for rendering: Google Chrome, Microsoft Edge (preinstalled on Windows) or Chromium. It runs headless with a temporary profile; it never opens a window and never touches the user's browser profile. The gallery itself opens in the user's default browser.
- No pip packages, Node or network access at build time. PDF handling uses the bundled pypdf (`scripts/drafter/_vendor/`).
- Optional, for presentation references: Microsoft PowerPoint, Keynote (macOS) or LibreOffice.
- `doctor` checks all of this and prints the exact fix.
