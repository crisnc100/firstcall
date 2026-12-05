# Brief: Firstcall, Auto dealer and Insurance agency packs (PR 2 of Pick your business)

Worktree: /Users/cortega/Documents/Projects/firstcall/firstcall-more-industries, branch `more-industries`, off main 1058e7d. PR #20 (merged) built the pack mechanism with Home builder and Software (SaaS).

## Goal (Cristian, 2026-12-04, recommended plan approved)

Two more businesses in "Pick your business": **Auto dealer** and **Insurance agency**. Data, recordings and cards only. A visitor who picks one sees realistic leads, teams and products from that world, at zero AI cost per visit.

Follow the SaaS pack exactly as the template; read how it was done first:
- config/industries/saas.yaml (the pack: made-up company name, vocabulary {item, items, person}, teams, items, agents, one site-form source) and config/industries/home.yaml.
- evals/gold/industries/saas/messages.jsonl (36 made-up website-form messages covering each team, Unassigned (no product named), people writing twice, spam, vendor pitches, one existing customer).
- web/src/industries.json and web/src/industries/saas/rushhour.json and samples.json (cards and samples per pack).
- firstcall/corpus/industries.py (the pack loader), the `firstcall record-industry` command (firstcall/cli.py), docs/rerecord.md (recording a pack and its cost), docs/board.md (industry packs).
- tests/test_industries.py and tests/test_sandbox_industries.py (parametrized over packs: zero spend, every team plus Unassigned reached, cards byte-equal their gold, no item name a substring of another).

For each new pack:
- **Auto dealer:** a made-up dealership group (no real brand or dealer names; made-up model names are fine). Teams, for example New vehicles, Used vehicles, Service and Finance. Messages like test-drive requests, trade-in questions, price and availability, financing, service appointments.
- **Insurance agency:** a made-up independent agency. Teams, for example Auto, Home, Life and Commercial. Messages like quote requests, coverage questions, bundling, renewals, claims questions (an existing customer, not a lead).
- About 35 messages per pack, with the same coverage as SaaS. Realistic, varied wording. No real people, companies or phone numbers: use 555 numbers and example.com emails.
- Item names unique, with none a substring of another in the same pack.
- Record their answers with `uv run firstcall record-industry --industry <slug> --budget 0.10`, which uses the live API key from .env. Report the actual spend. If a recording misses or the key is missing, stop and report; never fake recordings.
- Cards and samples per pack, as SaaS has them. Add the packs to the picker (web/src/industries.json) with a one-line description each.

## Must prove

- The parametrized zero-spend, team-coverage, byte-equal and no-substring tests cover all four packs and pass.
- Home and SaaS are unchanged: their existing tests pass untouched.
- Screenshots at desktop and phone width of picking Auto dealer and Insurance and a routed lead, in builds/more-industries/screenshots/.

## Off limits

- Code changes beyond registering the packs. If the mechanism needs a change to support them, stop and report instead of changing it.
- The model prompt, claim and escalation rules, the site cap, the route table, demo timing and seed hours (a separate PR changes those), the front page and the results page.

## Checks to run (exact commands)

- `npm --prefix web ci` (once), `uv sync`
- `FIRSTCALL_DATABASE_URL=postgresql+psycopg://cortega@localhost:5432/postgres PGTZ=UTC uv run pytest tests/test_industries.py tests/test_sandbox_industries.py tests/test_sandbox_industries_page.py -q`
- `./verify.sh --step lint`, `./verify.sh --step secrets`, `npm --prefix web run build`
- Any change to an existing test goes in its own test-only commit, naming each changed assertion and the behaviour it still guards.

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

## Exact commands you may run (anything else may be refused)

- `uv sync`
- `npm --prefix web ci`
- `uv run firstcall record-industry --industry auto --budget 0.10`
- `uv run firstcall record-industry --industry insurance --budget 0.10`
- `FIRSTCALL_DATABASE_URL=postgresql+psycopg://cortega@localhost:5432/postgres PGTZ=UTC uv run pytest tests/test_industries.py tests/test_sandbox_industries.py tests/test_sandbox_industries_page.py -q`
- `./verify.sh --step lint`
- `./verify.sh --step secrets`
- `npm --prefix web run build`
- `git add -A`
- `git commit -m "Auto dealer and Insurance agency packs"`

Use the pack slugs `auto` and `insurance`. Make exactly one commit with the message above (no Claude-Session line needed), after every check passes. Never push.
