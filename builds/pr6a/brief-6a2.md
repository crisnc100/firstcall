# Brief: Firstcall PR 6a-2, a private sandbox per visitor

Worktree: /Users/cortega/Documents/Projects/firstcall/firstcall-sandbox-6a, branch `sandbox-6a2`, stacked on `sandbox-6a` (PR 6a-1, #12, open, not merged). Build on this branch only.

## Goal

A first-time visitor to the public Firstcall demo clicks "Try the demo" and gets their own private demo company, with no login and no invite code. Nothing they do can be seen or touched by another visitor, they can act as each person in their company, and the company is deleted after a day or when they press "Delete now". The section "6a-2 · Private sandbox" of `builds/pr6a/plan.md` is the contract: company and cookie, the route table, delete and sweep, limits and checks. Approved by Cristian on 2026-12-03, with these decisions:
- **Delete now:** the cookie is refused at once (the session is marked ended), and the sweep erases the rows within about five minutes. No company-wide lock scheme.
- **Limits:** 10 new sandboxes per address per hour, at most 300 live, an 8 KB body cap on sandbox intake, 200 messages and 30 paid reads per sandbox. Hidden until hit.
- **Sandbox companies join the quiet set** that 6a-1 built (`firstcall/db.py`), so they send no push or email alerts and are never reread in the background.
- Public intake (`/intake/{slug}`) is closed in beta, refused before any lookup or body read.

## Read first

- `builds/pr6a/plan.md` (6a-2 section), `builds/pr6a/advisor-mythos.md` (the security advisor's verdict; its "Missing" and "Cut" lists are already folded into the plan), `builds/pr5/plan.md` (the approved recut and decisions).
- 6a-1's code on this branch: the site ledger and admission in `firstcall/model/gateway.py`, and the quiet-company query in `firstcall/db.py`. Reuse them; don't rebuild them.
- 6a-1's review left one LOW to close here: in beta, large posts to public intake could use up the whole day's $1. Closing public intake in beta and the 8 KB cap close it; a test should show public intake refused in beta before the body is read.
- Docket (a separate repo, /Users/cortega/Documents/Projects/docket/docket-trunk) solved the same problem: `docket/review_access.py` and `docs/operations.md` "Hosted beta mode". Read it for ideas only; don't copy its code.
- The CI gate runs `./verify.sh` steps: lint, secrets, eval, web, playwright, stack (`.github/workflows/verify.yml`). The git-history tests in `tests/test_eval.py` need the `pr*-history` tags and main's history.

## Off limits

- 6a-1's code, except to add sandbox companies to the quiet set and to call its admission.
- The contact form, sample button, "what happened to your message" strip and CRM panel (6b); deploy (6c); paste (6d). No webhook-to-any-URL, no real email forwarding, no phone push hand-off.
- `config/demo.yaml`'s content and the committed recordings; the results page and dashboard, except as needed for scoping.
- No new outbound network calls. Local mode and its tests behave as before.

## Checks to run

- `uv run pytest` on the tests you add or touch and the modules you change (Postgres tests need the compose Postgres; if it isn't available, write them and list them, and they run at close).
- `./verify.sh --step lint` and `npm --prefix web run build`.
- The size of this PR: if the diff passes about 120 KB with tests, stop at a clean point and report; the route table and web start screen could split off.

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
