# Brief: Firstcall, Rush hour and your demo's scorecard

Worktree: /Users/cortega/Documents/Projects/firstcall/firstcall-sandbox-6a, branch `rush-hour`, off main d2b0b61 (6a, 6b and 6c merged; the beta is live at firstcall.cristianortega.dev).

## Goal (Cristian, 2026-12-04)

The visitor feels the problem (inbound leads pile up and go cold) and then sees Firstcall handle it, inside their private demo company. Evidence, not claims.

1. **Rush hour.** In the Try it panel, the visitor opens "Rush hour" and sees a set of realistic incoming leads as small cards: name, listing, channel and a one-line snippet. Draw them from the **recorded** seed-11 messages, so every one replays at $0. Aim for about 20–30 to choose from, a mix of teams, Unassigned and a duplicate or two.
   - The visitor **picks** which ones to send by ticking cards, or presses "Surprise me" for a random 10–15.
   - "Start rush hour" then sends the chosen leads **spread over about 30 seconds**, at uneven intervals, like real traffic. The board fills live, and the "what happened" strip updates.
   - The demo timing clocks (Late at about 1.5 minutes, Very late at about 4) start ticking, so unclaimed leads visibly go late and escalate.
   - The visitor can stop it partway. Each message must be byte-for-byte a recorded one; a test proves zero transport calls for every card. It stays inside the existing per-sandbox limits (200 messages); a rush hour must not exhaust them in one go, so cap one run at about 15 and let the visitor run it again.
2. **Your demo's scorecard.** A compact strip showing the visitor's own sandbox, live: leads in, median time to first claim, leads still without an owner, and escalations (late or very late). Next to it, an honest reference: what the same kind of day looks like "Without a shared queue". Use the scripted comparison the results page already computes, and label it scripted. Don't invent industry statistics. Every number on the strip comes from the visitor's own data or the labelled scripted run.

Less is more: one clear entry point (a "Rush hour" button in the Try it panel), and the existing visual language (DESIGN.md, PRODUCT.md). Lead with the sales and marketing problem; voice is secondary. Phone width must work. No new outside services.

## Read first

- `firstcall/sandbox/` (routes, access, limits), `web/src/pages/tryit.ts` and `web/src/samples.json` (the 6b samples and how they're sent byte for byte), `firstcall/model/recordings.py` and `evals/recordings/claude-haiku-5-5.jsonl` (what's recorded), and the seed-11 source messages.
- Demo timing and escalation: how late and very late are computed for demo companies, and the results page's scripted before/after (builds/pr5/plan.md, "Decision: before vs after").
- docs/board.md "The public demo (beta)". Any new route goes in the beta route table (`firstcall/sandbox/access.py`) as sandbox-scoped, with a cross-company test: another visitor's ids get the same 404 as missing ones.
- The secret scan flags fake keys and long hex strings; mark fixtures with `# pragma: allowlist secret`.

## Off limits

- The site cap, quiet set, lifecycle and route-table rules, except adding sandbox-scoped routes. `config/demo.yaml` and the committed recordings (read only). Paste (6d), email-in, and "Play the salesperson" (a later PR).

## Checks to run

- `uv run pytest` on the tests you add or touch (Postgres via `FIRSTCALL_DATABASE_URL`, as in 6b).
- `./verify.sh --step lint`, `./verify.sh --step secrets` and `npm --prefix web run build`.
- Playwright: open Rush hour, pick cards, start, the board fills, and the scorecard updates, at desktop and phone width. Run it if the stack runs here. Take screenshots if you can.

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
