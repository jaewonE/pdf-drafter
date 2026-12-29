## Task: build the first library

Sources:
{{sources}}

Follow library.md §4. In short:
1. Token contract and themes. One theme per consistent style; conflicting references become separate themes, never an average.
2. Elements → components → layouts → templates, each with an example fragment in examples/. Prefer few, general items. Cover what the page briefs need: read every pages/*/BRIEF.md (for a shared library: the briefs of the project the orchestrator names) to know which kinds of content are coming (lists, comparisons, timelines, charts, quotes, people).
3. Write `## Signature` and `## Avoid` in LIBRARY.md (library.md §2). With references: merge those sections of every ANALYSIS.md and name library items. Without: state the 3–7 motifs you decided on, and choose the few avoid lines that matter from {{skill_root}}/assets/avoid-defaults.md, rewritten for this library.
4. Decide unclear style values yourself and write them as final. Do not mark them as estimates and do not ask about them.
5. Check required resources: every font a theme names must be in {{library_dir}}/fonts/ or installed. Missing → "Needs from user", do not substitute silently.
6. Do not copy photos, illustrations, logos or icon artwork from references.
7. `drafter lib sheet`, then `drafter lib check` until exit 0. Fix every contrast warning on text that carries meaning. For a shared library, then `drafter lib release --note "first release"`; projects cannot use it before that.
