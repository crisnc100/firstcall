# Decision records

An architecture decision record (ADR) states a choice, the evidence for it and its limits.
Each record here was committed with a prediction and no result, before any eval ran. A
record is closed later with its measured result, whichever way it falls. The git history
shows the prediction came first.

| Record | Status |
| --- | --- |
| [ADR-001: rules or model, per field](ADR-001-rules-or-model-per-field.md) | All three methods measured; field choices confirmed |
| [ADR-002: model candidates and the pick](ADR-002-model-candidates.md) | Candidate list amended; result recorded |
| [ADR-003: matching rules and hard negatives](ADR-003-matching.md) | Result recorded; rule amended |
| [ADR-004: lead events as the outbox](ADR-004-lead-events-outbox.md) | Worker recovery and replay sequence checked; webhook delivery pending |
| [ADR-005: local transcription and the Whisper size](ADR-005-local-transcription.md) | Result recorded; small.en ships |
| [ADR-006: the no-model fallback](ADR-006-no-model-fallback.md) | Rules-only result recorded |
| [ADR-007: the note reader](ADR-007-note-reader.md) | Result recorded |
