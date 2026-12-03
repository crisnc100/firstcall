# PR 6a · Private demo companies

Two PRs, approved December 3, 2026. 6a-1 ships the shared cap and quiet-company behavior independently. 6a-2 adds the private sandbox. Local stays the default. PRs 6b–6d own the form, sample, message strip, CRM, deploy and paste (builds/pr5/plan.md:29–32).

## 6a-1 · Shared cap and quiet companies

- Beta paid message and note attempts use a site ledger keyed by UTC date, with no company FK. Retain local settings and the local ledger. Today reservation locks a company/day row and settlement recomputes the date (firstcall/settings.py:36–46, firstcall/model/gateway.py:193–222,258–341). Both the gateway and the scheduler’s availability check read site spend in beta (firstcall/pipeline/reread.py:203–216).
- Upsert and lock the day row. Check settled spend plus outstanding reserves plus this attempt against $1. Commit before transport. Settle on the original day. Keep failed or uncertain charges reserved. Each retry needs admission. In beta, the existing schema fallback uses the next gateway attempt so the second POST is reserved too (firstcall/model/anthropic.py:80–103). Replay mode and offline skip admission.
- Reserve one input token per UTF-8 byte of the system and user prompt and schema, plus the full configured output cap. Use the highest applicable price tier and round up. The local estimate stays at three characters per token (firstcall/model/gateway.py:51–54,258–263, firstcall/settings.py:45). Use the existing budget reason and rules fallback (firstcall/pipeline/process.py:166–188). A budget refusal for a note preserves its text and manual actions (firstcall/notes/reader.py:99–139, firstcall/board/notes.py:77–106).
- Centralize the quiet-company query for demo timing and replay. 6a-2 adds sandbox companies to it. For x1, retain escalation rows and events. Suppress queueing and filter existing push sends and email digests at dispatch. The scheduler and worker share those senders (firstcall/board/escalate.py:105–130, firstcall/board/alerts.py:53–116, firstcall/pipeline/worker.py:86–105,128–140, firstcall/outbound/dispatch.py:66–133,148–236).
- For x2, exclude quiet companies before selecting due messages and notes. Recheck before invoking either reader. The scheduler runs both selectors (firstcall/pipeline/worker.py:70–83, firstcall/pipeline/reread.py:77–97,136–152,203–216, firstcall/notes/reader.py:142–160). Initial reads still go through the gateway.

### Checks

- Race paid attempts across companies and gateway instances. Verify retries and schema fallback each reserve, uncertain failures keep their reserves, and UTC rollover settles the original day.
- Verify the byte and price bound against a settled response at the bound. Verify rules fallback and zero paid calls in replay, including when the site is at its cap.
- Spy on push and email with pending quiet and ordinary rows. Confirm ordinary sends continue and quiet-company escalations still appear.
- Spy on both rereaders with mixed companies. Verify quiet rows take no slots and recheck catches a company marked quiet after selection.
- Run targeted pytest for changed modules and lint.

## 6a-2 · Private sandbox

### Company and cookie

- Use `FIRSTCALL_ENV=beta` with an HTTPS `FIRSTCALL_BASE_URL` for the new endpoints and gate (firstcall/settings.py:19–23,67,85–93).
- Add a `sandbox_sessions` row keyed by company ID, with a unique SHA-256 cookie hash, indexed creation time, selected user FK constrained to the company and nullable ended time. Row presence marks a sandbox, independent of existing demo flags (firstcall/db.py:71–91).
- Same-origin `POST /api/sandbox` creates and seeds in one transaction. Set `__Host-firstcall_sandbox` after commit. Use 32 random bytes, HttpOnly, Secure, SameSite=Strict, Path=/, no Domain and Max-Age up to 86,400 seconds. Repeat POST reuses a live company without renewal. A stale cookie grants no access. The POST starts a new company within the creation limits. Read tokens only from cookies and omit them from logs. Require exact Origin on every allowed write. Set `Cache-Control: no-store`.
- Reuse the seed rules with a unique company UUID and slug. Copy the display name, team names, team slugs, items and agents. Prefix source slugs with the company UUID and omit external credentials and origins. The seed looks up sources by globally unique slug (firstcall/seed.py:29–46,49–96, firstcall/db.py:109–126). Use PR5a’s all-week 00:00–23:59, Late at 1.5 minutes and Very late at 4 minutes (firstcall/seed.py:53–67, firstcall/core/escalation.py:30–34).
- Listings are team items. Sorted items and team labels go into the prompt and schema. IDs, timing and source slugs do not enter that context (firstcall/db.py:89–95, firstcall/pipeline/process.py:58–79, firstcall/pipeline/model_read.py:59–61,95–111). Verify an exact recording hit with the same raw input, model and schema (firstcall/model/recordings.py:38–45). Start with an empty board.
- Seed a passwordless salesperson and lead per team and one admin. Default to North’s salesperson. `GET /api/sandbox` returns the cast, current viewer and expiry. `POST /api/sandbox/persona` selects a user UUID from that company’s cast. Resolve the viewer under the company lock using existing role rules (firstcall/board/accounts.py:75–98,127–151,273–278, firstcall/board/routes.py:176–203). Keep local session and CSRF. Exclude sandboxes from local sign-in’s cross-company email lookup (firstcall/board/accounts.py:193–205).

### Route table

Use one beta table keyed by method and template. Match in router order with the router’s matcher. Unknown and closed routes return `404 {"detail":"not found"}` before handler work. Use explicit beta web routes and confine assets to their build roots. Keep the local catch-all (firstcall/api.py:170–211).

| Access | Method and paths |
| --- | --- |
| Public | GET `/`, `/results`, `/results/`, `/healthz`, `/signin` (beta start screen), `/assets/{path:path}`, `/fonts/{path:path}` |
| Public | POST `/api/sandbox` |
| Public | GET web shells `/pool`, `/pool/{team_id}`, `/mine`, `/leads/{lead_id}`, `/unassigned`, `/dashboard`, `/waiting`, `/tray`, `/tray/{message_id}`, `/alerts` |
| Sandbox | GET and DELETE `/api/sandbox`, POST `/api/sandbox/persona`, POST `/api/sandbox/intake` |
| Sandbox | GET under `/api` for `/session`, `/dashboard`, `/teams`, `/teams/{team_id}/members`, `/leads`, `/leads/{lead_id}`, `/escalations`, `/tray`, `/tray/{message_id}`, `/users` |
| Sandbox | POST under `/api/leads/{lead_id}` for `/claim`, `/release`, `/return`, `/reassign`, `/move`, `/place`, `/notes`, `/outcome`, `/nurture`, `/resume`, `/reopen`, `/suggestions/{suggestion_id}/confirm`, `/suggestions/{suggestion_id}/dismiss` |
| Sandbox | PUT `/api/leads/{lead_id}/profile`, DELETE `/api/leads/{lead_id}`, POST `/api/tray/{message_id}/rescue` |
| Closed | POST and OPTIONS on `/intake/{slug}` and `/intake/{slug}/{token}` |
| Closed | GET `/api/csrf`, POST and DELETE `/api/session`, POST `/api/leads/{lead_id}/voice`, GET `/api/inbox`, POST `/api/inbox/{email_id}/read`, GET `/api/push/key`, POST and DELETE `/api/push/subscriptions`, POST `/api/users`, PATCH `/api/users/{user_id}`, PUT `/api/users/{user_id}/password` |
| Closed | GET `/inbox`, `/account`, `/admin/users`, `/manifest.webmanifest`, `/sw.js` |

Inventory: firstcall/api.py:170–194, firstcall/board/routes.py:387–932, web/src/main.ts:21–34. Link “Try the demo” to the beta start screen. Start on click, confirm the cookie works, and offer persona switching and Delete now. Public shells hold no company data. Send visitors without a live sandbox to the start screen. Clear old views and ignore pending responses on switch.

Resolve scope only from the cookie. Foreign path, query and body IDs get the same 404 as missing IDs. Check path ownership before body validation. Check parents then child and target IDs before side effects. The list accepts unchecked team IDs for admins, and reassign locks the user before checking the lead (firstcall/board/routes.py:469–536,769–791, firstcall/board/leads.py:207–245, firstcall/board/suggestions.py:109–124). Check these in the beta path, preserving local validation and errors. Push registration is closed because it can replace another user’s subscription by endpoint (firstcall/board/routes.py:827–862).

Sandbox intake caps JSON at 8 KB. Derive the site-form source from the cookie company. Check scope and Origin before body read. Reuse rate limits and deduplication, store and enqueue in the sandbox transaction (firstcall/api.py:98–153, firstcall/intake/store.py:44–102, config/demo.yaml:70–82). Refuse public intake and preflight before lookup or body read. Exclude sandbox sources from local lookup, CORS cache and secret rotation (firstcall/api.py:67–89,155–188, firstcall/seed.py:99–112). Require exactly one non-sandbox company for operator user commands. Refuse sandbox replay targets (firstcall/cli.py:63–90,466–539, firstcall/demo/replay.py:222–246).

### Delete and sweep

Delete now marks the session ended before answering and clears its cookie. Expiry denies access at 24 hours and marks the session ended. The beta scheduler and one-shot tick sweep ended sandboxes after the roughly five-minute grace period, oldest first, one company per transaction. Skip running jobs. If a late write blocks deletion or violates a foreign key, roll back and retry next pass. Sweep even when the model is off (firstcall/db.py:67–68, firstcall/pipeline/worker.py:70–83,201–222, firstcall/cli.py:150–169).

One transaction deletes rows filtered by company ID, in this order:

1. Mark the company’s leads deleted so the append-only outcomes trigger permits removal. Clear the nullable `messages.lead_id` to break the lead/message FK cycle (migrations/versions/0009_notes_contacts_outcomes.py:95–109, firstcall/db.py:163–164,185–187).
2. Delete `push_sends`, `alerts`, `push_subscriptions`, `inbox_emails`, `jobs`, `model_calls`, `followups`, `followup_runs`, `escalations`, `contacts`, `note_suggestions`, `voice_audio`, `lead_profiles`, `outcomes`, `lead_events`, `activities`, `identities`, `notes`.
3. Delete `leads`, `messages`, `sources`, `user_sessions`, `memberships`, `sandbox_sessions`, `users`, `agents`, `teams`, any company `budget_ledger` rows and finally `orgs`. Shared spend and process heartbeats carry no sandbox data. The only existing FK delete action sets a reference to NULL. Voice bytes live in the database (firstcall/db.py:109–640,642–645).

### Limits and checks

Allow ten new sandboxes per address per hour and at most 300 live. Reuse the IP normalization and limiter (firstcall/intake/limits.py:17–59). Allow 200 messages and 30 paid reads per sandbox. Enforce shared counts atomically at admission. Treat each reserve as a paid attempt. Keep limits hidden until refused. Show “Model limit reached. Try again tomorrow.” from the caller’s message or note budget reason (firstcall/db.py:169–173, firstcall/notes/reader.py:127–131). Shared spend survives deletion.

- Check POST-only creation, cookie hash and attributes, reuse, rollback, stale and ended cookies, exact Origin, rate and capacity limits.
- Compare seed and timing and replay a committed answer without transport.
- Cover every table entry and registered method/template, including closed paths, wrong verbs and an unlisted route.
- Compare foreign path, query and body IDs to missing IDs. Confirm A’s rows stay unchanged when B acts and lists show only B’s data.
- Prove closed intake refuses before body read. Check replay-safe source config, bounded intake, deduplication and stored and paid counts.
- Verify browser start, persona roles, old-view cleanup, immediate Delete now refusal and expiry.
- Delete rows in every company table, including audio and outcomes. Prove a failed sweep rolls back and the next pass erases only the ended company.
- Run targeted pytest, lint and the web build. CI owns the rest (.github/workflows/verify.yml:19–25,27–54,71–87).
