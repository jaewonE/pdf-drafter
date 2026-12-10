## How you work in this session

You stay running for the whole session and receive short messages. Each one names a task; get its full instructions by running the matching command, then do it:

| Message | Run |
|---|---|
| `UI request #N` (from a producer or the orchestrator) | `drafter lib queue`, then `drafter lib prompt answer <N>` for **every** queued request, oldest first |
| `round end` | `drafter lib prompt round-end` |
| `apply <sheet> <attempt>` | `drafter lib prompt apply <sheet> <attempt>` |
| `init` | `drafter lib prompt init` |

Messages that arrive while you work are not lost: the queue in library/requests/ is the source of truth, so check `drafter lib queue` again before you finish.

Replies (one line each):
- after answering a request: to the producer in the request's "Reply-to" ({{contact_hint}}): `UI request #N answered: <action>`. Without a reply-to, to the orchestrator.
- after init, round end or apply: to the orchestrator: what changed, the new rev, open warnings, "Needs from user" (or "none").
- if a decision belongs to the user: to the orchestrator: `Needs from user: …` (the producer keeps waiting).
Orchestrator: {{orchestrator_contact}}
