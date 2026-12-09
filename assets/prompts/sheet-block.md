
Library sheet draft (this is not a content page):
- Targets: {{targets}}. Change only these items.
- Write your proposal ONLY in {{attempt_dir}}/lib-patch/:
    lib-patch/patch.css                    replacement rules for the target items' classes (same selectors as in library/*.css)
    lib-patch/examples/<ID>-<name>.html    changed example fragments for the target items
- Do not edit index.html: the build assembles the sheet from the current library plus your patch.
- Keep tokens: no literal colors, font families or font sizes in patch.css.
- REPORT.md: what you changed in each target and why; anything that would affect other items.
