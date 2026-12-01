# Firstcall build log

| Work | What shipped and what was measured |
| --- | --- |
| PR1 | Intake, message reading and matching. The confirm run used 500 made-up messages and found zero wrong merges or attaches. [Confirm report](../evals/reports/2026-11-12-confirm-seed-13.md) |
| PR2 | Sign-in, timed claims and alerts. The claim race test runs 20 concurrent claims and checks for one owner. [Claim test](../tests/test_claim_race.py) |
| PR3 | Notes, outcomes and follow-up tasks. The typed-note eval met every required score on 150 test notes. It missed some possible contact suggestions. [Note report](../evals/reports/2026-11-14-notes-seed-11.md) |
| PR4 | Voice memos. Whisper `small.en` met the time limit and had a 6.35% word error rate on clean audio and 15.43% on degraded audio. [Voice report](../evals/reports/2026-11-21-voice-seed-11.md) |
| PR5a | Dashboard, two scripted sales days, public results and demo timing. Each day produced the same saved report on two runs. An independent read of 385 lead histories per day matched every dashboard figure. [Replay test](../tests/test_demo_replay.py) |

## How the dashboard counts

- A lead counts under its first message's source and its current team. Deleted leads are
  left out. A repeat counts when the reader joins a new message to an existing lead.
  A possible duplicate counts once per lead, even with several possible matches.
- Waiting for an owner counts leads in a pool, including leads returned to it. Escalations
  count each alert level that became due. Claim time uses the first claim. Contact time uses
  the first logged call, text, email or meeting. The median is the middle. The 90th
  percentile is the first sorted time at or above 90% of the recorded times.
- Follow-ups done on time are tasks completed by the due date in the team's local time.
  The total includes open and completed tasks. Cancelled tasks are left out. Voice share
  counts contacts logged from voice memos, including confirmed suggestions.
- Conversion divides current wins by all leads in the group. Lost reasons count the latest
  reason for leads currently marked lost.

## Replay controls

The script sets the start time with a time zone, the gap between arrivals in seconds, and
the time to run the follow-up job in minutes from the start. Each salesperson has a claim
delay, an optional chance of claiming (100% by default), a contact delay, a chance of making
contact and weights for the outcomes. A weight of
20 is twice as likely as a weight of 10. The optional `limit` takes the first few messages.
The optional `sources` map pairs source names from the corpus with names in the chosen
company. An earlier start leaves aged leads for a later session.

The replay clock advances from event to event through a 24-hour span. It checks escalations
every 15 simulated minutes. The live scheduler checks every 30 seconds. Scripted voice
memos use supplied text. The voice eval tests transcription separately.

Run both public reports with seed 11, using the [default script](../config/replay.yaml) and
the [With Firstcall script](../config/replay-with-firstcall.yaml). The scripts differ in
claim and contact behavior. Each sends 130 leads with no matched property to Unassigned.
Of the 255 that reached teams, 56 end without an owner in the default script and one in the
faster script.
[Product brief](product-brief.md) · [Failure reports](failures/)
