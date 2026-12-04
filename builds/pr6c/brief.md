# Brief: Firstcall PR 6c, the hosted beta's deploy files

Worktree: /Users/cortega/Documents/Projects/firstcall/firstcall-sandbox-6a, branch `deploy-6c`, off main 17b3e69 (6a, 6b and the notes-test fix merged).

## Goal

Firstcall can run as the public beta on one host behind a reverse proxy (Caddy on the host, which terminates HTTPS), with one command, from files in the repo. When it's done:

1. **`compose.prod.yaml`** starts the beta: postgres, migrate, api, worker and scheduler. `FIRSTCALL_ENV=beta`. Every setting comes from an untracked `.env.beta`, and `.env.beta.example` is committed with placeholder values only. Compose stops and names any missing value (`${VAR:?…}`). The api publishes only to `127.0.0.1:${FIRSTCALL_PORT}`; nothing else is published. Every service gets restart: unless-stopped, memory and cpu limits, json-file log rotation and healthchecks. Postgres data goes in a named volume.
   - **Out of the beta stack:** mailpit and the transcriber. Voice is secondary, and whisper is heavy. Check that the beta never sends real email or text messages; if any path could, stop and report it.
   - **Suggestion:** `/opt/docket/compose.prod.yaml` on the host `atlas` uses this same shape, but you can't read it. Its pattern: a header comment with the one-line run command, an `x-logging` anchor, an `x-…-environment` anchor, `${VAR:?set VAR in .env.beta}` and pinned image digests.
2. **The recorded model answers ship in the image.** `.dockerignore` excludes `evals/`, so the 6b sample button would miss every recording in production and call the live model. Include only the recordings the beta gateway reads; find the path from `firstcall/model/recordings.py` and the gateway. Leave the rest of `evals/` out. Add a test that fails if those recordings aren't in the build context. Parsing `.dockerignore` against the recordings path is fine; don't build an image in the test.
3. **Startup checks for beta.** Check what 6a already enforces: an HTTPS base URL, trusting the proxy, the site cap and the key. Add only what's missing for a real deploy, with a test for each.
4. **Docs:** a short "Run the hosted beta" section in README.md or docs/board.md, covering the env file, the one command, the Caddy site block to add (an example), how to update and how to stop. No secrets or real hostnames other than `firstcall.example.com`.

## Read first

- `Dockerfile`, `docker-compose.yml` (the dev stack), `.dockerignore`, and `firstcall/settings.py` for every env var and what beta requires.
- `docs/board.md`, "The public demo (beta)" section.
- `builds/pr5/plan.md`: 6c is "deploy to Atlas". The deploy itself, on the host, is done by the orchestrator after this PR; this PR is only the repo files.
- The secret scan flags fake keys and long hex strings. Use obvious placeholders like `change-me`. Image digests may need `# pragma: allowlist secret`, or `# pragma: allowlist nextline secret` when the line would be too long.

## Off limits

- No app behaviour changes, beyond the startup checks in item 3.
- Don't build Docker images or start containers. That's a heavy job, and the orchestrator runs it after asking Cristian. Use `docker compose -f compose.prod.yaml --env-file .env.beta.example config` to validate the file instead; it doesn't build.
- Don't connect to atlas or any remote host.

## Checks to run

- `docker compose -f compose.prod.yaml --env-file .env.beta.example config --quiet`, and also without `--env-file`, to show it refuses.
- `uv run pytest` on the tests you add, plus `tests/test_settings*` or whichever existing tests cover settings.
- `./verify.sh --step lint` and `./verify.sh --step secrets`.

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

## Decision on the email stop (orchestrator, 2026-12-04)

Thanks for stopping. Don't add a settings guard. Instead, `compose.prod.yaml` sets `FIRSTCALL_EMAIL_BACKEND: inbox` as a literal value in the service environment, for api, worker and scheduler. It is not read from `.env.beta` and not listed in `.env.beta.example`. The beta stack runs no mail server either. Add a test that parses `compose.prod.yaml` and fails if any service's `FIRSTCALL_EMAIL_BACKEND` is anything but the literal `inbox`, or if the value is interpolated (`${…}`). In the docs, add one line saying the hosted beta never sends email. Then build the rest of the brief.
