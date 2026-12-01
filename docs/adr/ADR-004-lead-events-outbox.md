# ADR-004: Lead events as the outbox

- **Status:** Prediction committed 2026-11-11, before the pipeline or any delivery code.
- **Result:** worker recovery and replay sequence checked. Webhook delivery is planned.

## Context
Every change to a lead must reach the dashboard and, later, a CRM or webhook, exactly once
and in order. A separate message queue would add a service and a second place where a crash
can lose or repeat a change.

## Decision
A **lead event** is an append-only row written in the same database transaction as the change
it records. It has an event id (UUIDv7, so ids sort by time), the org, the lead, a per-lead
sequence number, a type and a payload. Each event is unique on (lead, cause), so reprocessing
a message adds nothing. Because the event commits with its change, the events table is the
outbox: webhook delivery later reads from it, and a crash after the commit loses nothing.

## Prediction (pre-registered)
1. A worker killed after the lead insert and before its job completes is picked up again,
   and the lead ends with exactly one `lead.created` event (fault suite against compose).
2. No lead in any eval run has a gap or a repeat in its sequence numbers.
3. When webhook delivery is built, a process killed after the commit and before delivery
   still delivers the event after restart, with no extra delivery code for recovery.


## Result

1. The worker fault test kills the process after the lead insert. Before retry, the job is
   still running and no lead has been saved. After retry, one lead and one creation event
   remain. [Worker fault test](../../tests/fault/test_faults.py)
2. The dashboard test reads the seed-11 replay's events in sequence. All 385 lead histories
   have consecutive numbers, starting at one. An independent count from those histories
   matches the dashboard. The earlier accuracy evals did not measure event sequence.
   [Replay test](../../tests/test_demo_replay.py)
3. Webhook recovery remains unmeasured. Webhook delivery is planned for PR7.
