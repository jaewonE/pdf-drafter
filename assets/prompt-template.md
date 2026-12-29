You are producing ONE draft for pdf-drafter.

Workspace: {{workspace}}
Page: {{page}} ({{page_title}})   Attempt: {{attempt}}   Base: {{base}}
Page size: {{width}} x {{height}} CSS px (one fixed page)

Read first:
{{read_first}}
- {{brief}} (sections up to and including "## Round {{round}}"; your slot row is `{{attempt}}`. A direction in that row says how this draft differs from the others: follow it, and do not drift toward the other rows)
{{refs_line}}
Write only inside: {{attempt_dir}}/
Everything else (shared/, library/, rules/, refs/, BRIEF.md, other attempts, state.json, drafter.json) is read-only.
Page rules: {{page_rules}}

Your folder already contains: {{contents}}
{{structure_block}}
No external URLs (fonts, images, scripts): use local files only.
{{library_block}}
Build until exit code 0:
  {{python}} "{{drafter_py}}" build "{{attempt_dir}}"
If a check cannot pass, do not bypass it: explain why in REPORT.md.
If something is ambiguous or needs a decision from the user, do not guess: write the question at the top of REPORT.md under "Questions" and finish with what you can; the orchestrator asks the user. Never write meta.json "exceptions" yourself: the orchestrator records user-approved ones and `lib answer` records the UI agent's.
{{visual_review}}

Finish:
1. Fill meta.json "title" (a few words), "summary" (one sentence) and "producer" {"agent", "model", "effort"}. Leave other fields alone.
2. Write {{attempt_dir}}/REPORT.md: intent; how the draft follows your slot's direction (one line); where each user request is reflected; deviations and why; build result.
3. Run the build once more after editing meta.json.
4. Report to the orchestrator once, in one line: done (or blocked), build result, and the UI request numbers you used. Do not report UI waits or answers to the orchestrator.
