# Go: Firstcall PR 6a, revised. Build 6a-1 only.

Your plan (builds/pr6a/plan.md, 81a6286) went to a security advisor (Mythos); its full verdict is builds/pr6a/advisor-mythos.md. Read it. Cristian decided on 2026-12-03:

- **Two PRs.** 6a-1: the site-wide $1 cap plus the quiet set (x1, x2). 6a-2: cookie, route table, seed, sandbox intake, limits, delete and sweep. Build **6a-1 only** now, on this branch.
- **Delete now:** the cookie is refused at once ("ended" mark), and the sweep erases the rows within about 5 minutes. No company-wide lock scheme. (This shapes 6a-2, not 6a-1.)

Adopted from the advisor (for 6a-2 unless noted): 10 new sandboxes an hour per address and at most 300 live; an 8 KB body cap on sandbox intake; at most 200 messages and 30 paid reads per sandbox; sandbox web shells public, with the page sending a visitor with no sandbox to the start screen; a stale cookie on POST /api/sandbox creates a new sandbox; cut the Web Lock and the budget-refusal date column. **For 6a-1:** accept the conservative charge bound: reserve one token per UTF-8 byte of the prompt plus the output cap (`firstcall/settings.py:45`), with a test that a settled cost never exceeds its reserve. The per-company spend check runs in two places, `gateway.py:203` and `reread.py:214`; both must use the site ledger in beta.

## Do now

1. Update builds/pr6a/plan.md to match: split into a 6a-1 section and a 6a-2 section, applying the decisions above. Keep it under about 12 KB. Commit.
2. Build 6a-1: the site-wide UTC-day ledger and admission in beta (local mode keeps its per-company ledger and settings, unchanged), the charge bound, both spend-check sites, and the quiet set (demo-timing, replay and, once 6a-2 lands, sandbox companies) excluded from alert dispatch and from both rereaders' selection, with a recheck before each reader call. Tests as the plan's Checks list for these parts: paid attempts raced across companies, retries, failed transport, UTC rollover, separate gateway instances, replay and rules fallback; spies on push, email and both rereaders, with mixed-company fixtures still processing ordinary rows, and escalation levels still appearing.
3. Commit. Stop. Report as your brief says (pass counts, sibling-check list).

Everything in builds/pr6a/brief.md ("How you work", Off limits, Checks) still applies. Do not start 6a-2.
