# Text for the Wellfound application box

The listing asks for three things in the "What interests you about working for this company?" box:
the repo, the Loom, and a few lines on the hardest part and what you would improve. Paste all three
together, in this order, replacing the two placeholders.

---

**Repo:** https://github.com/<your-username>/hr-it-helpdesk-agent

**Loom (4 min 45 s):** <paste the Loom link here>

**Hardest part.** Getting the guardrails to be strict without being annoying. The first version
blocked any question containing "API key", which is a legitimate IT request, so I split the patterns
by weight and set a threshold instead of blocking on a single match, and added a separate pass that
neutralises instruction-like text inside retrieved documents. The other thing that took longer than
expected was voice: speech models write "E102" as "he 100 and 2", so the record lookup silently missed
until I normalised spoken employee IDs before the guardrails run.

**What I would improve.** Identity. Right now the employee ID comes from the question, which means a
user can ask about a colleague's leave balance. In production the identity should come from SSO and the
MCP tools should take the employee ID from the authenticated session, never from the prompt. After
that: hybrid retrieval with a reranker (the SLA table answer shows keyword search would help), a real
monday.com ticket instead of the mock tool, and streaming voice with barge-in instead of
record-wait-play.

---

## Before you send

- [ ] Repo is public and the README renders, screenshot included.
- [ ] `.env` is **not** in the repo; `.env.example` is.
- [ ] Loom is under 5:00 and the voice exchange is in it.
- [ ] Wellfound location preferences say you can relocate to Delhi / Bengaluru, or the box will not
      accept the application.
- [ ] `pytest -q` once more (28 passed).
