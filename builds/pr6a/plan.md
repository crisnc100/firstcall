# PR 6a · Private demo companies

One PR. Cookie, isolation, deletion and the cap ship together. Local stays the default. Build after approval. PRs 6b–6d own the form, sample, message strip, CRM, deploy and paste (builds/pr5/plan.md:29–32). Reuse the existing transport.

## Company and cookie

- Use `FIRSTCALL_ENV=beta` with an HTTPS `FIRSTCALL_BASE_URL` for the new endpoints and gate (firstcall/settings.py:19–23,67,85–93).
- Add a `sandbox_sessions` row keyed by company ID, with a unique SHA-256 cookie hash, indexed creation time, selected user FK constrained to the company and nullable UTC budget-refusal date. Row presence marks a sandbox, independent of existing demo flags (firstcall/db.py:71–91).
- Same-origin `POST /api/sandbox` creates and seeds in one transaction. Set `__Host-firstcall_sandbox` after commit. Use 32 random bytes, HttpOnly, Secure, SameSite=Strict, Path=/, no Domain and Max-Age up to 86,400 seconds. Repeat POST reuses a live company without renewal. A stale POST clears the cookie and returns 404. Read tokens only from cookies and omit them from logs. Require exact Origin on every allowed write. Set `Cache-Control: no-store`.
- Reuse the seed rules with a unique company UUID and slug. Copy the display name, team names, team slugs, items and agents. Prefix source slugs with the company UUID and omit external credentials and origins. The seed looks up sources by globally unique slug (firstcall/seed.py:29–46,49–96, firstcall/db.py:109–126). Use PR5a’s all-week 00:00–23:59, Late at 1.5 minutes and Very late at 4 minutes (firstcall/seed.py:53–67, firstcall/core/escalation.py:30–34).
- Listings are team items. Sorted items and team labels go into the prompt and schema. IDs, timing and source slugs do not enter that context (firstcall/db.py:89–95, firstcall/pipeline/process.py:58–79, firstcall/pipeline/model_read.py:59–61,95–111). Verify an exact recording hit with the same raw input, model and schema (firstcall/model/recordings.py:38–45). Start with an empty board.
- Seed a passwordless salesperson and lead per team and one admin. Default to North’s salesperson. `GET /api/sandbox` returns the cast, current viewer and expiry. `POST /api/sandbox/persona` selects a user UUID from that company’s cast. Resolve the viewer under the company lock using existing role rules (firstcall/board/accounts.py:75–98,127–151,273–278, firstcall/board/routes.py:176–203). Keep local session and CSRF. Exclude sandboxes from local sign-in’s cross-company email lookup (firstcall/board/accounts.py:193–205).

## Route table

Use one beta table keyed by method and template. Match in router order with the router’s matcher. Unknown and closed routes return `404 {"detail":"not found"}` before handler work. Use explicit beta web routes and confine assets to their build roots. Keep the local catch-all (firstcall/api.py:170–211).

| Access | Method and paths |
| --- | --- |
| Public | GET `/`, `/results`, `/results/`, `/healthz`, `/signin` (beta start screen), `/assets/{path:path}`, `/fonts/{path:path}` |
| Public | POST `/api/sandbox` |
| Sandbox | GET web shells `/pool`, `/pool/{team_id}`, `/mine`, `/leads/{lead_id}`, `/unassigned`, `/dashboard`, `/waiting`, `/tray`, `/tray/{message_id}`, `/alerts` |
| Sandbox | GET and DELETE `/api/sandbox`, POST `/api/sandbox/persona`, POST `/api/sandbox/intake` |
| Sandbox | GET under `/api` for `/session`, `/dashboard`, `/teams`, `/teams/{team_id}/members`, `/leads`, `/leads/{lead_id}`, `/escalations`, `/tray`, `/tray/{message_id}`, `/users` |
| Sandbox | POST under `/api/leads/{lead_id}` for `/claim`, `/release`, `/return`, `/reassign`, `/move`, `/place`, `/notes`, `/outcome`, `/nurture`, `/resume`, `/reopen`, `/suggestions/{suggestion_id}/confirm`, `/suggestions/{suggestion_id}/dismiss` |
| Sandbox | PUT `/api/leads/{lead_id}/profile`, DELETE `/api/leads/{lead_id}`, POST `/api/tray/{message_id}/rescue` |
| Closed | POST and OPTIONS on `/intake/{slug}` and `/intake/{slug}/{token}` |
| Closed | GET `/api/csrf`, POST and DELETE `/api/session`, POST `/api/leads/{lead_id}/voice`, GET `/api/inbox`, POST `/api/inbox/{email_id}/read`, GET `/api/push/key`, POST and DELETE `/api/push/subscriptions`, POST `/api/users`, PATCH `/api/users/{user_id}`, PUT `/api/users/{user_id}/password` |
| Closed | GET `/inbox`, `/account`, `/admin/users`, `/manifest.webmanifest`, `/sw.js` |

Inventory: firstcall/api.py:170–194, firstcall/board/routes.py:387–932, web/src/main.ts:21–34. Link “Try the demo” to the beta start screen. Start on click, confirm the cookie works, and offer persona switching and Delete now. Clear old views and ignore pending responses on switch. Serialize create and delete across tabs with a Web Lock where supported.

Resolve scope only from the cookie. Foreign path, query and body IDs get the same 404 as missing IDs. Check path ownership before body validation. Check parents then child and target IDs before side effects. Apply lead and tray visibility to deep links. The list accepts unchecked team IDs for admins, and reassign locks the user before checking the lead (firstcall/board/routes.py:469–536,769–791, firstcall/board/leads.py:207–245, firstcall/board/suggestions.py:109–124). Check these in the beta path, preserving local validation and errors. Push registration is closed because it can replace another user’s subscription by endpoint (firstcall/board/routes.py:827–862).

Sandbox intake takes bounded JSON. Derive the site-form source from the cookie company. Check scope and Origin before body read. Reuse rate limits and deduplication, store and enqueue in the sandbox transaction (firstcall/api.py:98–153, firstcall/intake/store.py:44–102, config/demo.yaml:70–82). Refuse public intake and preflight before lookup or body read. Exclude sandbox sources from local lookup, CORS cache and secret rotation (firstcall/api.py:67–89,155–188, firstcall/seed.py:99–112). Require exactly one non-sandbox company for operator user commands. Refuse sandbox replay targets (firstcall/cli.py:63–90,466–539, firstcall/demo/replay.py:222–246).

## Delete and sweep

Use a transaction-scoped company lock, exclusive for persona change and deletion, shared for HTTP and background work. Recheck existence and expiry under lock. Jobs that lose the race exit cleanly. Take company locks before job, note or lead locks, including claim, lease, requeue and expiry (firstcall/locks.py:11–20, firstcall/pipeline/jobs.py:51–111,115–221,241–259, firstcall/voice/job.py:44–131). Escalation and nightly follow-up take company before lead (firstcall/board/escalate.py:63–93, firstcall/board/followups.py:151–221).

One transaction deletes rows filtered by company ID, in this order:

1. Mark the company’s leads deleted so the append-only outcomes trigger permits removal. Clear the nullable `messages.lead_id` to break the lead/message FK cycle (migrations/versions/0009_notes_contacts_outcomes.py:95–109, firstcall/db.py:163–164,185–187).
2. Delete `push_sends`, `alerts`, `push_subscriptions`, `inbox_emails`, `jobs`, `model_calls`, `followups`, `followup_runs`, `escalations`, `contacts`, `note_suggestions`, `voice_audio`, `lead_profiles`, `outcomes`, `lead_events`, `activities`, `identities`, `notes`.
3. Delete `leads`, `messages`, `sources`, `user_sessions`, `memberships`, `sandbox_sessions`, `users`, `agents`, `teams`, any company `budget_ledger` rows and finally `orgs`. Shared spend and process heartbeats carry no sandbox data. The only existing FK delete action sets a reference to NULL. Voice bytes live in the database (firstcall/db.py:109–640,642–645).

Delete now uses the cookie and clears it after commit. Beta scheduler and one-shot tick sweep at age ≥24 hours, oldest first, one transaction per company. Skip busy companies and retry next pass. Expiry blocks use immediately. Sweep even when the model is off (firstcall/pipeline/worker.py:70–83,201–222, firstcall/cli.py:150–169).

## Budget and background passes

- Beta paid message and note attempts use a site ledger keyed by UTC date, with no company FK. Retain the local ledger and settings. Today reservation locks a company/day row and settlement recomputes the date (firstcall/settings.py:36–46, firstcall/model/gateway.py:193–222,258–341). Upsert and lock the day row before checking spend plus reserves plus the new attempt. Commit before transport. Settle the original day. Hold uncertain charges and cover retries and schema fallback (firstcall/model/anthropic.py:80–103). Round reserves up. Replay and offline skip admission. Deletion preserves spend.
- Three characters per token can under-reserve (firstcall/model/gateway.py:51–54,258–263). Use a documented upper charge bound for the beta model, priced at the highest applicable rate with bounded output. Require a bound for paid mode. Use rules when it exceeds the remaining $1 per UTC day.
- Reuse the message rules fallback. Poll cookie-scoped status and show “Model limit reached. Try again tomorrow.” only after that sandbox’s refusal that UTC day. Keep typed notes and manual actions when refused (firstcall/pipeline/process.py:166–188, firstcall/notes/reader.py:99–139, firstcall/board/notes.py:77–106).
- Define the quiet set as demo-timing, replay or sandbox companies. For x1, retain escalation rows and events, but stop their alerts at the common queue and exclude existing push sends and pending email from dispatch. The scheduler and worker share those senders (firstcall/board/escalate.py:105–130, firstcall/board/alerts.py:53–116, firstcall/pipeline/worker.py:86–105,128–140, firstcall/outbound/dispatch.py:66–133,148–236).
- For x2, exclude the quiet set before selecting due messages and notes, and recheck before invoking either reader. Both scheduler selectors lack that filter (firstcall/pipeline/worker.py:70–83, firstcall/pipeline/reread.py:77–97,136–152,203–216, firstcall/notes/reader.py:142–160). An initial read of a sandbox submission still uses the shared cap. Excluded rows cannot take batch slots.

## Checks

- Fresh HTTPS clients get distinct companies only on POST. Check cookie attributes, hash-only storage, repeated POST, failed seed rollback, stale cookie and Origin refusal before work.
- Compare the seed and timing, and hit a committed recording with zero transport calls.
- Cover every registered method/template and every table entry, including asset aliases, docs, wrong verbs and a test-only unlisted route.
- For every reachable route, use A/B cookies, B’s admin persona and matching missing IDs in paths, bodies and queries. Compare 404 bodies and assert A’s rows and external-call counters are unchanged. Lists and status contain only the caller’s data.
- Prove closed intake and push paths refuse before body read or handler work. Confirm the sandbox form stores and deduplicates using its own source only.
- Verify persona role behavior, old-view cleanup, capped status, expiry and Delete now in the browser.
- Delete with rows in every company table, including an outcome, audio and both lead/message links. Force rollback and race writers and workers against delete and sweep. Preserve B, ordinary companies and site spend.
- Race paid attempts across companies, including retries, failed transport, UTC rollover, separate gateway instances, replay and rules fallback.
- Spy on push, email and both rereaders. Mixed-company fixtures must still process ordinary rows. Demo and sandbox escalation levels still appear.
- Run targeted pytest for changed modules, lint and the web build. CI owns the remaining verify steps (.github/workflows/verify.yml:19–25,27–54,71–87).

## Open question

Approve the conservative charge bound, which can send work to rules while some budget remains. Phase 2 needs to verify the configured model’s upper bound.
