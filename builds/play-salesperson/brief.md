# Brief: Firstcall, Play the salesperson

Worktree: /Users/cortega/Documents/Projects/firstcall/firstcall-sandbox-6a, branch `play-salesperson`, off main (with Rush hour and the scorecard, #17, merged).

## Goal (Cristian, 2026-12-04)

The visitor sees what it's like on the other side: being the salesperson who has to answer fast. Inside their private demo:

1. **A clear "You're the salesperson" mode.** A short prompt in the Try it panel, for example "Play the salesperson: claim a lead before it goes late", acting as the North salesperson persona that already exists. It should flow naturally after a sample or a Rush hour.
2. **A live response clock on each waiting lead**, counting from arrival, using the existing demo timing (Late at about 1.5 minutes, Very late at about 4). When the visitor claims a lead, show their result plainly, for example "You claimed Brandi Lynch in 48 seconds: on time". Then guide the next step the board already supports (contact, note, outcome), showing what a real salesperson does next. Reuse existing actions; don't invent new pipeline behaviour.
3. **"Your speed" on the scorecard:** the visitor's own claims (count, fastest, median, on time vs late) feed the scorecard, beside the scripted "Without a shared queue" day. Same honesty rules: only the visitor's data or the labelled scripted run. No invented industry statistics.
4. **Less is more:** one clear entry, the existing visual language, phone width works, and it leads with the sales problem.

## Read first

- `web/src/pages/tryit.ts`, `rushhour.ts`, `scorecard.ts`, the board and detail pages (`web/src/pages/`), `web/src/scripted.ts`, and the scorecard route in `firstcall/sandbox/routes.py`.
- How claims, demo timing, late and very late, and escalations work (firstcall/board and the dashboard report), and the persona switch.
- docs/board.md "The public demo (beta)". A new route goes into the beta route table (`firstcall/sandbox/access.py`) as sandbox-scoped, with a cross-company test.
- The secret scan flags fake keys and long hex strings; mark fixtures with `# pragma: allowlist secret`.

## Off limits

- The site cap, lifecycle and route-table rules (except adding sandbox-scoped routes), the recordings, and `config/demo.yaml`. Paste (6d), QR, email. The claim and escalation rules themselves.

## Checks to run

- `uv run pytest` on the tests you add or touch (Postgres via `FIRSTCALL_DATABASE_URL`).
- `./verify.sh --step lint`, `./verify.sh --step secrets` and `npm --prefix web run build`.
- Playwright: claim a lead and see the result, and see the scorecard's "your speed", at desktop and phone width. Take screenshots into builds/play-salesperson/screenshots/.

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
