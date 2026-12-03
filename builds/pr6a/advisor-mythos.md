## 1. SCOPE VERDICT

**Over-built** — the isolation core is sound, but the company-lock scheme and race matrix are far more than a 1-day demo needs, while the limits a busy or hostile day would actually hit are missing.

## 2. ADVISORY

**What holds up (keep as written)**
- **Route table:** it covers all 43 registered routes (38 in `firstcall/board/routes.py:387-931`, 5 in `firstcall/api.py:170-188`). I counted them against the plan's table.
- **Delete order:** I ran it against the schema. There are 70 foreign-key edges, and the only out-of-order one is `messages.lead_id`, which step 1 nulls. The order is correct.
- **Cookie design:** `__Host-`, hash-only storage, created on POST only, exact Origin on writes, same 404 for foreign and missing ids. This is the right pattern.
- **Site ledger and quiet set:** a ledger keyed by UTC day and the quiet-set filter on alerts and both rereaders are the right fixes for the cap, x1 and x2.

**Missing: the stated outcome needs these**
1. **A limit on sandbox creation.** The plan has none. `POST /api/sandbox` is public and each cookie-less call seeds a company.
   - Docket limits one address to 10 new sandboxes an hour; add the same, reusing `RateLimiter` and `ip_key` (`firstcall/intake/limits.py:17-59`).
   - Add a ceiling on live sandboxes (answer "the demo is busy"). The escalation pass loads every team and scans every pool lead across all companies every 30 seconds (`firstcall/board/escalate.py:57-93`, `firstcall/pipeline/worker.py:33`), so a flood slows the whole site, not just the database.
2. **A small body cap on sandbox intake.** The plan says "bounded JSON" without a number, and the existing form limit is 1 MB (`firstcall/settings.py:34`).
   - A 1 MB body is over 100,000 tokens, which hits the long-prompt price tier (`config/model_prices.yaml`); about six requests would end the model for every visitor that day.
   - Cap at about 8 KB. The worst-case reserve is then about $0.0012 a call.
3. **A cap on stored and paid work per sandbox.** The per-source limit is 60 a minute (`firstcall/settings.py:32`), so one cookie can store about 86,000 messages before the sweep.
   - One visitor can also spend the whole $1 in under an hour.
   - Cap messages per sandbox (about 200) and paid reads per sandbox (about 30). Both are a count on an indexed `org_id`.
4. **What a cookie-less GET of a sandbox web shell returns.** The plan lists `/pool`, `/leads/{id}` and the rest as "Sandbox" but never says what happens without a cookie.
   - SameSite=Strict means a click from a portfolio or LinkedIn to any of those arrives with no cookie.
   - The shells hold no data. Make them public, and let the page send the visitor to the start screen when `GET /api/sandbox` says there is no sandbox.
5. **A stale cookie on `POST /api/sandbox` should create a new sandbox, not return 404.** A returning visitor a day later clicks "Try the demo" and hits a dead end. The stale token grants nothing, and the creation limit still applies.

**Cut or simplify**
1. **The company advisory lock.** The plan threads a shared lock through every HTTP request, job claim, lease, requeue, expiry, escalation and follow-up path. That edits local-mode hot paths the brief says stay as they are, and it is the source of the deadlock risk and the race matrix. Replace it with:
   - Expiry and Delete now set an "ended" mark on the `sandbox_sessions` row; the cookie is refused from that moment.
   - The sweep deletes companies ended at least 5 minutes ago that have no running job, in one transaction.
   - If a straggler write slips in, the delete fails on the foreign key and rolls back, then retries next pass. Every domain table has a non-null FK to `orgs` (`firstcall/db.py:67-68`), so the delete cannot half-succeed and a late insert cannot leave orphans.
   - The race tests shrink to one: a writer in flight during the sweep rolls it back, and the next pass succeeds.
2. **The Web Lock across tabs.** Repeat POST already reuses the live company. Cut it.
3. **The budget-refusal date column.** `messages.model_unavailable` already stores `budget` (`firstcall/db.py:170-172`), and notes store the reason in `read_reason` (`firstcall/notes/reader.py:130`). Derive "limit reached" from those.
4. **"Phase 2 verifies the model's upper bound."** This is research for an imagined precision. With the 8 KB cap, reserve one token per UTF-8 byte of the prompt plus the 400-token output cap (`firstcall/settings.py:45`). I did not check the one-token-per-byte ceiling against a tokenizer, so add a test that a settled cost never exceeds its reserve.

**Decision 3, the open question: accept the conservative bound.** It costs almost nothing. The reserve is settled down to the actual cost after each answer (`firstcall/model/gateway.py:289`), so over-reserving only holds headroom while a call is in flight. Work falls to rules early only in the last tenth of a cent of the day, or after failed attempts, which keep their reserve by design (`gateway.py:16-19`).

**Decision 4: split into two PRs.**
- **First:** the site-wide cap plus the quiet set. Both change shared code that local mode runs today (`gateway.py:193-341`, `firstcall/outbound/dispatch.py:66-236`, `firstcall/pipeline/reread.py:77-97`), close real deferred findings, and are testable without a sandbox.
- **Second:** cookie, gate, seed, sandbox intake, limits, delete and sweep. This is new code behind `FIRSTCALL_ENV=beta`.
- One PR mixes the riskiest edits to existing behaviour with the largest new surface. PR5's plan says "each small" (`builds/pr5/plan.md:19`).

**One correction for the build:** the per-company spend check runs in two places, `gateway.py:203` and `reread.py:214`. Both must read the site ledger in beta, or a new sandbox always looks under budget.

## 3. QUESTIONS

1. **Is "locked out at once, erased within about 5 minutes" acceptable for Delete now, or must the rows be gone before the answer?** Recommended: accept the 5 minutes. Erase-before-answer is the only thing that needs the company-wide lock scheme.
2. **One PR or two?** Recommended: two, cap and quiet set first, sandbox second.
3. **What limits are you comfortable with on a public demo?** Recommended: 10 new sandboxes an hour per address, 300 live sandboxes, 8 KB per submission, 200 messages and 30 paid reads per sandbox. Tighter protects the $1 and the database; looser risks a real visitor behind a shared office address being refused.
