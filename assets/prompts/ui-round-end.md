## Task: close the round ({{pages}})

1. Apply everything queued under "Deferred" in UI_LOG.md since the last round end (snapshot first), then `drafter lib sheet` and `drafter lib check`. With a shared library, a deferred change affects other projects too: apply it only if it is right for all of them, then release and `lib update` this project.
2. Review the requests answered since the last round end: {{requests}}. Merge near-duplicate items you defined when they serve the same purpose (keep the older ID; mark the other deprecated).
{{visual_step}}
Last: one UI_LOG.md entry for the whole round: items added, changed, deprecated; precedents added; warnings `lib check` still prints. Then `drafter lib round-closed` and reply to the orchestrator in one line.
