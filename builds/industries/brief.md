# Brief: Firstcall, Pick your business (PR 1: data packs + Home builder + Software)

Worktree: /Users/cortega/Documents/Projects/firstcall/firstcall-sandbox-6a, branch `industries`, stacked on `guided-demo` (PR #19, not merged yet; this PR needs its guide). Review base: origin/guided-demo until #19 merges.

## Goal (Cristian, 2026-12-04, all decisions "recommended")

Firstcall's demo is all homebuilding. A visitor should first pick their business and see leads, teams and products from their own world. This PR: the industry-pack mechanism, a "Pick your business" step 0 in the guide, industry words in the copy, and two packs: **Home builder** (today's data, unchanged) and **Software (SaaS)**. PR 2 adds Auto dealer and Insurance agency (data only).

Decisions Cristian approved:
- Home and SaaS first; Auto and Insurance next PR.
- The scorecard and results comparison keep the one scripted day, clearly labelled "a scripted homebuilding day" beside the visitor's own numbers in any industry. Never imply that the scripted day is their industry.
- Switching business starts the demo fresh, behind a "Start over?" confirm (existing DELETE then POST).
- The front page goes general (separate small PR later; not this one).

## Design (from the planner's read of main b991e55; verify and adjust, and say so in your report)

- Pack = `config/industries/<slug>.yaml`: org name, vocabulary {item, items, person}, teams (slug, name, tz, items), agents, one site-form source. The `home` pack points at `config/demo.yaml` unchanged, so existing recordings keep hitting (items are sorted in the key, process.py:61).
- Messages: about 35 made-up site-form rows per new pack in `evals/gold/industries/<slug>/messages.jsonl`. They cover each team, Unassigned (no product named), a repeat writer, spam and a vendor pitch, with realistic SaaS wording: demo requests, pricing, seats, trials, integrations. No real company names.
- Recorded answers: every pack's messages must have recorded model answers. In beta a recording miss is a PAID live call (gateway.py:13-15, :236). Record them with the repo's record path (`firstcall eval --mode record --budget N` and the synthetic index; docs/rerecord.md "What it costs", about $0.00022 per call). Add a small command or script to record one pack, with the budget capped at $0.25. Recording uses the live API, which needs the model key from the env. If you can't reach it, stop and report; don't fake recordings.
- Storage: an `industry` column on sandbox_sessions (Alembic migration), default "home". sessions.create seeds the chosen pack. The starting persona is the pack's first team salesperson, not hard-coded `north` (sessions.py:91). The status endpoint returns industry and vocabulary.
- UI: "Pick your business" as step 0 of the guide, before the demo is created. Guide, Try it, Rush hour and scorecard copy read the vocabulary. Rush hour and sample cards per pack (web/src/rushhour.json and samples.json become per-industry).
- Rules read labels (core/read.py:142: listing, property, home) must work for SaaS item names (products and plans): check that rules-only routing still finds the item. No item name may be a substring of another in the same pack.
- Leave the model prompt (prompts.py) unchanged: changing it invalidates every recording.

## Read first

- firstcall/sandbox/sessions.py, routes.py, access.py; firstcall/seed.py; config/demo.yaml; core/place.py, core/read.py; model/recordings.py, gateway.py, pipeline/model_read.py; docs/rerecord.md; web/src/pages/tryit.ts, guide.ts, rushhour.ts, scorecard.ts, salesperson.ts; web/src/rushhour.json, samples.json; tests/test_sandbox_rush_hour.py (the zero-spend test pattern).
- Deferred from the guided-demo review (x1, LOW): docs/board.md says Rush hour's picker hides during a run, but "Surprise me" stays visible and disabled. Fix that wording when you touch docs/board.md.
- Secret scan: mark fake keys and long hex strings with `# pragma: allowlist secret`.

## Must prove

- A zero-spend test parametrized over every pack: all rush-hour cards and samples replay with FakeTransport requests == [], modes {"replay"}, paid_reads 0, no SiteBudgetLedger row, and teams covering every pack team plus Unassigned.
- Each card byte-equals its pack's gold message. Each pack loads through seed_company. No item name is a substring of another.
- Home pack behaviour is unchanged: the existing rush-hour and sandbox tests pass untouched.
- Browser test: pick Software, see SaaS leads route to SaaS teams, claim one; switching business asks before wiping. Desktop and phone width; screenshots in builds/industries/screenshots/.

## Off limits

- The model prompt, claim and escalation rules, the site cap, and the route table, except adding sandbox-scoped fields or routes with a cross-company test. Auto and Insurance packs (PR 2). The front page (index.html). The results page's scripted days, apart from the label.

## Checks to run

- `uv run pytest` on the tests you add or touch, plus tests/test_sandbox*.py and tests for seed, recordings and read (`FIRSTCALL_DATABASE_URL=postgresql+psycopg://cortega@localhost:5432/postgres`, `PGTZ=UTC`).
- `./verify.sh --step lint`, `./verify.sh --step secrets`, `npm --prefix web run build`.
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
