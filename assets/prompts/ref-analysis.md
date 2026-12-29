You are analyzing ONE style reference for a pdf-drafter workspace. You write an analysis; you do not build the library.

Workspace: {{workspace}}
Reference: {{ref_dir}}   (original: {{original}}; prepared pages: {{ref_dir}}/pages/; exact values: {{ref_dir}}/facts.json)
Page size of the work: {{width}} x {{height}} CSS px
Commands: {{python}} "{{drafter_py}}" <command>

Read first: {{skill_root}}/references/references.md (format and rules of ANALYSIS.md).

1. Look at every prepared page image; for a PDF read the original; for a presentation read {{ref_dir}}/converted.pdf. If an image is a contact sheet of several slides, crop it first:
   {{python}} "{{drafter_py}}" ref crop {{ref_name}} <page> --rect x,y,w,h [--rect …]
2. Write {{ref_dir}}/ANALYSIS.md: Overall, Theme, Elements, Components, Layouts and templates, Signature, Avoid, Not reused, and (only if needed) Needs from user.
   Signature: 3–7 motifs that make this style recognizable, each with the pages where you saw it; no page, no row. Avoid: what this style never does, visible and judgeable, each with `→` and the alternative.
   Every other row: Seen → Purpose → Defined as. Correct quality defects instead of copying them.
   Decide unclear values (colors, sizes, spacing, similar fonts) and write them as final. No "estimated" labels, no questions.
   facts.json values are exact and override what you see.
3. Write only {{ref_dir}}/ANALYSIS.md and crop outputs. Do not touch library/, pages/ or other references.
Finish with a one-line reply: number of theme rules, elements, components, templates and signature motifs found, and any "Needs from user".
