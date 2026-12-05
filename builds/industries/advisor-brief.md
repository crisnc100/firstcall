# Advisory brief: Firstcall stale-tab guard (s1, s2)

THE ASK: Firstcall's public no-login demo gives each browser a private demo company, identified by a cookie. The industries branch adds "Pick your business" (Home builder or SaaS) and Switch business (DELETE /api/sandbox, then POST /api/sandbox?industry=). The security review found two MEDIUM issues:
- s1 (likelihood 2/10, impact 10/10): a stale tab's Switch business or Delete now deletes whichever demo the shared cookie points at now, not the one that tab showed. The sweeper then erases it.
- s2 (likelihood 2/10, impact 5/10): after a switch in another tab, a stale tab sends a pack's recorded card to the other pack's company. The recording misses, which becomes one paid live model call. That call stays under the site-wide $1/day cap and uses one of the demo's paid reads.

WHAT WE KNOW: the builder found no existing check to reuse. The gateway replays a recording when one exists; otherwise it calls live in beta. The known-messages list isn't in the image (.dockerignore excludes evals/**).

CURRENT DIRECTION (the builder's proposal): one new server guard. The page sends the identity of the demo it loaded (the demo's expiry timestamp, already in the status and unique per demo in practice). DELETE /api/sandbox and POST /api/sandbox/intake refuse with 409 when the cookie's demo doesn't match, and the page reloads on a 409. Alternative, client-only: re-GET the status before DELETE or a send, and abort on mismatch. That narrows the race but doesn't close it.

DECISIONS IN PLAY:
1. Build the server guard, use the client-only re-check, or defer both as filed (two tabs plus a switch is rare, the cost is capped, and it's a demo)?
2. If a guard: is the expiry timestamp an acceptable identity, or should it be an opaque demo token?
3. Should the guard also cover the other sandbox write routes (claim, note, persona switch)? The sibling-path question.

READ FIRST: firstcall/sandbox/routes.py (end, intake, status), firstcall/sandbox/sessions.py, firstcall/sandbox/access.py, web/src/pages/tryit.ts, web/src/pages/sandbox.ts.
