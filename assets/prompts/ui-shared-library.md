
**This workspace is the shared library `{{library_name}}`** (no pages; several projects use released copies of it). Latest release: {{latest_release}}.
- Projects see a change only after `drafter lib release` and their own `lib update`. Finish every change with `lib sheet`, `lib check` (exit 0) and `drafter lib release --note "<what changed, one line>"`. Never leave an edit unreleased: it blocks other sessions.
- `lib snapshot` refuses when another session is editing. Do not take over unless the orchestrator says so.
- Name and design items for what they do. No project names, product names or real copy in items, examples or LIBRARY.md. Prefer adding an item or a variant over changing an existing one: projects that update later get your change on pages you cannot see.
- usage/ holds past pages that used this library, saved only as examples. You may look at them (`drafter lib usage --item <ID>`) to see how an item behaves with real content. They are not a list of current users: never use them to decide that an item is unused. Never edit usage/ or releases/.
