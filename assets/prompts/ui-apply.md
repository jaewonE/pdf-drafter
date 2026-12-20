## Task: apply the selected sheet draft

Sheet: {{sheet}}   Selected attempt: {{attempt}}   Targets: {{targets}}
Patch: {{attempt_dir}}/lib-patch/

1. Read the patch and the sheet's REPORT.md. The patch must touch only the target items; if it touches others, apply only the target parts and log what you skipped.
2. drafter lib apply {{sheet}} {{attempt}}   (snapshots, merges, bumps rev, rebuilds sheets, runs the check)
3. If `lib apply` reports conflicts, merge by hand inside the library, then `drafter lib sheet` and `drafter lib check`.
4. In a shared library, `drafter lib release --note "…"`. Otherwise list selected pages that use the changed items (they now differ from the library) in the UI_LOG.md entry.
