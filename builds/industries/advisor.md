## 1. SCOPE VERDICT

**Right-sized** — the server guard on exactly those two routes is the smallest change that closes both findings; keep the expiry timestamp, skip the sibling routes, and make four small adjustments below.

I could not run the tests: the sandbox blocked `uv`'s cache and the Postgres connection. Everything below comes from reading the code.

## 2. ADVISORY

**Decision 1: build the server guard.** The client re-check adds a round trip to every send (15 per Rush hour run) and still races. The guard is a few lines where the row is already loaded and locked (`firstcall/sandbox/routes.py:307` for delete, `:319` for intake).

**Decision 2: the expiry timestamp is fine; cut the opaque token.** Nothing here is secret: the cookie is the credential, and the value is only compared against the cookie's own row. The page already uses it as the demo's identity (`web/src/pages/tryit.ts:27`). Two traps to avoid:
- **Send the raw string from the status.** `web/src/pages/sandbox.ts:67` parses it into a JS `Date`, which drops microseconds; a round-tripped value would never match and every write would be refused.
- **Advance the clock in the guard's tests.** `FakeClock` does not move by itself (`tests/conftest.py:77`), so two demos created the way `tests/test_sandbox_industries.py:191-199` does share one expiry.

**Decision 3: do not extend to claim, note or persona.** They are already covered, because each names an id that is checked against the cookie's company:
- Lead actions, profile and lead delete carry `lead_id` (`firstcall/sandbox/access.py:161-166`).
- Rescue carries `message_id` (`access.py:179-184`).
- Persona checks `user_id` against the company (`routes.py:294-297`).
- `tests/test_sandbox_api.py:373` asserts 404 for these.

Delete and intake are the only two writes that name nothing company-scoped. Leaving the others alone also means a guard bug can only break Delete and send, not claims.

**Changes I would push for:**

1. **Send the identity as a header, and treat a missing header as "no check".**
   - Intake bodies must stay byte-for-byte as recorded (`tryit.ts:355`, `web/src/pages/rushhour.ts:89`), so the body is out.
   - A query string would mangle the `+00:00`.
   - A required header would force edits to the existing tests that call these routes, against "existing tests pass untouched" (`brief.md:35`).
   - A caller with no header is by definition not a stale page.

2. **Attach it once in `send()` and reuse the existing self-heal.** There are five call sites (`tryit.ts:186`, `:261`, `:357`, `rushhour.ts:91`, `sandbox.ts:74`). The page already reloads itself when a board call 404s and the viewer changed (`web/src/api.ts:275-279`, `web/src/main.ts:62-66`). Route the refusal into that branch instead of writing five handlers.

3. **Scope the 409 handling to `/sandbox` paths, or use 412.** 409 already means "already claimed" on board routes (`firstcall/board/routes.py:415`, `web/src/leadlist.ts:243`). An unscoped "reload on 409" would reload the page on every lost claim race.

4. **Tests to add:**
   - Stale identity on delete returns 409, the new demo's `ended_at` stays empty and the cookie is kept.
   - Stale identity on intake returns 409 with no message row, no transport request and `paid_reads` at 0.
   - One two-page browser test in the pattern of `tests/test_sandbox_page.py:203`.

**Cut:** the client re-GET, any "changed in another tab" notice, cross-tab sync, and any undo inside the sweeper's 5-minute grace.

**Corrections to the findings:**
- **s1 impact is overstated.** Only the cookie holder in their own browser can trigger it (origin check at `access.py:228`, strict same-site cookie at `routes.py:225`). The loss is their own 24-hour demo of made-up data after pressing Delete now or Start over. It is a wrong-target bug, not an exposure.
- **s2 count is understated.** Rush hour sends up to 15 wrong-pack cards per run through the same route (`rushhour.ts:11`), so two runs can use all 30 paid reads (`firstcall/sandbox/sessions.py:25`). That is still under a cent at about $0.00022 a call (`docs/rerecord.md:63`), and gives an attacker nothing "Write your own" doesn't already. The real harm is wrong-industry leads in the new demo. The intake guard covers it.

## 3. QUESTIONS

1. **Ship the guard in this PR, or defer as filed?** Recommended: this PR, as its own commit. Switch business is what makes a stale tab reachable in normal use, and the cost is small. Deferring is defensible given the low real impact, but it ships the feature with a known wrong-target delete.
