# Brief: Firstcall, a guided demo panel (one step at a time)

Worktree: /Users/cortega/Documents/Projects/firstcall/firstcall-sandbox-6a, branch `guided-demo`, off main b991e55 (Rush hour, the scorecard and Play the salesperson are merged).

## Goal (Cristian, 2026-12-04)

His words: "the side bar to scroll and explain what's happening is overwhelming and it's hard to follow along, claiming feels good though." He chose **one step at a time**.

When done, a first-time visitor in the private demo never has to scroll a long side panel to know what to do or what just happened:

1. **One guide card shows only the current step,** with a clear action. Suggested steps (adjust if the code suggests a better flow; say so in your report):
   1. Send leads: Rush hour, or one sample lead.
   2. Claim one before it goes late (the Play the salesperson moment, which already feels good: keep it front and centre).
   3. Do what a salesperson does next (contact, note, outcome).
   4. See your score (the scorecard).
   Show progress (for example "Step 2 of 4") and Back and Next. The guide advances on its own when the visitor does the step (a lead arrives, they claim, and so on), and they can always skip or replay. The other tools (send one sample, Rush hour picker, persona switch) stay reachable, but not all open at once.
2. **"What happened" shows only the latest event** in one or two plain lines, with "See all" to expand the full story. No long scroll by default.
3. **The scorecard opens at the end** (step 4) or on demand, not always expanded.
4. **The board stays the star:** the panel takes less space and less text. Cut copy hard. Keep the existing visual language (DESIGN.md) and make phone width work.
5. Nothing about how leads route, claim or escalate changes. No new routes.

This is design work: read PRODUCT.md and DESIGN.md first, and take screenshots of before and after at desktop and phone width into builds/guided-demo/screenshots/ (before-*.png, after-*.png), with a few steps of the guide.

## Read first

- web/src/pages/tryit.ts, rushhour.ts, salesperson.ts, scorecard.ts, sandbox.ts, and the "what happened" strip (find where it is built), web/src/styles/app.css, DESIGN.md, PRODUCT.md.
- docs/board.md "The public demo (beta)" describes the panel; update it to match.
- Existing browser tests that look for panel text: tests/test_sandbox_tryit_page.py, tests/test_sandbox_rush_hour_page.py, tests/test_sandbox_salesperson_page.py, tests/test_sandbox_page.py. If one must change, put that change in its own test-only commit, naming each changed assertion and the behaviour it still guards; never loosen one to make code pass.
- Next PR (not this one) will add "Pick your business" industries, so keep the guide's step text easy to vary per industry (no homebuilding words baked into the guide itself).

## Off limits

- Server code, routes, the access table, the recordings, config/demo.yaml, claim and escalation rules. Industries (next PR).

## Checks to run

- `uv run pytest` on the browser and sandbox tests above (Postgres via `FIRSTCALL_DATABASE_URL=postgresql+psycopg://cortega@localhost:5432/postgres` and `PGTZ=UTC`).
- `./verify.sh --step lint`, `./verify.sh --step secrets`, `npm --prefix web run build`.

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
