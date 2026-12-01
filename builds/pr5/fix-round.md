# PR5a fix round (one round)

## Review finding, MEDIUM 25/100 (likelihood 5/10 x impact 5/10)
**reviews/2026-12-01-00-41-35-d07b05, f1, firstcall/demo/replay.py:138.** Replay events keep the real execution time instead of the scripted time. Advancing ReplayClock does not reach LeadEvent.created_at, because events.write leaves it to the database's now() default. A replayed day's History therefore collapses to the replay transaction's start time. The recompute test misses this because happened() decodes event UUIDs rather than reading the timestamp the API exposes.

Goal: replayed events carry their scripted time everywhere the app reads it, the API history included. Production intake keeps the database time; only the replay clock may supply one. Add a test that reads replayed leads' API history timestamps and matches them to the scripted actions, and that fails on the old code.

## Changed-test gaps (cross-vendor check of aac75f6)
Each item names a broken change that would still pass a test in tests/test_demo_replay.py. Tighten each test so the named change fails it, without loosening anything. Put this in its own tests-only commit whose message names each assertion and what it guards.
- 146: an Unassigned lead moves to a team and back before the final pool-state check.
- 232: all 51 fast-day follow-ups are marked done late, and the on-time count stays zero. Assert the on-time figure, not just consistency.
- 244: swapping the escalation levels on one assigned and one Unassigned lead's events still matches the counts.
- 260: swapping two equivalent leads between teams still matches the routing totals.
- 316: setting the comparison table's opacity to zero; its text still matches. Assert it is visible.
- 324: rendering the baseline source breakdown in both panels; both tables remain visible. Assert each panel's own figures.
- 326: a 600px-wide source table overflowing on mobile. Check for overflow while the panels are open.
- 335: adding the public comparison to the signed-in dashboard under a different accessible name. Assert its absence by content, not by name.

Run the targeted tests, ruff, ruff format --check, pyright and the web build. Commit; never push. Stop the Postgres container when you're done. Report the shas, each item and how it was proven, and the sibling list, using the brief's instruction once.
