## Task: build the first library

Sources:
{{sources}}

Follow library.md §4. In short:
1. Token contract and themes. One theme per consistent style; conflicting references become separate themes, never an average.
2. Elements → components → layouts → templates, each with an example fragment in examples/. Prefer few, general items. Cover what the page briefs need: read every pages/*/BRIEF.md (for a shared library: the briefs of the project the orchestrator names) to know which kinds of content are coming (lists, comparisons, timelines, charts, quotes, people).
3. Decide unclear style values yourself and write them as final. Do not mark them as estimates and do not ask about them.
4. Check required resources: every font a theme names must be in {{library_dir}}/fonts/ or installed. Missing → "Needs from user", do not substitute silently.
5. Do not copy photos, illustrations, logos or icon artwork from references.
6. `drafter lib sheet`, then `drafter lib check` until exit 0. For a shared library, then `drafter lib release --note "first release"`; projects cannot use it before that.
