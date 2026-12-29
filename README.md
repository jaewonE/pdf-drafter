# pdf-drafter

[한국어](README.ko.md)

An agent skill for drafting paged PDFs (slide decks, portfolios, posters, A4 documents) **one page at a time, through rounds of competing drafts**.

- Each page is plain HTML at a fixed size.
- Each round produces several drafts from the same brief, for example from different models or with different layout ideas.
- You compare them in a local gallery, pick one or leave feedback, and go again.
- Selected drafts are assembled into one PDF.

It works with **Claude Code, Codex and Antigravity**. All state lives in your project folder, so any agent, or you, can pick up where another left off.

## Requirements

- macOS 11 or later, or Windows 10/11 (**Windows support is experimental** until it is verified on real machines).
- Python 3.9 or later. macOS: the Command Line Tools' `python3` (`xcode-select --install`) is enough. Windows: the python.org installer; run commands with `py -3`.
- A Chromium browser: Google Chrome, Microsoft Edge (preinstalled on Windows) or Chromium. Pages are rendered by it headless, with a temporary profile and no window; your own browser profile is never used.

Nothing else: no Node, pip packages or network access while building. PDF merging and checks use the bundled [pypdf](https://pypi.org/project/pypdf/). Optional: PowerPoint, Keynote (macOS) or LibreOffice to read presentation references. Run `drafter.py doctor` to check everything.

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

> Set up the gallery.

> Let's make a 16:9 pitch deck here with pdf-drafter: cover, problem, solution, demo, closing.

> Make 3 drafts of the problem page.

> Open the gallery.

> Next round from r01-b, with my gallery feedback.

> Select r02-a for s02.

> Build the PDF and copy it to Downloads.

The agent runs the bundled script, which you can also run yourself:

```bash
python3 ~/.agents/skills/pdf-drafter/scripts/drafter.py status      # macOS
py -3 "%USERPROFILE%/.agents/skills/pdf-drafter/scripts/drafter.py" status   # Windows
```

## Style references and settings

Add a reference image, PDF, local HTML or presentation with `ref add` and prepare it with `ref prep` (split grid sheets with `ref crop --grid CxR`). Use the resulting page images and extracted facts to build a shared library of themes, elements, components and templates. Open **Library** in the gallery to review the generated sheets.

Register a local style catalog with `pack source add <folder>`, browse it with `pack list` and copy a pack with `ref add --pack <slug>`. Use `ref add <images…> --name N --group` for an ordered image set. Preparation creates `overview.png` for three or more pages.

Open **⚙ Settings** to change view preferences and, in live mode, save workspace settings (including font embedding checks for system fonts). File mode copies a command for workspace changes.

## Example

`examples/minimal` contains a one-page draft and its design library. Run `lib sheet`, `build --all`, `gallery --open` and `deck build` inside it.

## Gallery

During setup the agent asks about gallery mode, draft count and slot assignments, style references, and who should maintain the library. Agents are chosen by model family, such as Claude Sonnet, GPT Sol or Gemini Neon: the latest version is used, at effort medium, unless you name another. A setting you change later is saved for the following rounds unless you say it is for this time only. Opening the gallery uses the saved mode. Live is the default and runs on 127.0.0.1. Several projects can have live galleries open at once.

- **Live** (the URL): *Select* and *Feedback* save immediately. **Export ▾** saves a PDF of the deck, a Zip of the selected images, or a Zip of every version's images; a save dialog asks where each time (where none is available, the browser downloads the file).
- **File** (`_gallery/index.html`): read-only, shown by a "File mode · read-only" badge next to the title. Select, Feedback and Export look disabled; hover them for an explanation, click them to copy a sentence to paste to your agent. The PDF can always be built by the agent or with `drafter.py export pdf` / `deck build`, with or without the gallery.

Switch between **Slides** and **Library** at the top. The left sidebar lists pages or sheets and has a **⚙ Settings** button at the bottom. Open a draft to view its HTML, image (2x), and report. For library drafts, the HTML opens with the styles saved at build time. The viewer can also load the current styles.

Below the feedback box, **About this draft** shows its description, producer, theme and parent, and explains each check warning or error. Scroll down there to shrink the preview (to half size at most) and see more; scroll back up to restore it.

Viewer keys:
- ← / →: previous or next draft
- ↑ / ↓: the round above or below, always opening its first draft
- Esc: close

## Workspace layout

```
drafter.json      settings: page size, groups, checks, decks
state.json        selections, feedback, in-place edit history
library/          design catalog, themes, components, templates, sheets
references/       supplied style references and prepared pages
shared/           design tokens, base CSS and fonts for legacy workspaces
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

Bundled third-party code in `scripts/drafter/_vendor/` keeps its own license: pypdf 6.21.4 (BSD-3-Clause, `_vendor/pypdf/LICENSE`) and typing_extensions 4.16.0 (PSF-2.0, `_vendor/typing_extensions.LICENSE`). See `_vendor/README.md`.

## Draft checks and directions (4.1)

Builds warn about low text contrast and Korean words split across lines. Run `lib sheet` and `lib check` to record library contrast in `library/contrast.json`. Pages show known library color issues as info.

Use `round new --direction a="…"` to set a direction for each slot. `status <page>` reports empty directions in an open multi-slot round. New libraries include `Signature` and `Avoid` sections, checked by `lib check` once the library has items.

## Shared libraries (4.0)

A design library can live once on your computer (`~/.pdf-drafter/libraries/<name>/`, or `PDF_DRAFTER_HOME`) and be used by several projects. `lib create` or `lib adopt` makes one, `lib release` publishes a finished version, and a project pins a copy with `lib use <name>`; `lib update` moves it to a newer release on purpose, so another project's change never alters your pages. Selecting a page saves it as a usage example in the library (turn off with `config set library.record_usage false`). Projects without a shared library work as before. See `references/library.md` §11 and `references/commands.md`.
