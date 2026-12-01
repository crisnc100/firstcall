# Builder brief: Firstcall PR5a, dashboard, replay results and demo timing

You are the builder.
- **Worktree:** /Users/cortega/Documents/Projects/firstcall/firstcall-dashboard
- **Branch:** `dashboard`, from main f1145b8.

## Goal (what must be true when done)
A first-time visitor sees, in order:
- the sales and marketing problem;
- what Firstcall does;
- proof that it works.

That means:
- a **problem-first front page headline**, with the AI line second;
- a **leadership dashboard** (speed to lead, follow-ups, conversion by source) that team leads and admins see, computed correctly;
- a **public results page** that shows one deterministic replay day of scripted salespeople, labelled as demo data;
- **"demo timing"** for a demo company, so timers visibly turn Late within minutes at any hour.

## Read first
- **builds/pr5/plan.md:** the recut, Cristian's decisions and the PR5a scope; this is the spec.
- **builds/pr5/advisor-tryit.md:** the advisor's evidence with file:line, including the business-hours timing and 15-minute Late facts, and the per-company cap.
- **builds/v01/plan.md "PR5":** the Dashboard and Replay demo text, and acceptance F41, F42 and F46. F43, F44 and F45 are out of this PR.
- **PRODUCT.md, README.md, DESIGN.md and web/index.html:** the current front page and the "On the Rail" look. Keep the look; change the copy order. Update PRODUCT.md so the problem leads.
- **config/demo.yaml, firstcall/core/escalation.py, firstcall/core/access.py and firstcall/cli.py:** the timing, the access rules, and the one-company assumption in the CLI.
- **Gates and tests:** `./verify.sh` is the repo's gate; read it for its steps. Tests need the compose Postgres: run `docker compose up -d --wait` for the database only, then stop it when done. Cristian chose the Mac for this. Run targeted tests while building; the full suite runs at close.
- **Docs:** plain short sentences, terms defined on first use, no jargon. Each comment says something the code can't.

## Off limits
- Intake, model reading and matching logic, recordings and evals, except reusing them through the replay.
- Sandbox, hosting or deploy work (PR6).
- Real email or CRM delivery.
- Pushing, opening a PR, or running review tools or other models.

## Checks to run
- The tests for what you touch, plus F41 and F42 as tests.
- The front page tests, ruff, ruff format --check, pyright and the web build.
- `./verify.sh --step secrets`, if verify has such a step (check verify.sh).

## When to stop and come back
- If a fix needs new decision logic beyond builds/pr5/plan.md's PR5a scope, stop and propose it.
- Commit at each phase end, including the build folder. Use plain messages ending with the line `Claude-Session: https://claude.ai/code/session_01QQJ3FNp8oyxAkiuY8hDYAH`. Never push.
- Changes to existing tests go in their own tests-only commit, whose message names each assertion and what it still guards.
- Stop every container you start.

## How to wait
Run long commands in the foreground with timeouts long enough to finish. Don't stop while a job runs.

## Report (your final message)
- the shas;
- each acceptance item (F41, F42, F46, demo timing, headline, results page), pass or fail, with how you checked it;
- screenshots saved under builds/pr5/ of the front page, the dashboard and the results page at desktop and phone widths;
- the existing-test changes;
- confirmation that every container is stopped;
- the sibling list.

Before your last commit, list each check, guard, rule or output you added or changed. For each, name every other path that reaches the same data or state (other entry points, early returns, feature switches, other callers, the same pattern elsewhere) and the code that consumes it. Mark each: applied; not needed, with the reason; or not handled. Fix what is inside this brief's scope and report the rest. Do this once and put the list in your report.
