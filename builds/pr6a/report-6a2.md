# PR 6a-2 build report

## Checks and alternate paths

| Check or output | Paths and consumers |
| --- | --- |
| HTTPS, Origin, route admission, no-store | Applied to beta HTTP, including unknown routes, wrong verbs, closed intake and preflight. Public shells contain no company data. Asset reads stay inside their build folders. Local routing, session and CSRF use their existing rules. |
| Creation, cookie and expiry | Applied to same-origin start, live reuse and stale replacement. GET never seeds. Board, status, persona, intake and delete accept only a live cookie. Expiry marks the session on access or sweep. Creation counts use the normalized address limiter and a shared live-company count. |
| Seed and cast | Applied to company, teams, items, agents, sources and fictional users. The board starts empty. Viewer resolution uses existing role rules. Persona selection checks membership in the cast and the database also checks both IDs. The committed recording replays through the worker. |
| Entity scope | Applied before body read to lead, team and tray paths, and to suggestions after the lead check. Applied to the lead-list team query and to reassign, move and place targets before mutation. Dashboard, lead, escalation, tray, team and user lists use the viewer company. Closed user, inbox, voice and push writes never enter the board. |
| Intake | Applied to the cookie company's site form. The 8 KB cap checks declared and streamed bytes. Address and source limits, delivery deduplication, the 200-message count and atomic message/job insert apply here. Local intake retains its normal limits. |
| Operator paths | Sandbox rows are excluded from local source lookup, CORS cache, secret rotation, sign-in and operator user selection. Replay refuses sandbox targets. |
| Paid attempts and notices | Applied within site admission before transport, including retries. Offline, kill switch and recordings need no reservation. Lead and tray messages and notes use their budget reason for the notice. |
| Quiet companies | Applied by row presence to alert queueing, both dispatchers and both rereaders, including their rechecks. Initial reads and escalation rows still run. |
| Delete and sweep | Delete commits the end mark before clearing the cookie. Scheduler and one-shot tick sweep oldest first after five minutes, skip running jobs, and roll back on a blocked or invalid deletion. All company tables, including audio and outcomes, are in the sweep. Shared spend and heartbeats need no erasure. |
| Browser | Beta landing links to start. The shell confirms the cookie, loads the selected person and clears the old document and polling on switch or delete. Expiry and missing sessions return to start. Local sign-in and board controls keep their existing paths. |

## Verification

The targeted suite uses native PostgreSQL 17 with UTC session defaults. Chromium exercises the flow over local HTTPS at phone width, including a lead poll pending during persona switch. Docker and the full CI gate run at close.

- Targeted pytest: 169 passed, including 17 new sandbox tests. The first wider run had two timezone-format failures with the native database's New York default. Both passed with UTC.
- Lint, secret scan and the web build passed.

## Fix round

- **Applied:** All beta board mutations use the cookie's live session and current viewer in the write transaction. This covers lead actions, notes, profiles, suggestions, lead deletion and tray rescue. The route gate still checks ownership before the body arrives. Board reads need only that admission snapshot, and local calls still use their session and CSRF checks.
- **Applied:** Delete now, persona selection and intake retain exclusive session-row locks. The board's key-share lock excludes those writes. Paid admission uses a compatible no-key-update lock because message processing can hold the message row before checking the paid counter. The sweep still takes its exclusive lock. Start, status and route admission sample expiry during their session lookup.
- **Applied:** The persona picker removes old views before posting and loads the session after an uncertain response. A board 404 or Delete now 404 that already refreshes the session also rebuilds the page if the viewer changed. Initial load and restored browser pages already load the session.
- **Not handled:** Normal polls, focus and successful writes fetch no session. Proactive cross-tab refresh needs a new signal, such as BroadcastChannel. An expected-viewer check on writes would also close the interval before another tab handles that signal.

Against the prior code, three delayed-body checks and the lost-response browser check failed. With the fix, 15 API and 3 browser tests passed on native PostgreSQL 17. Lint and the web build passed.
