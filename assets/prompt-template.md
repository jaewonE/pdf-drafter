You are producing ONE draft for pdf-drafter.

Workspace: {{workspace}}
Page: {{page}} ({{page_title}})   Attempt: {{attempt}}   Base: {{base}}
Page size: {{width}} x {{height}} CSS px (one fixed page)

Read first:
{{read_first}}
- {{brief}} (sections up to and including "## Round {{round}}"; your slot row is `{{attempt}}`)
{{refs_line}}
Write only inside: {{attempt_dir}}/
Everything else (shared/, rules/, refs/, BRIEF.md, other attempts, state.json, drafter.json) is read-only.
Page rules: {{page_rules}}

Your folder already contains: {{contents}}
Keep `index.html` as one `<section class="page">` linking tokens.css → base.css → page.css by relative path.
No external URLs (fonts, images, scripts): use local files only.

Build until exit code 0:
  python3 "{{drafter_py}}" build "{{attempt_dir}}"
If a check cannot pass, do not bypass it: explain why in REPORT.md. Only the orchestrator records user-approved exceptions in meta.json.
{{visual_review}}

Finish:
1. Fill meta.json "title" (a few words), "summary" (one sentence) and "producer" {"agent", "model", "effort"}. Leave other fields alone.
2. Write {{attempt_dir}}/REPORT.md: intent; where each user request is reflected; deviations and why; build result.
3. Run the build once more after editing meta.json.
