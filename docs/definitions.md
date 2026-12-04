# Definitions

These terms are fixed. Code, tests and docs use them with exactly these meanings.

## Who

- **Org:** one company using Firstcall. Every domain table has a non-null `org_id`.
  v0.1 runs one org, the demo company. The column exists so isolation per company can come later.
- **Team:** a group of salespeople covering a territory, location or product line. Each team has
  an IANA time zone and business hours (default Monday to Saturday, 09:00 to 18:00 local).
- **User:** a person who signs in with email and password. A user has one or more roles.
- **Roles:**

  | Role | Scope | Can |
  |---|---|---|
  | Salesperson | Their teams | See the team pool and their own leads. Claim, release, note, set outcome on their own leads. |
  | Team lead | Their teams | Everything a salesperson can, on every lead in their teams. Reassign, return to pool, reopen, see the dashboard for their teams. |
  | Monitor | Whole org | See the Unassigned pool and the Not-a-lead tray. Place a lead into a team. No access to notes on team leads. |
  | Admin | Whole org | Everything, plus users, teams, sources, CRM endpoints and deletion. |

- **Access rule:** a lead, its messages, notes and profile are visible only to users whose role and
  teams cover it. A lead a user cannot see answers 404, never 403, so its existence does not leak.

## What comes in

- **Source:** a configured intake endpoint. It has a kind (email, form or call service), an auth
  method, a field mapping and an optional default team.
- **Message:** one delivery from one source, stored raw before anything else runs.
- **Delivery key:** how a repeat delivery is spotted.
  - Email: the source plus the `Message-ID` header. A `Message-ID` over 200 characters, or with
    characters that cannot be printed, is replaced by its SHA-256, so it fits the key and a
    redelivery still matches. With no `Message-ID`, or with headers over the read budget, the
    key is the SHA-256 of the raw message.
  - Form and call service: the source plus the provider's delivery id header, when the source names one.
    Otherwise the SHA-256 of the body, but only within 10 minutes. The same body after 10 minutes is a
    new message, because a buyer can genuinely send the same form twice.
  - A repeat delivery returns 200 with `duplicate_delivery` and the original message's id. It
    stores nothing new, so `duplicate_delivery` is an answer, not a message status.
  - **Re-forwards:** a message with a new `Message-ID` whose cleaned body (forward headers stripped)
    matches a message already on the same lead within 24 hours ends as `duplicate_content`. It adds no
    activity and sends no alert.
- **Read budget:** the most a message may hold before the rules read it. Over any limit, the
  message ends `failed` with the limit in its reason, and its raw bytes stay stored. Nothing is
  cut short to fit, because a cut could drop the line that names the buyer.
  - Text: 200,000 characters, 4,000 lines, and 4,000 characters in one line.
  - Email headers: 64,000 characters in all. Eleven headers are also capped at 4,000
    characters each: the ones the rules read (From, Reply-To, Subject, Date, and Message-ID
    at intake), the ones the email library parses to find the body (Content-Type,
    Content-Disposition, Content-Transfer-Encoding), and To, Sender and MIME-Version, which
    are capped though not read. Other headers, such as a long References chain, count only
    toward the total; the library can still parse Content-ID inside multipart/related.
  - Email structure: at most 100 parts, the message itself included, and at most 10 levels of
    nesting, the message itself being the first.
  - Nesting deep enough to overflow Python's stack, in email or JSON, is refused the same way.
  - Email is parsed with the standard library's default policy. A policy hook checks each
    header against the budget before the library parses it.
- **Arrival time:** the moment Firstcall commits the raw message, from the database clock in UTC.
  Every timer starts here.
- **Source time:** the time the message claims for itself: the email `Date` header, or for forwarded
  portal mail the original send time found in the body. It is stored and shown on the lead. It never
  starts a timer, so a wrong sender clock can never make a negative wait.
- **Category:** lead, vendor, support or spam. Every message gets one, forms included.

## Intake

- **Auth method:** how a source proves a post is its own. One of three:
  - Basic auth: a user and a password. The password is stored as an argon2id hash.
  - Form key: a random value at the end of the source's URL, stored as a SHA-256 hash. It sits
    in a public web page, so it names the source rather than proving who posted. A form source
    is protected by its honeypot, its rate limits and the spam check. The api runs with its
    access log off, so the key never reaches a log.
  - Signature (HMAC): the sender signs the timestamp and body with a shared secret, sent in the
    `Firstcall-Timestamp` and `Firstcall-Signature` headers. A timestamp more than 5 minutes
    off is refused. The secret lives in an environment variable the source names.
- **Honeypot:** a form field hidden from people. Only bots fill it, so a post with it filled is spam.
- **Intake answers:**
  - 202: stored. 200: a repeat delivery (see Delivery key).
  - 401: bad credentials. 404: unknown source, or any public intake address when
    `FIRSTCALL_ENV=beta`.
  - 413: the body is over 10 MB for email or 1 MB for a form or call service, checked while the
    body streams in, so a chunked upload without a length is cut off too.
  - 415: the wrong content type: `message/rfc822` for email, `application/json` otherwise.
  - 429: too many posts. Each client address may post 30 times a minute, before anything else
    is checked. Each source may take 60 posts a minute, counted only after auth passes, so a
    stranger cannot use up a real sender's allowance.
  - 503: the database refused the write; nothing was stored and the sender should retry.
- **Client address:** the connection's peer address. An IPv6 client is counted by its /64.
  `X-Forwarded-For` is read only when `FIRSTCALL_TRUST_PROXY` is set. Then the client is the
  entry `FIRSTCALL_TRUSTED_HOPS` places from the right (default 1), because each trusted proxy
  appends the address it saw and anything further left came from the client.
  In beta the api refuses to start without both settings.
- **Allowed origins:** the web pages, per source, that may post to it from a browser (CORS). An
  answer to a listed origin carries `Access-Control-Allow-Origin`; any other origin gets none,
  so the browser hides the answer.

## Message statuses

- **Working:** `received`, `processing`.
- **Terminal:** `lead_created`, `attached` (added to an existing lead as activity), `not_a_lead`
  (vendor, support or spam, kept in the Not-a-lead tray), `duplicate_content`,
  `failed` (with a reason: retries exhausted or unparseable).
- The raw message and its job are written in one transaction, so a message never exists without a job.
- Every message ends in a terminal status with a non-empty reason. Nothing leaves a terminal status,
  except that a monitor or admin can move a `not_a_lead` message into the leads ("rescue"), which
  records a `lead.rescued` event.

## The lead

- **Lead:** one person interested in buying, inside one team or the Unassigned pool. The first
  message creates it. Later messages from the same person attach to it as activity.
- **Identity:** the buyer's normalised phone (E.164) and lowercased email. Agent contacts, portal
  relay senders and call-tracking numbers are never identities.
- **Compatible name:** a phone match may join a lead when both first names are equal, or when
  the message has no name. A message that has a name never joins a nameless lead on phone
  alone. Rules leave a lead nameless when they cannot find the name, so a nameless lead says
  nothing about who it is.
- **Pool:** the unclaimed leads of one team. **Unassigned** is the pool for leads with no team; the
  monitor watches it.
- **Claim:** a salesperson takes a pool lead. The first claim wins.
- **Real contact:** a logged call, text, email or meeting between the owner and the buyer, in
  either direction. It is logged only by a person: by choosing an action on a typed note, or by
  confirming, with one tap, an action the model found in a note or voice memo. Nothing is logged silently.
- **Touch:** the same as a real contact. Follow-ups count touches.

## Lead states

Open states: `pool`, `owned`, `nurture`. Closed states: `won`, `lost`, `not_real`.
`nurture` is open: the owner keeps the lead on a slow rhythm. `lost` needs a reason and may
name a competitor.

| From | To | Trigger | Who |
|---|---|---|---|
| (none) | pool | A message creates the lead | System |
| pool (Unassigned) | pool (a team) | Place | Monitor, admin |
| pool | owned | Claim | Salesperson or team lead of that team |
| owned | pool | Release | Owner |
| owned | pool | Return to pool | Team lead, admin |
| owned, nurture | pool | Owner left (deactivated or removed from the team) | System |
| owned, nurture | owned, nurture (new owner) | Reassign | Team lead, admin |
| any open | pool (another team) | Move team | Team lead of the current team, admin |
| owned | nurture | Set nurture | Owner, team lead |
| nurture | owned | Resume, or the buyer writes again | Owner, team lead, system |
| owned, nurture | won, lost, not_real | Set outcome | Owner, team lead |
| lost, not_real | owned (same owner, if still active) or pool | The buyer writes again: reopened | System |
| won, lost, not_real | owned or pool | Manual reopen | Team lead, admin |
| won | won | The buyer writes again: activity added, owner alerted (team lead if no owner) | System |

Any transition not in this table is refused. Every transition writes one **lead event**
(see Events) in the same database transaction.

## Speed to lead

- **Time to claim:** first claim minus arrival.
- **Time to first real contact:** the first real contact by any owner minus arrival.
- Both are stored in wall-clock minutes and in business minutes of the lead's team. A lead that
  arrives outside business hours starts counting at the next opening. The dashboard headline is
  business minutes; wall-clock is one click away.
- **Returned to pool or reopened:** the first figures stand. The board shows when the lead re-entered the pool.
- **Placed from Unassigned:** arrival stays the same, so time spent in Unassigned counts toward time to claim.
- **Pool stay:** one spell of a lead in a pool. It starts at arrival, and again each time the lead
  goes back into a pool: released, returned, moved, placed, sent back because its owner left, or
  rescued from the Not-a-lead tray.
- **Wait:** business minutes since the current pool stay started. For a lead in Unassigned, which
  has no hours, it is wall-clock minutes.
- **Urgency label:** what a pool lead's wait reads as. New under 5 minutes, Waiting from 5, Late
  from the team's first escalation level, Very late from its second. In Unassigned, Late is 15
  minutes and Very late 60. The labels use the escalation clock, so a lead turns Late when its
  team leads are told.

## Escalation

Times are business minutes of the lead's team, counted from the start of the current pool stay.
Unassigned has no hours, so its times are wall-clock minutes. A team changes its minutes under
`escalation` in its config, with `team_unclaimed` and `team_still_unclaimed`.

| Situation | After (default) | Who is told | How |
|---|---|---|---|
| Unclaimed in a team pool | 15 min | Team leads of that team | Push and email |
| Still unclaimed | 60 min | Admins and the monitor | Push and email |
| In Unassigned | On arrival | The monitor | Push and email |
| Still in Unassigned | 15 min | Admins | Push and email |
| Owned, no real contact | 240 min | Owner, then team leads 60 min later | Push and email |

Each escalation is stored once per lead, level and pool stay, so a repeated scheduler run cannot
send it twice, and a lead that goes back into a pool can escalate again. A team whose hours or
escalation minutes do not read is logged and skipped, and the other teams still escalate.
The owned, no real contact level is not built yet.
There is no automatic release: taking a lead away from a salesperson is a team lead's call.

## Cadence and follow-ups

- **Cadence:** when the owner should next be in touch. It is set per team in config.
- **Default new-lead cadence:** touches due on days 0, 1, 3, 7, 14 and 30 after arrival, then the
  team's steady rhythm (weekly by default). This front-loaded shape is common in published sales
  playbooks; it is a starting point each team can change.
- **Steady rhythms:** daily, weekly or monthly. Nurture leads use monthly.
- **Follow-up:** a task opened on the date a cadence step falls due, when no touch has happened
  since that date. It never contacts the buyer. Done on or before its due date is on time.
  A lead has at most one open follow-up; a later run updates it instead of adding another.
  A touch closes it as done when it happened at or after the moment the follow-up was created
  or last moved to a newer step (its `moved_at`), or on or after its due date in the team's time.
  A contact confirmed late from an older note keeps its own date, so it closes nothing newer.
  The lead leaving its owner (back to a pool, or closed) cancels it.
  A step on a day the team is closed moves to its next open day.
  Its suggested next step is a rules-based line from the cadence step and the profile gaps (for
  example "No contact in 6 days. Budget not known yet."). No model call.

## Buyer profile

The profile follows BANT, a public sales framework:
- **Budget:** free text, plus an optional range.
- **Authority:** decision maker, shares the decision, not the decision maker, or unknown, plus who else decides.
- **Need:** free text.
- **Timeline:** free text, plus an optional month.
- **Notes:** free text.

The model fills the profile from typed notes and voice memos. A person's edit always wins over the model.
Field by field, a model value from a newer note replaces one from an older note, an empty model
value never clears a field, and each note's other facts add one line to Notes. The budget's lower
and upper bounds come from one note together, so two notes never combine into a range neither
gave.

- **Suggested contact:** a call, text, email or meeting the model read in a note, with the note's
  own words that show it happened. It logs nothing until a person confirms it. Confirm logs one
  contact, dated when the note was written and made by its author; Dismiss logs none. The owner,
  a team lead of the lead's team or an admin may do either, and Confirm waits while the lead is
  not owned or in nurture. A kind the note already logged closes as already logged.
- **Needs a model key:** a note no model has read yet, because there is no key, the model is
  switched off or down, or the day's budget is spent. The note is kept as typed; a later pass
  reads it once a model answers. Notes written before the reader existed start in this state.
- **Couldn't read this note:** the model answered, but the answer was not usable: not a JSON
  object, a value of the wrong type, a dollar figure above a trillion, or an authority or
  action kind outside the list. A note whose read job fails every try ends the same way. The
  note is kept as typed and is never sent again, so it is never paid for twice. A negative budget bound is read as no bound, and a month that is not
  `YYYY-MM` as no month; neither makes an answer unusable. A suggested contact whose quote is
  not in the note is dropped.

## Outcomes

Won, nurture, lost (reason required, competitor optional) or not real. Outcomes are kept as an
append-only history, so a reopen never erases one.

## Events

- **Lead event:** an append-only row written in the same transaction as the change it records. It has
  an event id (UUIDv7), the org, the lead, a per-lead sequence number, a type and a payload.
- **Types:** `lead.created`, `lead.placed`, `lead.claimed`, `lead.released`, `lead.returned`,
  `lead.reassigned`, `lead.moved_team`, `lead.rescued`, `lead.activity`, `note.added`, `contact.logged`,
  `followup.created`, `followup.done`, `followup.cancelled`, `lead.outcome`, `lead.reopened`,
  `lead.deleted`.
- The lead events table is the outbox: because each event commits with its change, a crash after
  commit loses nothing. Webhook delivery reads from it.

## The public demo (beta)

- **Visitor demo (sandbox):** a company created for one visitor when `FIRSTCALL_ENV=beta`. It has
  demo timing, the cast from `config/demo.yaml` and an empty board. It is quiet: it sends no
  alerts and is never reread in the background.
- **Demo session:** the row that ties a browser to its demo. It keeps a SHA-256 hash of the
  cookie, the selected person, when it was made, when it ended, and how many paid reads it
  has used. A demo is live for 24 hours from creation unless it is ended first.
- **Route table:** the list that sorts every beta route as public, demo-only or closed. See
  [the board doc](board.md#the-public-demo-beta).
- **Demo limits:** 10 new demos per client address per hour, 300 live demos on the site, 200
  messages per demo, and 30 paid model reads per demo. The 30-read count is checked together
  with the site's daily cap; an answer replayed from a recording is not a paid read. A refused read is treated like any budget refusal: the lead's notes show
  "Model limit reached. Try again tomorrow." Each limit shows only when it is hit.
- **Ended demo:** a demo whose visitor pressed **Delete now**, or whose 24 hours passed. It
  can no longer be reached.
- **Sweep:** the scheduler pass, run on each `tick` in beta, that erases demos ended more than
  five minutes ago. Each demo is erased in one transaction, rows in a fixed order, and every
  row for it goes. It skips a demo that has a running job or whose rows are locked by a late
  write, and tries it again on the next pass.

## The model read

- **Model read:** one model call per message, which reads the message into the same fields
  as the rules read. The model is `FIRSTCALL_MODEL_NAME`; Claude Haiku 5.5 is the one chosen
  (ADR-002), and only Claude models on the Anthropic API are wired. Unless the category's
  field method is `model`, a message the rules already call spam (a honeypot or a listed
  spam sender) is not sent. An email is shown to the model as its From, Reply-To, To,
  Subject and Date headers and its decoded body text; a form or call post as its JSON.
- **Gateway:** the only code that calls a model. Before each call it checks, in order, the
  kill switch, the mode, the key and the budget.
- **Kill switch:** `FIRSTCALL_MODEL_OFF=1`. While it is set, no model call is made.
- **Daily cap:** the most the model may spend per day. Spend is kept in a ledger, so a
  restart does not reset it. Outside beta the cap is per org and UTC day
  (`FIRSTCALL_MODEL_DAILY_CAP_USD`, default $1.00). With `FIRSTCALL_ENV=beta` it is one
  fixed $1.00 cap for the whole site per UTC day, shared by every company, and that
  setting is ignored.
- **Budget pre-check:** before a call, its worst-case cost is reserved in the ledger; a call
  that could take the day past the cap is refused. After the call the real cost replaces the
  reservation. A failed attempt keeps its reservation, because a provider may bill a call
  that timed out on our side, so the ledger can read high but never low. Outside beta the
  worst case is the prompt at one token per three characters plus a full-length answer. In
  beta it is one token per UTF-8 byte of the system prompt, the user message and the answer
  schema, plus a full-length answer, rounded up. That is a deliberate over-estimate, so a
  call can be sent to rules only while a little budget is left. The settlement lands on the
  UTC day the call was reserved. Each retry, and the second request made when the provider
  refuses the structured-output schema, reserves again in beta.
- **Unreadable answer:** an answer that is not a JSON object, has a value of the wrong type,
  or names a category, item or team outside its list. It is charged and treated as no answer.
- **Field method:** how one field is filled, set per field in `config/field_methods.yaml`.
  `rules` keeps the rules value, `model` takes the model's, and `combined` keeps the rules
  value unless the rules found nothing or marked the field unsure. A rules spam signal (a
  honeypot or a listed spam sender) still decides the category under `combined`.
- **No answer:** the kill switch, offline mode, no key, the budget, the model down (two attempts
  failed), or an unreadable answer. The lead is still created from the rules read, the category fails open
  (anything the rules do not call spam is a lead), and the message is marked `needs_reread`.
- **Reread:** the scheduler reads `needs_reread` messages again once the model answers. A
  reread fills only a lead's empty fields. It never closes or moves a lead and never changes
  a field a person edited. A filled phone or email becomes an identity only when no other
  lead holds it. When the model says the message is not a lead, the lead stays and gets a
  flag for the monitor. Only messages that created a lead are reread. Messages of a quiet
  company are not reread.
- **Quiet company:** a company on demo timing, one filled by `demo replay`, or a visitor demo. It never gets
  a push or an email digest, and its notes and messages are not reread in the background.
  Its escalations still fire and are recorded, but queue no alert. Its first read of a new
  message still uses the shared cap.

## Model modes

`FIRSTCALL_MODEL_MODE` picks one:

- **offline** (the default): no model calls. Every message takes the rules path and is marked
  `needs_reread`.
- **replay:** answers recorded from live runs, keyed by the SHA-256 of the model, the system
  prompt, the user message and the answer schema. A miss raises an error, so evals and tests
  fail loudly.
- **record:** live calls whose answers are saved. Refuses any input that is not from the synthetic generator.
- **live:** real calls, under the budget guard. In beta, a request that already has a recorded
  answer is answered from it first, costs nothing, is logged as `replay` and still works after the
  site's daily cap. Outside beta, live mode never reads recordings.

Every model answer in a committed report comes from a live call to Claude Haiku 5.5 on the
Anthropic API, saved in `evals/recordings/`. No report holds a simulated answer; only tests
use a fake model.
