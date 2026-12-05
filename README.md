# Firstcall

Firstcall is an open-source lead hub for sales teams that get leads from many places. It puts
every lead in one queue, alerts the right team in seconds, and makes one person own each lead
with a timer running.

**Status.** Early work on v0.1. Leads come in by email, web form or call service. Each message
is stored as it arrived, read by fixed rules and, when a model is switched on, by Claude Haiku
5.5, then placed into a team and matched to the buyer's earlier leads. People sign in to a
board where salespeople claim leads, and alerts go to an in-app inbox and web push. Every
message, name and number in this repo is made up.

## Try it

You need [uv](https://docs.astral.sh/uv/), Docker, Node with npm, and ffmpeg for the voice
tests and for an api that runs outside Docker. No API key is needed: the model is off by
default (`FIRSTCALL_MODEL_MODE=offline`), so every message takes the rules path.

```sh
./verify.sh                       # every check, in order; CI runs its steps as parallel jobs
./verify.sh --step lint           # one check: lint, secrets, web, playwright, stack, eval, tests, floors
docker compose up -d --wait       # Postgres, api, worker, scheduler and a mail catcher
docker compose --profile voice up -d --wait   # the same, plus the transcriber for voice memos
uv run firstcall seed             # the made-up demo company from config/demo.yaml
uv run firstcall rotate-secret inbox   # prints a password for the email source, once
```

Then post a raw email to `http://127.0.0.1:8020/intake/inbox` with basic auth (user `inbox`)
and `Content-Type: message/rfc822`. The worker reads it and creates or updates a lead within
a second. Form sources take JSON; [examples/form.html](examples/form.html) is a web form with
a spam trap. A form source's URL ends in a form key. The key is public, since any visitor can
read it in the page, so a form source is protected by its honeypot, its rate limits and the
spam check, not by the key. Sources that must refuse strangers use basic auth or a signature.

The transcriber runs in its own image: `docker compose --profile voice up -d --build --wait`.
Outside Docker it needs Linux, or macOS 14 or later on Apple Silicon, since faster-whisper's
onnxruntime has no wheel for Intel Macs or older macOS. There, install the voice group, which
plain `uv sync` leaves out, then start it: `uv sync --group voice`, then
`uv run firstcall worker --kind transcribe`. Anywhere else, use the image.
[docs/board.md](docs/board.md) has the rest.

To use the board, add yourself as a user, then open <http://localhost:8020/signin>. The front page at
<http://localhost:8020> is public and needs no sign-in:

```sh
uv run firstcall user add you@example.com --name "Your Name" --role admin --role monitor
uv run firstcall user password you@example.com   # asks for a password of 12 or more characters
```

## Dashboard and demo results

Open [the results page](http://localhost:8020/results) to compare two scripted sales days.
Both use the same 500 made-up messages. The scripts vary how quickly and how often people
claim and contact leads. In the signed-in app, open **Dashboard**
to see your company's figures. Team leads see the teams they lead. Admins see the whole
company. On a phone, open **Account** or **More** to find it.

From a local checkout with Postgres running:

```sh
uv run firstcall demo replay --seed 11 > web/src/front/replay-results.json
uv run firstcall demo replay --seed 11 --script config/replay-with-firstcall.yaml > web/src/front/replay-with-firstcall.json
```

The replay uses fixed rules to read messages and prints dashboard figures as JSON. By default
it creates and removes a temporary database. These commands refresh the two saved reports
for the public page. Build the web pages again to see them.

For a signed-in demo on a fresh local database, run `uv run alembic upgrade head`, then
`uv run firstcall seed --demo-timing`.
This gives that company short timers and opening hours from 00:00 to 23:59 every day. Team
leads are alerted at 1½ business minutes and admins at 4. The app displays **Demo timing**.
To fill the empty company with a scripted day, run
`uv run firstcall demo replay --company larkspur --script config/replay.yaml`. This keeps the
leads for the board and discards their outgoing alerts. Demo-timing and replay companies
are quiet: they never send push or email alerts and the model never rereads them in the
background. A visitor's private demo company is quiet too.

## The public demo

Sales and marketing teams lose inbound leads when nobody owns them. A visitor can see the fix
without signing up: with `FIRSTCALL_ENV=beta`, they pick their business (a home builder, a
software company, an auto dealer or an insurance agency) and **Try the demo** gives them a private company of that kind, with no
login and no invite code. They can act as each person in it, claim and
work leads, and send test messages. A Try it panel beside the board is a short guide, one step at a time: send in leads (a sample buyer message, a made-up contact form, or **Rush hour**, where they pick up to 15 recorded buyer messages and watch them arrive over about 30 seconds), claim one before it goes late, do what a salesperson does next, and see their score. The guide moves on by itself as they go. The panel shows what happened to the newest message, with **See all** for the rest. They can **play the salesperson** (claim a lead before it goes late, see how fast they were, and see what a salesperson does next), compare their demo's numbers with a scripted homebuilding day without a shared queue, and
preview what a CRM would receive; nothing is sent to a real CRM. Nobody else can see or touch it. It ends after a day, or
when they press **Delete now**, which locks it at once; its data is erased within about five
minutes. The setup, limits and cleanup are in
[docs/board.md](docs/board.md#the-public-demo-beta) and
[docs/definitions.md](docs/definitions.md#the-public-demo-beta).

[Product brief](docs/product-brief.md) · [Build log](docs/build-log.md)

## Run the hosted beta

On the host, copy `.env.beta.example` to `.env.beta`. Set the database password in both
`POSTGRES_PASSWORD` and `FIRSTCALL_DATABASE_URL` (URL-encode it in the URL), set the
Anthropic key in `FIRSTCALL_MODEL_KEY`, and set the public HTTPS address in
`FIRSTCALL_BASE_URL`. Keep `claude-haiku-5-5` as the model to use the bundled sample
answers.

Add this site block to Caddy on the same host. Use the same hostname as
`FIRSTCALL_BASE_URL` and the port from `FIRSTCALL_PORT`.

```caddyfile
firstcall.example.com {
    reverse_proxy 127.0.0.1:8020
}
```

Start the beta from the checkout.

```sh
docker compose -f compose.prod.yaml --env-file .env.beta up -d --build
```

To update, run the same command from the updated checkout. To stop, run
`docker compose -f compose.prod.yaml --env-file .env.beta down`. The database volume
keeps its data.

The hosted beta never sends email.

## The board

- **Who signs in.** Salespeople and team leads belong to teams and see their teams' pools
  and their own leads; a team lead sees every lead in their teams. Monitors and admins see
  the whole company, and admins also manage users.
- **Claiming.** A new lead waits in its team's pool. The first person to press Claim gets
  it; a teammate who pressed too late sees "Already claimed by a teammate".
- **Urgency.** Each waiting lead shows a timer and a label: New, Waiting, Late, Very late.
  The timer counts the team's business minutes from when the lead last entered a pool, and
  turns Late when the team leads are alerted. Time to claim still counts from arrival.
- **Unassigned and the Not-a-lead tray.** Leads with no team wait in Unassigned until a
  monitor or admin places them. Vendor, support and spam messages go to the tray, where a
  monitor or admin can rescue one that is really a lead.
- **Alerts.** Alerts arrive as email digests, kept on the in-app Inbox page by default, and
  as web push. An allowlist means Firstcall never emails a buyer, and push goes only to the
  push services on the `FIRSTCALL_PUSH_HOSTS` list.

[docs/board.md](docs/board.md) explains each of these, the settings, and how to run the
pages locally.

## How good are the rules and the model?

`uv run firstcall eval --seed 11` runs 500 made-up messages through the real pipeline and
scores every field against the labels the generator writes along with each message. The latest reports are in
[evals/reports/](evals/reports/). Seed 7 is for tuning, seed 11 is held out, and seed 13 is a
one-time confirm run. Seed 13 refuses to run until `config/field_methods.yaml` is committed.

Each report checks safety floors (no wrong merges, no wrong attaches, no attack sentence
changing a field, no agent's contact taken as the buyer's) and quality floors (field accuracy,
matching recall, team and category). Misses are published in [docs/failures/](docs/failures/), not tuned
away. Voice memos have their own report,
[evals/reports/2026-11-21-voice-seed-11.md](evals/reports/2026-11-21-voice-seed-11.md): each
Whisper size on clean and degraded recordings of held-out notes, and the size it picks.
Rebuilding a report from what is committed gives the same bytes, and `./verify.sh` checks
that. For the voice report, that means the committed transcripts, recorded answers and saved
timings; a fresh Whisper run measures new timings and is outside the check. The decision records in
[docs/adr/](docs/adr/) state what we expected before any result existed.

`--mode` picks what reads the messages. `rules` (the default) uses no model. The other modes
score three methods per field: rules only, model only, and combined (the rules first, the
model filling only what they missed or were unsure of); seed 13 runs the shipped choice
instead. `replay` takes the model's answers from [evals/recordings/](evals/recordings/), with
no key and no cost. `record` and `live` call the model and spend money, at most `--budget`
dollars per run (no more than $10). When `FIRSTCALL_ENV=beta`, the live model also stops at
one $1.00 cap per UTC day for the whole site. A message with a recorded answer is still
answered from the recording past the cap.
[docs/rerecord.md](docs/rerecord.md) explains when and how to record answers again.

[docs/definitions.md](docs/definitions.md) defines the terms Firstcall uses, including the
intake limits and the read budget.

## License

Apache-2.0. See [LICENSE](LICENSE).
