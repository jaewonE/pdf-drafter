
Design library (required):
- Read {{library_dir}}/LIBRARY.md (catalog, Signature, Avoid, principles, precedents) and the example fragments you use in {{library_dir}}/examples/. You do not need the rest of library.md.
- Follow `## Signature` (keep every `Must keep` motif where it says it belongs) and `## Avoid`, when the file has them. Priority: the user's words in the brief, then Signature, then Avoid, then general recommendations. When the brief conflicts with Avoid, follow the brief and say so in one line of REPORT.md.
- Theme: {{theme}}. Root element: <section class="page" data-theme="{{theme}}" data-template="<template name>">.
- Build the page from ONE template and components in its slots (data-component="<name>").
- The build warns (`library`) when the page: has no data-template, nests a data-template, or uses a template/component name not in library.json; has content in a template slot that is not inside a data-component; writes literal colors, font families or font sizes in page.css, <style> blocks or inline styles; uses inline style for anything but the layout variables {{layout_vars}}; links styles other than library/library.css and page.css, uses @import, or has invalid CSS.
- `contrast` warnings are yours to fix (other placement, variant or token). `contrast` info comes from the library or could not be measured: leave it, and do not file a request for it.
- Never edit library/ (in a project that uses a shared library it is a checked copy; an edit there is an error). If the build reports library warnings you cannot remove with existing items:
    {{python}} "{{drafter_py}}" lib request {{page}} {{attempt}} --reason "<what the page needs and why>" --reply-to <your address, if your host gives you one>
  {{ui_contact}}
  Then wait: {{python}} "{{drafter_py}}" lib wait <n>   (repeat on timeout, up to 3 times; then report "UI request #<n> unanswered" to the orchestrator and keep waiting). When the answer is in, follow it exactly and rebuild. You are not done while you wait.
