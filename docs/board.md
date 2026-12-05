# The board

The board is the web app where people see leads, claim them and get alerts. Words in bold
on first use, such as **pool stay**, are defined in [definitions.md](definitions.md).

## Who signs in

Each person signs in with an email and a password. A password needs at least 12
characters, and a user with no password cannot sign in. A session lasts
`FIRSTCALL_SESSION_DAYS` days (default 7). Setting a password ends the user's other
sessions. Sign-in allows `FIRSTCALL_SIGNIN_RATE_PER_MINUTE` tries a minute (default 10) per
client address and per email.

What each role may do is in the roles table in [definitions.md](definitions.md#who). The
pages each person gets follow from it:

| Who | Pages |
|---|---|
| A member of a team (salesperson or team lead) | Pool, My leads |
| Monitor or admin | Unassigned, Waiting longest, Not-a-lead tray |
| Admin | Users |
| Everyone | Inbox, Alerts on this device, Account |

A person can hold both a team role and an org role and then gets both sets of pages. An
admin adds people, sets their roles, teams and passwords, and deactivates them on the Users
page. Deactivating someone ends their sessions and sends their open leads back to their
pools. Removing someone from a team sends their open leads in that team back to its pool.

## Claiming

A new lead waits in its team's **pool**, and every member of the team is alerted. The
first person to press Claim gets the lead. A teammate who pressed at the same moment sees
"Already claimed by a teammate". Only an active member of the lead's team can claim it, so
a lead in Unassigned must be placed in a team first.

The owner can release a lead back to the pool. A team lead or admin can return it to the
pool, give it to another member of the team, or move it to another team.

Lists refresh every 15 seconds while the page is open in a visible tab.

## Wait timers and urgency labels

Every lead in a pool shows its **wait** and an **urgency label**: New, Waiting, Late or Very
late. The wait counts business minutes, the minutes inside the team's open hours, from the
start of the lead's current **pool stay**. A lead that goes back into a pool starts a new
stay, so a lead placed from Unassigned or rescued from the tray is not late the moment it
lands. The labels use the escalation clock and minutes, so a lead turns Late at the moment
its team leads are told. The exact minutes are under
[Speed to lead](definitions.md#speed-to-lead) and [Escalation](definitions.md#escalation).

**Time to claim** is different: it counts from arrival, not from the pool stay, and is set
once, by the first claim.

The Waiting longest page, for monitors and admins, lists every unclaimed lead that reads
Late or Very late, then the escalations that went out.

## Unassigned and the Not-a-lead tray

**Unassigned** holds leads the rules could not place in a team. Monitors are alerted when
one arrives, and a monitor or admin places it in a team. Placing starts a new pool stay;
time to claim keeps counting from arrival.

The **Not-a-lead tray** holds messages read as vendor, support or spam. A monitor or admin
can open one and rescue it. A rescue reads the stored message again, with the model's
stored answer and no new model call, then treats it as a lead: it creates a new lead or
attaches to the buyer's existing one. The lead's history records the rescue and who did it.

## Notes

The owner, a team lead of the lead's team or an admin can add a note to a lead. Saving a note
never waits on the model: the note is stored first, and the worker reads it in the
background. The lead page shows one of these under the note:

- **Reading this note…** while the read is queued or running.
- **Needs a model key** when no model could answer: no key, the model switched off or down, or
  the day's budget spent. The note stays as typed and is read later, once a model answers.
  Notes written before the reader existed start here.
- **Couldn't read this note** when the answer was not usable. The note stays as typed and is
  not read again.
- The **tidied note** and its **suggestions** when the read worked.

The lead page checks again every 15 seconds while a note is waiting for its transcript (see
[Voice memos](#voice-memos)) or its read. That check does not redraw while a form on the
page is being edited, or a memo is being recorded or sent, so it never loses unsaved typing.
Saving something does redraw the page: a memo the server accepts reloads it, which replaces
anything typed but not saved in its other forms.

A read can update the buyer's profile (budget, authority, need, timeline). It never changes
a field a person set, and the profile form sends only the fields the person changed. The
merge rules are in [definitions.md](definitions.md#buyer-profile).

A **suggestion** is a call, text, email or meeting the note says already happened, with the
note's own words next to it. It logs nothing by itself. Confirm logs one contact, dated when
the note was written and made by the note's author. Dismiss logs none. A suggestion can be
closed once: a second click gets "already closed" (409). Confirm needs the lead to be owned or
in nurture. If the note itself already logged that kind of contact, the suggestion closes as
already logged. Deleting a lead deletes its suggestions and read jobs.

### Voice memos

Whoever may add a note may record a memo instead, under the note form: **Record a memo**,
then **Stop and send**, with a timer that stops the recording itself just short of 3:00. Or
**Send a recording** picks a file; a known extension sets the type sent, as browsers often
give none. The memo takes the form's "This note records" pick, as a typed note does. Saving
a typed note or any other action while recording, or while the browser asks for the
microphone, drops the memo unsent. A recording that fails is never sent. The page records in
the first of WebM, MP4 or Ogg the browser can make.
The microphone needs HTTPS outside localhost; without it the page offers only the file.

The memo shows at once as a **Voice** note saying **Transcribing…**. Once the transcript is
saved it becomes the note's text, read like a typed note's: **Reading this note…**, or
**Needs a model key** when there is none. One that cannot be transcribed says
**Couldn't transcribe this memo. Record it again.**

The page posts the memo as the raw body to `POST /api/leads/{id}/voice?action=…`, with its
type in `Content-Type`. Before anything is stored the api refuses:
- a fourth memo from someone with three still waiting (429), or any memo while ten minutes of
  audio already wait in the org (503), before reading it;
- any memo while the api is already checking two (503), also unread;
- over 5 MB (413), read no further than that;
- anything but WebM, MP4, WAV, MP3 or Ogg audio, judged by the file's first bytes, sent under
  a type that does not fit them, or holding anything but one Opus, AAC, PCM, MP3 or Vorbis
  audio stream (415);
- over 3 minutes, measured by decoding it rather than trusting its header (422).

An accepted memo is a note with no text yet, waiting to be transcribed, and a picked contact
is logged at once. A separate transcriber process (`firstcall worker --kind transcribe`)
turns it into text with faster-whisper on the CPU, with no key (ADR-005); the main worker
never takes this work, so new-lead alerts never wait behind a memo. The transcript becomes the
note's text and is read like a typed note, so with no model key the note keeps the
transcript and says it needs one. A memo that cannot be transcribed (no speech, unreadable
audio, too long, or out of retries) fails, and the person records it again; a contact they
picked stays.

The audio is deleted when transcription ends, either way, and the scheduler fails any memo
still waiting 30 minutes after upload and deletes its audio, even when no transcriber runs.
Deleting a lead deletes its waiting audio too. Deleted means the row is gone at commit; the
bytes stay in Postgres's write-ahead log and backups until those turn over. While the api
checks a memo, ffmpeg reads it from a temporary file with no name on disk, so a crash leaves
nothing behind.

## Alerts

Alerts go to the in-app Inbox, by email, and by web push. Nothing is ever sent to a buyer.

| What happened | Who is alerted |
|---|---|
| A new lead | Everyone in its pool: the team's members, or the monitors for Unassigned |
| A lead went back into a pool, was placed or was moved | Everyone in the pool it entered |
| A lead was given to someone | The new owner |
| The buyer wrote again on an owned lead | The owner |
| An escalation fired | The people its level names |

A demo-timing, replay or visitor-demo company is quiet: the rows above still happen, but no
alert is queued, so nothing reaches the Inbox, push or email for it. Its leads and escalation records stay.

**Email digests.** Email goes out as one digest per person and team, once the oldest
waiting alert in it is `FIRSTCALL_DIGEST_SECONDS` old (default 60). A digest that fails is
tried again after a wait that doubles each time; after `FIRSTCALL_EMAIL_RETRIES` retries
(default 3) its alerts are marked failed. `FIRSTCALL_EMAIL_BACKEND` picks where digests
go: `inbox` (the default) keeps them in the app's Inbox page, and `smtp` sends them to
`FIRSTCALL_SMTP_HOST` and `FIRSTCALL_SMTP_PORT`. The Inbox page shows only the plain-text
body, and its links to leads come from the server, never from the text.

The hosted beta fixes `FIRSTCALL_EMAIL_BACKEND` to `inbox` in every service, so it never
sends email. It runs no mail server.

**Checked again at send time.** Right before a push or a digest goes out, each alert is
checked against the person's access now: they must still be active and still able to see
the lead. Someone who leaves a team loses the pending alerts for that team's leads they can
no longer see; a monitor or admin still sees every lead, so theirs stay.

**The allowlist.** Email goes only to one plain address that belongs to an active user of
the org. It is refused when the address is a buyer's, meaning an identity or contact of any
lead, or when the part before the @ is a buyer's phone number, which is how email-to-text
gateways are addressed. A display name, a list of addresses, quotes, brackets or an encoded
word is refused too. The sender of a message in the Not-a-lead tray is not a buyer; once a
message is rescued, its sender is.

**Web push.** Push needs a VAPID key pair, `FIRSTCALL_VAPID_PRIVATE_KEY` and
`FIRSTCALL_VAPID_PUBLIC_KEY`. Without the private key, push is off and email still goes out.
Each person turns push on for a device on the Alerts on this device page; the browser asks
for permission only after they press the button. On an iPhone, Firstcall must first be
added to the Home Screen. The worker sends pushes right after each message it processes,
and the scheduler sends the ones escalation queues. Tapping a notification opens a page of
this app only.

**The push host list.** A browser gives each device an address on its vendor's push
service. Firstcall sends only to hosts on `FIRSTCALL_PUSH_HOSTS`, a JSON list such as
`'["fcm.googleapis.com", ".notify.windows.com"]'`. An entry that starts with "." matches any
subdomain of it. The default list holds the Chrome, Firefox, Apple and Windows push
services. An address must be https on port 443 to a host name on the list, never an IP
address. It is checked when a device subscribes and again before every send, and the send
goes to an address rebuilt from the checked parts. Each send waits at most 5 seconds and
reads at most 16 KB of the answer. A device whose push service answers 404 or 410 is
removed. `FIRSTCALL_PUSH_ALLOW_HTTP` lets tests use a fake push service over plain http;
it is refused when `FIRSTCALL_ENV=beta`.

**Links in alerts** point at `FIRSTCALL_BASE_URL`, the address people open the board at.
With `FIRSTCALL_ENV=beta`, it must be the board's public `https` address, and it also names the
only web origin that may change anything in the demo.

## The public demo (beta)

With `FIRSTCALL_ENV=beta` the app serves one thing: a private demo for each visitor. There is
no sign-in, no invite code and no way into a real company.

**Startup checks.** In beta the api refuses to start unless `FIRSTCALL_TRUST_PROXY` is on and
`FIRSTCALL_TRUSTED_HOPS` is at least 1, because visitors are counted by the address the
reverse proxy forwards. Any process refuses to start in beta when the model is live and
`FIRSTCALL_MODEL_KEY` is empty, unless `FIRSTCALL_MODEL_OFF` is set. The runbook is in the
README's "Run the hosted beta".

**Starting.** The start screen first asks the visitor to **Pick your business**: Home builder
(picked by default), Software (SaaS), Auto dealer or Insurance agency. **Try the demo** then posts to
`POST /api/sandbox?industry=<slug>`. That builds a new company from the chosen industry pack
in `config/industries/` with demo timing and an empty board, plus a cast: a salesperson and a
team lead for each team, and one admin. The visitor starts as the salesperson of the pack's
first team (North for Home builder, Small Business for Software, New Vehicles for Auto dealer,
Personal Auto for Insurance agency). An unknown industry gets 400.
The demo's industry is stored on its sandbox row, and `GET /api/sandbox` returns it with the
company name, the first team and the pack's words for an item, several items and the person
writing in (listing, listings, buyer for Home builder; product, products, prospect for
Software; option, options, shopper for Auto dealer; policy, policies, prospect for Insurance
agency). The server stores only a SHA-256 hash of a random 32-byte
secret. The secret itself goes to the browser as the `__Host-firstcall_sandbox` cookie
(HttpOnly, Secure, SameSite=Strict, lasting a day). Pressing the button again reuses a live
demo, whatever business is asked for. A cookie for a demo that is gone gets a new one, within
the limits below.

**Industry packs.** A pack is one file in `config/industries/`: its label, its words, and its
world (the company, its teams and their items, its agents and its website form). The Home
builder pack points at `config/demo.yaml` unchanged, because a recorded answer is keyed by the
item and team lists it carries; any edit there makes the seed-11 recordings miss. Other packs
write their world inline. The rules find an item by its name anywhere in a message, so a
pack's item names are not plain words a person would write, and none sits inside another. A
pack's website form reads the item from the field named after its own word for an item
(`listing`, `product`, `option`, `policy`), which is what the contact form sends.

**Switching business.** Try it shows the demo's business and a **Switch business** button.
It opens the choice of businesses; picking another one asks "Start over?" and says that this
demo's leads, messages and claims are deleted. **Keep my demo** closes it with nothing
changed. **Start over as ...** deletes the demo (`DELETE /api/sandbox`) and then opens a new
one for the chosen business. If the delete fails, the demo is kept and the panel says so; if
the new demo cannot open, the visitor lands on the start screen to try again.

**A tab left open on an old demo.** Pressing **Start over** in one tab replaces the demo the
cookie points at, and the cookie is shared by every tab. So the page sends the demo's expiry
string, as the status gave it, in an `X-Firstcall-Demo` header on `DELETE /api/sandbox` and
`POST /api/sandbox/intake`. If it differs from the cookie's demo, the server answers 412 and
changes nothing; the page then reloads onto the current demo. A request without the header is
not checked. Other writes already name ids that belong to one company, so only these two need
the check.

**Acting as someone.** The **Act as** menu in the page's menu switches the person the
visitor acts as (`POST /api/sandbox/persona`). Every request then runs as the selected
person, so a lead the board hides from them stays hidden. Board writes check the demo and the
selected person again inside their own transaction, so a write that was waiting while the
visitor switched person or deleted the demo does not land. If a switch fails in a way the page
cannot judge, the page reads the session again before it redraws.

**What a visitor can reach.** A fixed route table decides this. A route is public (the front
page, results page, page shells, assets), open to a demo's cookie only, or closed. Closed
routes and unknown ones answer 404 before any work or any reading of the body; closed ones are
public intake and its CORS preflight, sign-in, accounts, voice memos, the Inbox and push. Anything
that changes data must also carry an `Origin` that matches `FIRSTCALL_BASE_URL`, or it gets 403.
The company comes only from the cookie. A lead, team, message or suggestion that belongs to
another demo gets the same 404 as one that does not exist. The page shells are public because
they hold no data, and a link from another site arrives without the SameSite=Strict cookie.

**Sending test messages.** A visitor's own messages go to `POST /api/sandbox/intake`, which takes JSON
of at most 8 KB and stores it into that demo's own form source. The public intake endpoints do
not work in beta.

**The Try it panel.** It sits beside the board (under it on a phone) and keeps to three
short parts, so the board stays the main thing on screen:

- **The guide** is one card that shows only the current step, with "Step 2 of 4", **Back**
  and **Next**. The steps are: send in leads, claim one before it goes late, do what a
  salesperson does next, and see your score. The guide moves on by itself when the visitor
  does the step: a message is sent, any lead is claimed, or a lead they own records a
  contact, a note or an outcome. It moves itself only from the furthest step reached, so a
  visitor who goes Back to replay a step is not pushed forward again. **Start over** on the
  last step replays the whole guide. The step is kept in the browser for that demo, so a
  reload or a switch of person keeps it, and a new demo starts at step 1. The step text
  lives in `web/src/pages/tryit.ts` and names no industry, apart from calling the scripted
  day on the score step a homebuilding day.
- **What happened** shows only the newest message in a line or two: who sent it and where
  it went, with a link to the lead. **See all** opens the full list described below.
- **The tools** under it (**Rush hour**, **Send a sample lead**, **Write your own** and
  **Scorecard**) each open only when pressed. On step 1 the three ways to send sit in the
  guide card itself. Rush hour and the contact form close each other. The scorecard opens on
  its own at the last step.

The visitor can send leads in three ways, with no CRM to connect:

- **Rush hour** shows the pack's own recorded messages as small cards: 29 buyer messages from
  the seed-11 eval set for Home builder (`web/src/rushhour.json`), and 28 made-up messages
  each for Software, Auto dealer and Insurance agency (`web/src/industries/<pack>/rushhour.json`). Each card shows the
  person's name, the pack's item, the channel (the website form, the only way into a
  demo) and the message. They mix items and teams, some with none named (those go to
  Unassigned), people who write twice and spam; the non-home packs' cards also hold an existing
  customer and, in some packs, vendor pitches, which go to the Not-a-lead tray. The visitor ticks up to 15, or presses **Surprise me** for a random 10 to 15,
  and **Start rush hour** sends them over about 30 seconds at uneven gaps, byte for byte as
  recorded, like the samples below. The board and the panel refresh a few seconds after each
  one lands. Demo timing turns an unclaimed lead Late after 1.5 minutes and Very late after
  4, so a pile left alone escalates while the visitor watches. While a run sends, the cards
  are hidden; its progress and **Stop** show, and **Surprise me** stays visible but disabled. **Stop** cancels the rest. A
  run keeps going while the visitor opens a lead, and ends if the page reloads. The cap of
  15 a run keeps one run far inside the demo's 200 messages, so the visitor can run it again.

- **Send a sample lead** sends one of a few of the pack's recorded messages
  (`web/src/samples.json` for Home builder, `web/src/industries/<pack>/samples.json` for the
  other packs), byte for byte. The first ones go to the pack's first team, so the persona a
  demo starts as can open them. The sandbox copies the pack's world exactly, so the model's
  recorded answer to that message is found and replayed: no model call, no cost, and no paid
  read counted. In beta, live mode looks for a recorded answer before it calls the model. A
  sample is never also a Rush hour card, since the second send would be a duplicate.
- **The contact form** of the made-up company's site (Larkspur Realty, Cobaltline Software,
  Pinecrest Motors, Harborview Insurance Agency)
  has a name, email, phone, message and an item menu drawn from the demo's own
  items. An item sends the lead to that item's team; none sends it to Unassigned. The live model reads what was typed,
  within the shared $1 a day cap, and the form says so in one line. Once the cap is reached,
  the rules read it alone, and only then the panel shows "Model limit reached. Try again
  tomorrow." A recorded answer spends nothing, so samples still replay after the cap.

**Play the salesperson** is the guide's claim step. It acts as the first team's salesperson,
the person a demo starts as; from anyone else its button switches to that person and opens
that team's pool. Once the visitor is that salesperson and on that pool, the step shows
only its text; on any other page it links to the pool. In a demo the waiting clock on each lead counts to the second (`0:48`), from
the start of the lead's stay in its pool, which for a new lead is its arrival. The Late and
Very late labels move with it, at the demo's 1.5 and 4 minutes. When the visitor claims a
lead for the first time, the page says how long the claim took from arrival and how it
sorts: "You claimed Connie Kent in 48 seconds: on time". On time is before the team's Late
minute, late is from there to its Very late minute, and very late is after that. A lead the
visitor owns then shows **What a salesperson does next**: contact the buyer (prospect in a
Software or Insurance agency demo, shopper in an Auto dealer demo), write down what
they want, and set the outcome. Each step is ticked once the lead records it (a logged
contact, a note, an outcome other than owned), and each uses the lead page's own controls.

**What happened**, opened with **See all** (`GET /api/sandbox/messages`), lists the demo's latest 20
messages: received, read by the model live, by a recorded answer or by the rules alone, the
fields read, and where it went (a team's pool and why, Unassigned and why, a known buyer's
lead, or the Not-a-lead tray). Sending the same form again within 10 minutes stores nothing,
so the panel says it was a duplicate. Every person in a demo is the same visitor, so every
message is listed whoever is selected. What was read from a message, and the link to its lead,
show only to a person the board lets see that lead or the tray.

**Your demo's scorecard** (`GET /api/sandbox/scorecard`) counts the whole demo, whoever is
selected: leads in, the median time from arrival to first claim, leads that reached a team and
still have no owner, and escalations (each time a lead went late or very late). Leads in
Unassigned are listed on their own line. Beside it, labelled as scripted and as a
homebuilding day, is the results page's day "Without a shared queue"
(`web/src/front/replay-results.json`), measured the same way. It is the same day whichever
business the visitor picked, and the note under the table says so. A demo holds a handful of leads and the scripted day 385, so leads without an owner show
as a share of the leads that reached a team, and escalations as a number per lead, each with
its raw count beneath. Above the table, **Your speed** shows the visitor's own first claims:
how many, the fastest, the median, and how many were on time, with the late and very late
counts beneath. It is sorted the same way as the claim message above. The script has no
fastest or on-time figures, so Your speed has no scripted side. No other figures appear.

**What your CRM would receive** sits on a lead's page. It is built from the lead's events
(`GET /api/sandbox/leads/{lead_id}/crm`): the contact, the deal stage, the listing, team and
owner, the activities, and the JSON a CRM would get. It follows the same rule as the lead page,
and nothing is sent anywhere.

**Ending.** **Delete now** (`DELETE /api/sandbox`) locks the visitor out at once and clears
the cookie. The demo's data is erased within about five minutes, not before the answer.
Expiry after 24 hours ends the demo the same way. The scheduler's sweep then erases each ended
demo in its own transaction. See [Sweep](definitions.md#the-public-demo-beta) for how.

**Limits.** Each address may start 10 demos an hour, the site holds 300 live demos, and each
demo takes 200 messages and 30 paid model reads. The page shows no counter. A visitor sees a
limit only when it is hit: "busy" or "too many" when starting, a message-limit answer when
sending, and "Model limit reached. Try again tomorrow." when a model read is refused.

Operator commands that expect exactly one company, such as `user add`, count only companies that
are not visitor demos, `rotate-secret` ignores a demo's sources, and `demo replay` refuses to
target a demo.

## Run the pages locally

The pages are built into the app image and served by the api at
<http://localhost:8020>. `/` is the public front page (`web/index.html`). The board is
`web/app.html`, which the api returns for every other page address, so it opens at
<http://localhost:8020/signin> and keeps its deep links.

```sh
docker compose up -d --wait
uv run firstcall seed
uv run firstcall user add you@example.com --name "Your Name" --role admin --role monitor
uv run firstcall user password you@example.com   # asks for the password, 12 or more characters
```

Sign in at <http://localhost:8020/signin> and add more people on the Users page. To add a
salesperson from the command line instead, give a team from `config/demo.yaml`:
`--team north=salesperson` (or `=team_lead`). After changing anything under `web/`, run
`docker compose up -d --build --wait` to rebuild the pages.

Compose leaves the email backend at `inbox`, so digests show up on the Inbox page. Push is
off: compose sets no VAPID key.

Voice memos need the transcriber, which a plain `up` leaves out:
`docker compose --profile voice up -d --build --wait`. It runs on 2 CPUs and 1.5 GB. Its
first start downloads the model (`FIRSTCALL_WHISPER_SIZE`, default `small.en`, about 480 MB)
into the `whisper-models` volume, and the transcriber keeps it loaded. It takes no memo until
ffmpeg, faster-whisper and the model are all ready; if one is not, it stops at once and says
which.
