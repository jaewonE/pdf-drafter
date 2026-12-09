
Design library (required):
- Read {{skill_root}}/references/library.md (§1, §5, §6) and {{library_dir}}/LIBRARY.md (catalog, principles, precedents).
- Theme: {{theme}}. Root element: <section class="page" data-theme="{{theme}}" data-template="<template name>">.
- Build the page from ONE template and components in its slots (data-component="<name>"). Start from the fragments in {{library_dir}}/examples/.
- No literal colors, font families or font sizes: use tokens. Inline style only for layout variables: {{layout_vars}}.
- Never edit library/. If the build reports library warnings you cannot remove with existing items:
    {{python}} "{{drafter_py}}" lib request {{page}} {{attempt}} --reason "<what the page needs and why>"
  then stop and report "waiting for UI request #<n>". When the answer is appended to the request file, follow it exactly and rebuild.
