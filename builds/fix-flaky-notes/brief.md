# Brief: make main's "slow" lane green again

Worktree: /Users/cortega/Documents/Projects/firstcall/firstcall-sandbox-6a, branch `fix-flaky-notes`, off main 2d91e5f.

## Goal

`tests/fault/test_pages_reader_fixes.py::test_profile_notes_survive_an_edit_and_a_read_appears_without_a_reload` passes reliably, and it fails if the behaviour it guards breaks. When it runs alone, it fails at line 104: `expect(page.get_by_text("Note saved.").first).to_be_visible()` gives "element(s) not found". It failed in GitHub's `slow` job on main after 6a-1 (run 47146258234) and after 6b (run 47185934938), and on Atlas at main and on every branch since 6a. PRs skip the `slow` lane, so PR checks stayed green. It used to pass, so first find out whether this is a real regression from 6a-1, 6a-2 or 6b, or a test race. Those PRs changed note and lead routes, gating in firstcall/api.py and the board routes, and added a beta-only route table. The fault stack runs outside beta. Suggestions, not orders: compare with `git log` for the commits around 6a-1 (between 6a-1's merge and its parent), and reproduce locally first.

Fix the root cause. If the code regressed, fix the code. If the test races, make the wait explicit, and never loosen what it checks.

## Read first

- tests/fault/test_pages_reader_fixes.py and how verify.sh runs the fault/slow lane (`./verify.sh --fault`, or the step names in verify.sh; the CI job is `slow` in .github/workflows).
- Log of the failure: `gh run view 47185934938 --repo crisnc100/firstcall --log-failed`.
- The secret scan flags fake keys and long hex strings. Mark fixtures with `# pragma: allowlist secret`, or with `# pragma: allowlist nextline secret` when the line would be too long.
- Changing an existing test needs its own commit, touching test files only. Its message names each changed assertion and the behaviour it still guards. Don't bundle it with code changes.

## Off limits

- Beta, sandbox, site cap and try-it behaviour, except a genuine regression fix.
- Other tests, except where the same root cause breaks them.

## Checks to run

- The failing test itself. It needs the compose stack. If Docker is available locally, run `./verify.sh` with only the steps this test needs. Run it 3 times in a row and report each result.
- `./verify.sh --step lint` and `./verify.sh --step secrets`.
- If you can't run the stack here, stop and say so. Don't guess.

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
