# Brief: Firstcall PR 6b, try it inside your private demo

Worktree: /Users/cortega/Documents/Projects/firstcall/firstcall-sandbox-6a, branch `tryit-6b`, off main 95bc48d (6a-1 and 6a-2 merged).

## Goal

A first-time visitor in their private demo company (6a-2) sees the problem Firstcall solves, how the process works, and tries a real example freely, with no CRM to connect. When done, beside the board:

1. **A fake "Contact us" form**, like the one on a real estate site. It has a name, an email or phone, a message, and a **listing dropdown** drawn from the sandbox's own listings, so the visitor sees routing work: a listing sends the lead to its team, and no listing sends it to Unassigned. It posts to the existing `POST /api/sandbox/intake` (8 KB cap, cookie-scoped). Typed text goes to the live model under the site-wide $1 cap, with a one-line notice. When the cap is hit, it's read by rules only, and the visitor sees the existing "Model limit reached. Try again tomorrow." wording only then.
2. **A sample button** that sends a realistic lead drawn from the **recorded** messages, so the model answer replays at $0 with no live call. Recordings are keyed on the whole prompt, company config included (`firstcall/model/recordings.py`), and the sandbox seed copies demo.yaml exactly (6a-2), so a recorded message must hit. Prove a hit with zero transport calls.
3. **A "what happened to your message" strip.** It shows each message the visitor sent, in plain words: received, read (rules or model), the fields read, the team it went to or why it went to Unassigned, a duplicate (the same form sent twice within 10 minutes stores nothing, which is why it says so), and the lead it became, with a link to it on the board. Status, reason, the fields read and the model answer are already stored on the message (`firstcall/db.py` Message: status, reason, category and related rows). This strip is "how the process works"; keep it short.
4. **A read-only "what your CRM would receive" panel** for a lead, built from the lead's events: the contact, activities, deal stage and the JSON payload a CRM would get. Nothing is sent anywhere. Real delivery is PR 7.

Lead with the problem: sales and marketing teams lose inbound leads and respond too slowly. Voice notes are secondary; mention them only in passing, if at all. Less is more: one clear way to use each thing.

## Read first

- `builds/pr5/plan.md` (the approved recut and Cristian's decisions), `builds/pr5/advisor-tryit.md` (why the strip and the CRM panel exist, and what was cut: no webhook to any URL, no hosted mini-CRM, no phone push, no real email forwarding).
- `builds/pr6a/plan.md` (6a-2 section) and docs/board.md "The public demo (beta)" for how the sandbox, route table, cookie and limits work. Any new route goes into the beta route table in `firstcall/sandbox/access.py` as sandbox-scoped, with a cross-company test: another visitor's ids get the same 404 as missing ones.
- `DESIGN.md` and `PRODUCT.md` for the look and voice; reuse the existing components and styles in `web/src`. No new visual language. `examples/form.html` is an existing form example.
- Known deferred items you may touch only if they're in your way: a second tab can lag in showing the persona; notes have no per-sandbox cap.
- The CI gate runs `./verify.sh` steps: lint, secrets, eval, web, playwright, stack. The secret scan flags fake keys and long hex strings; the repo marks real fixtures with `# pragma: allowlist secret` (or `# pragma: allowlist nextline secret` when the line would be too long).

## Off limits

- Paste an email or text (6d), deploy (6c), CRM delivery (PR 7), the cost page, scripted rivals.
- The site cap, quiet set, sandbox lifecycle and route-table rules from 6a-1 and 6a-2, except adding new sandbox-scoped routes.
- `config/demo.yaml` content and the committed recordings (read them; don't change them). No new outbound network calls.

## Checks to run

- `uv run pytest` on the tests you add or touch (Postgres via `docker compose up -d --wait postgres` if it's available; if not, write them, list them, and they run at close).
- `./verify.sh --step lint`, `./verify.sh --step secrets`, `npm --prefix web run build`.
- Playwright tests for the form, sample button, strip and CRM panel at desktop and phone width: write them; run them if the stack runs here.
- Size: if the diff passes about 100 KB with tests, stop at a clean point and report; the CRM panel could split off.

## How you work (all briefs)

- **Commit** at the end of each phase, including this build folder. Never push, never open a PR, never merge, never run reviews, grades or other models.
- **Comments and docs:** every comment tells the next reader something the code can't (why, a constraint, a trap). No narration, no section labels, no "fixed/now/previously". Docs describe how things work now. Plain short sentences, no jargon, terms defined on first use. Don't add, move or delete directive comments (`# type: ignore`, lint directives).
- **Existing tests:** never loosen one to make code pass. Any change to an existing test goes in its own commit touching test files only, with a message naming each changed assertion and the behaviour it still guards.
- **Order, not timing:** when a test must prove an order (refuse before work, delete before answer), prove it directly (patch the function and count calls). A timing bound is only a loose cost check; host speeds differ.
- **zsh does not word-split** `$F`. List files literally or use `bash -c`.
- **No Docker, no full suite** on this Mac. Run only the targeted tests below. The full suite runs at close, elsewhere.
- **How to wait:** run tests and long commands in the foreground with a timeout long enough to finish. Never end a turn waiting on a background job.
- **When to stop and come back:** if a fix or feature needs new decision logic not described in this brief or the plan (a new guard, matcher or rule, not a correction to existing logic), stop and propose it instead of building it. Putting an existing check on a sibling path is not new decision logic. If you see a problem with any approach labelled "suggestion", say so before building.
- **Report:** what you built, the commits, the tests you ran and their results (pass counts), and anything not done.

Before your last commit, list each check, guard, rule or output you added or changed. For each, name every other path that reaches the same data or state (other entry points, early returns, feature switches, other callers, the same pattern elsewhere) and the code that consumes it. Mark each: applied; not needed, with the reason; or not handled. Fix what is inside this brief's scope and report the rest. Do this once and put the list in your report.
