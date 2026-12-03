# Advisory brief: Firstcall PR 6a design (security)

## THE ASK
Cristian wants Firstcall's public demo to let any first-time visitor try a real example freely: no login, no invite code, live AI only under a site-wide $1 a day cap, a visitor's private demo company deleted after 1 day. PR 6a is only the isolation layer under that (later PRs add the contact form, sample button, paste and deploy). We need a security verdict on the design before anyone builds it.

## WHAT WE KNOW
- The builder (Sol) read the code and wrote builds/pr6a/plan.md with file:line citations. It claims it checked the route table against all 43 existing API routes and the delete order against all 70 foreign-key edges.
- Today: $1/day cap is counted per company (firstcall/db.py:308, firstcall/model/gateway.py:203); sources.slug is globally unique (firstcall/db.py:114); public intake is /intake/{slug} (firstcall/api.py:174); the scheduler's alert pass and reread pass have no org filter (deferred findings x1, x2 from PR #11; see brief.md).
- Recorded model answers are keyed on the whole prompt including company config (firstcall/model/recordings.py:38), so the sandbox seed must copy config/demo.yaml exactly.
- Docket (a sibling project) shipped the same pattern: hashed __Host- cookie created only on POST, one route table, same 404 for foreign and missing ids, ordered delete, sweep.

## CURRENT DIRECTION
Build plan.md as written, in one PR: sandbox_sessions table keyed by company with a hashed cookie; POST /api/sandbox creates and seeds; persona switch over a seeded cast; one beta route table (public / sandbox / closed, unknown -> 404 before handler work); cookie-only scoping with ownership checks before body validation; company-level advisory locks taken before lead/job locks; one-transaction ordered delete; sweep at >=24h; a site-wide UTC-day spend ledger with reserve-before-call using a conservative upper charge bound; a "quiet set" of demo/replay/sandbox companies excluded from alert dispatch and both rereaders.

## DECISIONS IN PLAY
1. Does this design actually isolate visitors from each other and from real companies, and bound total spend at $1/day across all sandboxes? What is missing that an attacker or a busy day would hit (sandbox-creation flooding per address, DB growth before the 1-day sweep, intake abuse, lock deadlocks, cookie handling)?
2. What is over-built for a portfolio demo and should be cut or deferred (e.g. Web Locks across tabs, the full race matrix)?
3. The open question: a conservative upper charge bound per call may push work to rules-only while some of the $1 remains. Accept, or something else?
4. Is one PR right, or should it split (e.g. global cap + quiet set first, sandbox second)?

## READ FIRST
- /Users/cortega/Documents/Projects/firstcall/firstcall-sandbox-6a/builds/pr6a/plan.md
- /Users/cortega/Documents/Projects/firstcall/firstcall-sandbox-6a/builds/pr6a/brief.md
- /Users/cortega/Documents/Projects/firstcall/firstcall-sandbox-6a/builds/pr5/plan.md and builds/pr5/advisor-tryit.md
- Code it cites: firstcall/api.py, firstcall/board/routes.py, firstcall/model/gateway.py, firstcall/db.py, firstcall/pipeline/worker.py, firstcall/pipeline/reread.py
