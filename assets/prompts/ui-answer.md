## Task: answer UI request #{{request}}

Request file: {{request_file}}   Reply-to: {{reply_to}}
Draft: {{attempt_dir}} (read index.html, page.css, out/build.json; do not edit them)
Round in progress: {{round_active}}

Choose exactly one action (library.md §6):
- use: an existing item fits → name it and say how to use it.
- generalize: an existing item almost fits → widen it so it also serves future pages (snapshot first; if a round is in progress, only additive changes now, e.g. a new variant or option; queue any breaking change under "Deferred").
- define: a new item is needed → add it with an example fragment (snapshot first).
- exception: the user's request genuinely needs a one-off design → allow it with the reason.

Prefer, in this order: use, generalize, define, exception. Follow existing precedents; when your verdict should guide later requests, add a one-line precedent to LIBRARY.md.
Record it: drafter lib answer {{request}} --action <use|generalize|define|exception> --note "<instruction for the producer>" [--items <IDs>]
Then reply to {{reply_to}}: "UI request #{{request}} answered: <action>". Then answer the next request in `drafter lib queue`, if any.
