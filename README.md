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

## Use

Talk to your agent in the project folder:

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

`_gallery/index.html` opens straight from disk and is read-only. Its *Select* and *Feedback* buttons copy a line for you to paste to your agent. `serve --open` starts a local server at 127.0.0.1, where the same buttons write directly to `state.json`.

The gallery also has:
- HTML / image / report views for each draft
- parent and child navigation between drafts
- a presentation mode
- an English or Korean interface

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
