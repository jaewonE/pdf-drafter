# BRIEF.md format

One brief per page: `pages/<id>/BRIEF.md`. It is the producers' single source of content. Rounds are **appended**; earlier sections are never edited (they are the record of what was asked). Selections are not written here; they live in `state.json`.

```markdown
# s02 Problem — brief

- Read: rules/FORMAT.md, rules/TEXT_STYLE.md
- References (refs/, read-only):
  - refs/survey.png — 1600×900, bar chart from the 2025 survey
  - refs/old-deck-p2.png — previous version of this page

---

## Round 1

### Goal
What this page must make the reader understand, in one or two sentences. Base design and any component to borrow.

### User requests (verbatim)
1. "…the user's exact words…"
2. "…"
Do not rewrite these sentences.

### Confirmed facts
- Answers collected from the user (implementation status, real names, numbers with source and year).

### Copy
| ID | Text |
|---|---|
| T1 | Page title |
| B1 | Body sentence |
Use as written; only trimming to fit is allowed.

### Diagram structure
ASCII sketch of the flow or structure. The flow is fixed; placement is free.

### Layout guide
Usable area, hierarchy (what is read first, second, third), recommended arrangement, what to avoid.

### Done when
- `build` exit 0
- every copy ID placed, every request reflected (REPORT.md maps each one)

---

## Round 2

### Base
- Parent: r01-b (copied into each slot by `round new`). Keep: overall columns, title block.
- References: r01-c — take its table layout.

### Slots
| Slot | Producer | Slot-specific direction |
|---|---|---|
| r02-a | (as decided) | one dominant figure, evidence in a thin strip below; low density |
| r02-b | (as decided) | comparison table first, the figure as its last row; high density |

### User requests (verbatim)
1. "…"
<!-- open gallery feedback inserted by `round new` appears here with its attempt ID -->

### Keep
- Copy confirmed in round 1, semantic colors, cross-references.

### Correction (when applicable)
- "In round 1, item 3 meant the whole footer, not only the title block."
```

Guidelines:
- Facts and copy go in the brief, not in the prompt.
- **Slot-specific direction:** one sentence per slot saying what this draft looks like, so that the drafts of a round are real alternatives ([workflow.md](workflow.md) §3a). `round new --direction a="…"` fills the column; `status <page>` names slots that are still empty. Never colors, fonts or tokens: those come from the library.
- Quote the user; mark anything you inferred as *inferred* and confirm it.
- Keep the round section short enough that a producer reads all of it.
