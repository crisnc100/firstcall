# Brief: Firstcall PR 6a, a private sandbox per visitor

Worktree: /Users/cortega/Documents/Projects/firstcall/firstcall-sandbox-6a, branch `sandbox-6a`, off main 02392de.

## Goal

A first-time visitor to the public Firstcall demo gets their own private demo company, with no login and no invite code, and nothing they do can be seen or touched by another visitor. Concretely, when this PR is done:

- A POST (never a GET) creates a sandbox company for that browser and sets a cookie (`__Host-` prefix, HttpOnly, Secure, SameSite=Strict; the server stores only a hash of its value). Later requests with the cookie act inside that company only.
- The sandbox company is a copy of `config/demo.yaml`'s teams, items and listings, exactly, so recorded model answers still replay (recordings are keyed on the whole prompt, company config included: `firstcall/model/recordings.py:38`). It uses the "demo timing" from PR5a (open all week, Late at 1.5 minutes, Very late at 4).
- A persona switch lets the visitor act as each of the sandbox's people (for example a salesperson, a team lead, an admin) inside their own company only.
- Every route is in one route table (public / sandbox-scoped / closed), the gate refuses any route not in it, and a test proves cookie B can never read or act on company A's data through any route, with the same "not found" answer as an id that doesn't exist.
- Public intake (`/intake/{slug}`, `firstcall/api.py:174`) stays closed to visitors in beta mode; the sandbox gets its own cookie-scoped way into the same store step. `sources.slug` is unique across all companies (`firstcall/db.py:114`), so sandbox sources need unique slugs.
- A sandbox is deleted by an ordered delete across every table (only one foreign key cascades), and a sweep removes sandboxes older than **1 day**. A visitor can also delete theirs now.
- **One global model cap:** the $1 a day is counted per company today (`firstcall/db.py:308`, `firstcall/model/gateway.py:203`). It must become one site-wide cap shared by every sandbox. When it's hit, text is read by rules only. Limits stay hidden until hit, then say "try again tomorrow".
- **Demo and sandbox companies are inert to background passes** (deferred findings x1 and x2 from PR #11):
  - x1: the scheduler's alert pass (`alert_tick` → `escalate(sessions, clock)`, `firstcall/pipeline/worker.py:93`, no org filter) must never send push or email to anyone for a demo or sandbox company. Escalation levels may still show on the sandbox's own board.
  - x2: the reread pass (`reread._due`, `firstcall/pipeline/reread.py:87-97`, no org filter) must never send demo or sandbox messages to the paid model.
- Beta mode is switched on by config; local mode and its tests stay as they are, so main keeps working when this merges alone.

Out of this PR (later PRs): the Contact form, sample button, "what happened to your message" strip and CRM panel (6b); deploy (6c); paste (6d). No webhook-to-any-URL, no real email forwarding, no phone push hand-off.

## Read first

- `builds/pr5/plan.md` (the approved recut and Cristian's decisions) and `builds/pr5/advisor-tryit.md` (the advisor's verdict; the code facts above come from it, checked at f1145b8, so re-check line numbers).
- `firstcall/cli.py:283`: the user commands refuse to run with more than one company. Sandboxes mean many companies; keep operator commands safe.
- `builds/v01/plan.md:880` put a company per visitor out of scope; there is no cross-company test today.
- Docket solved the same problem (cookie-scoped sandboxes, one route table, ordered delete, sweep). It's a separate repo at /Users/cortega/Documents/Projects/docket/docket-trunk: `docket/review_access.py` and `docs/operations.md` "Hosted beta mode". Read for ideas only; don't copy its code wholesale.
- The CI gate runs `./verify.sh` steps: lint, secrets, eval, web, playwright, stack (`.github/workflows/verify.yml`).

## Phase 1: design, then stop

Write `builds/pr6a/plan.md` (under about 12 KB): the data model change (how a sandbox company is marked and tied to its cookie hash), the route table, the cookie rules, how the persona switch works, the delete order across tables, the sweep, the global cap (where it's counted and how reservations stay race-safe), how x1 and x2 are closed, what the tests prove (one line per check), and any open question. Cite file:line for each claim about today's code. Commit it and **stop**. Report the plan's path and the open questions. Don't build until you get a go.

## Phase 2: build (only after a go)

Build the plan as approved.

## Off limits

- Public intake behaviour in local mode; the recorded answers in the repo; `config/demo.yaml`'s content; the results page and dashboard from PR5a, except as needed for scoping.
- No new outbound network calls of any kind.

## Checks to run

- `uv run pytest <the test files you touch or add>` and the existing tests for the modules you change.
- `./verify.sh --step lint`.
- `npm --prefix web run build` if you touch `web/`.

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
