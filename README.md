# pdf-drafter

[한국어](README.ko.md)

An agent skill for drafting paged PDFs (slide decks, portfolios, posters, A4 documents) **one page at a time, through rounds of competing drafts**.

- Each page is plain HTML at a fixed size.
- Each round produces several drafts from the same brief, for example from different models or with different layout ideas.
- You compare them in a local gallery, pick one or leave feedback, and go again.
- Selected drafts are assembled into one PDF.

It works with **Claude Code, Codex and Antigravity**. All state lives in your project folder, so any agent, or you, can pick up where another left off.

## Requirements

- macOS 11 or later
- Xcode Command Line Tools (`xcode-select --install`). These provide `python3` (3.9 or later) and `swiftc`.

Nothing else. Pages are rendered by macOS WebKit through a small Swift helper, compiled from source on first use. No Chrome, Node, pip packages or network access are needed while building.

## Install

```bash
npx skills add jaewonE/pdf-drafter -g
```

Choose the agents you use when prompted. To update later, run `npx skills update -g`.

To install without Node:

```bash
git clone https://github.com/jaewonE/pdf-drafter.git ~/.agents/skills/pdf-drafter
ln -s ~/.agents/skills/pdf-drafter ~/.claude/skills/pdf-drafter            # Claude Code
ln -s ~/.agents/skills/pdf-drafter ~/.gemini/config/skills/pdf-drafter     # Antigravity
# Codex reads ~/.agents/skills directly
```

## Setup example

A complete first run, from a fresh Mac to the first drafts.

**1. Check the Command Line Tools** (they provide `python3` and `swiftc`):

```bash
xcode-select -p || xcode-select --install
```

**2. Install the skill** for every agent you use:

```bash
npx skills add jaewonE/pdf-drafter -g -a claude-code codex antigravity -y
```

**3. Verify.** The first run compiles the WebKit renderer (about 10 seconds):

```bash
python3 ~/.agents/skills/pdf-drafter/scripts/drafter.py doctor
```
```
ok   macOS 11+                          macOS 26.6
ok   python3 >= 3.9                     3.9.6
ok   swiftc                             …/swiftc
ok   drafter-render helper              ~/Library/Caches/pdf-drafter/<hash>/drafter-render
all requirements met
```

**4. Start a project.** Open your agent in an empty folder and describe the document:

```bash
mkdir ~/work/pitch-deck && cd ~/work/pitch-deck
claude        # or: codex, agy
```

> Use pdf-drafter to make a 16:9 pitch deck in English: s01 cover, s02 problem, s03 solution. Brand color #2F5BEA, font Pretendard (the files are in ~/Fonts).

Or just say:

> Set up the gallery.  *(Korean: 갤러리 세팅해줘)*

Either way the agent runs the whole setup. It asks for anything it cannot infer (page size, title, pages), then asks two questions in order:

1. **Gallery mode:** live (recommended; Select, Feedback and Export work in the page) or file (read-only; those buttons copy a sentence for the agent).
2. **Round setup:** how many drafts per round and who makes each one. The agent first checks which agent CLIs are installed and logged in on your Mac (`drafter.py agents`) and proposes a mix such as `a: Anthropic Claude Sonnet (claude)`, `b: OpenAI GPT sol (codex)`, `c: Google Gemini flash (agy)`, all at reasoning effort **medium** unless you choose otherwise.

Your answers apply to all later work unless you ask otherwise. The workspace then looks like this:

```
pitch-deck/
├── drafter.json        size 1920×1080, deck "main" = s01, s02, s03
├── state.json
├── shared/styles/      tokens.css (your colors and fonts), base.css
├── shared/fonts/       copied font files
├── rules/              format rules the drafts must follow
└── pages/s01 … s03/    BRIEF.md, refs/, attempts/
```

**5. First round and review:**

> Make 3 drafts of s02.

> Open the gallery.

The agent fills each slot, checks that every build passes, and opens the gallery. Pick a draft with *Select* or leave a note with *Feedback*, then ask for the next round or the PDF.

## Use

Talk to your agent in the project folder:

> Set up the gallery.

> Let's make a 16:9 pitch deck here with pdf-drafter: cover, problem, solution, demo, closing.

> Make 3 drafts of the problem page.

> Open the gallery.

> Next round from r01-b, with my gallery feedback.

> Select r02-a for s02.

> Build the PDF and copy it to Downloads.

The agent runs the bundled script, which you can also run yourself:

```bash
python3 ~/.agents/skills/pdf-drafter/scripts/drafter.py status
```

## Example

`examples/minimal` is a two-page workspace with briefs, three drafts and selections. Run `build --all`, `gallery --open` and `deck build` inside it.

## Gallery

During setup the agent asks which gallery mode you want (live is recommended) and how many drafts each round should have, made by which agents. Saying "open the gallery" always opens the **live gallery** in your default browser (`serve --open`, a local server on 127.0.0.1); the agent also gives you the file `_gallery/index.html`. Several projects can have live galleries open at once.

- **Live** (the URL): *Select* and *Feedback* save immediately. **Export ▾** saves a PDF of the deck, a Zip of the selected images, or a Zip of every version's images; a macOS save dialog asks where each time.
- **File** (`_gallery/index.html`): read-only, shown by a "File mode · read-only" badge next to the title. Select, Feedback and Export look disabled; hover them for an explanation, click them to copy a sentence to paste to your agent. The PDF can always be built by the agent or with `drafter.py export pdf` / `deck build`, with or without the gallery.

Layout: group tabs on top, with **Present** and **Export** at the right end. The page list is in the left sidebar, and the settings (sort, thumbnail size, language, mode) are fixed at the bottom of the sidebar. Each draft has HTML, image (2x) and report views.

Viewer keys:
- ← / →: previous or next draft
- ↑ / ↓: the round above or below, always opening its first draft
- Esc: close

## Workspace layout

```
drafter.json      settings: page size, groups, checks, decks
state.json        selections, feedback, in-place edit history
shared/           your design tokens, base CSS, fonts
rules/            your written format rules (producers read them)
pages/<id>/       BRIEF.md, refs/, attempts/rRR-x/ (index.html, page.css, assets/, out/)
decks/            assembled PDFs and archive
_gallery/         generated gallery
```

## Principles

- Drafts are never overwritten. Every revision is a new attempt with a recorded parent. In-place edits happen only when you ask for them, and a snapshot is saved first.
- Visual review is yours. Agents pass automatic checks (size, overflow, minimum font size, embedded fonts, no network) and leave the looking to you.
- The skill does not launch agents. It writes a self-contained prompt for each draft slot, and your agent or environment decides who produces it.

## License

GPL-3.0. See [LICENSE](LICENSE).
