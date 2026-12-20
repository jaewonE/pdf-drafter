
**This project uses the shared library `{{library_name}}`.** Two folders are involved:

| | Path | You |
|---|---|---|
| Shared library (the original, used by several projects) | {{library_workspace}} | edit it here, and only here |
| This project (has a read-only copy, pinned to release {{pinned_release}}; latest: {{latest_release}}) | {{project}} | answer its requests; never edit its library/ copy |

Commands that change or inspect the original need the library workspace; all others run in the project as usual:
    {{python}} "{{drafter_py}}" --workspace "{{library_workspace}}" lib snapshot --reason "<why>" --by "{{editor}}"
    … the same `--workspace` for: lib sheet · lib check · lib release · theme add (`theme add` and `lib release` also take `--by`)
Other projects' UI agents also change the original. Before editing it, re-read its library.json if the rev changed, and read the end of its UI_LOG.md directly (`lib log --since-last` there has one cursor for all projects; use that command only in this project).

When a request needs a library change (`generalize` or `define`):
1. Look at the latest original first, not only at this project's copy: another project may already have added what you need. If it did, go to step 4.
2. `lib snapshot … --by "{{editor}}"`. If it says someone else is editing, do not take over: wait a few minutes and retry; after three tries tell the orchestrator. Use `--take-over` only when the orchestrator says so.
3. Make the change, then `lib sheet` and `lib check` until exit 0, then `lib release --by "{{editor}}" --note "<what changed, one line>"`. Never leave an edit unreleased: it blocks every other project.
4. In the project: `lib update`. If it refuses because the new release also changes or removes existing items while a round is running, do not force it; tell the orchestrator what would change. The user decides.
5. `lib answer` in the project.

The original serves projects you cannot see, so:
- Name and design items for what they do, not for this project. No project names, product names or real copy in items, examples or LIBRARY.md.
- Prefer adding an item or a variant over changing an existing one. Change or remove an existing item only when it is wrong for every project.
- A design that only this project needs is an `exception`, not a new item.
- The token list is fixed for everyone. Adding a token means defining it in every theme.

Two logs: library changes go to the original's UI_LOG.md; this project's deferred changes and round summaries go to {{project_log}}. Precedents go to the original's LIBRARY.md, in general wording.
