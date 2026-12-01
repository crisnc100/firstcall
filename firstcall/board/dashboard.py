"""Company and team totals, from a single snapshot of the board."""

from __future__ import annotations

import math
import uuid
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from statistics import median
from typing import Any

from sqlalchemy import Date, String, cast, func, select
from sqlalchemy.orm import Session, aliased

from firstcall.db import Contact, Escalation, Followup, Lead, LeadEvent, Message, Note, Source, Team

DEMO_BANNER = "Demo data: scripted salespeople, not real work"


def _times(values: Iterable[Decimal | None]) -> dict[str, float | None]:
    samples = sorted(value for value in values if value is not None)
    if not samples:
        return {"median": None, "p90": None}
    return {
        "median": float(median(samples)),
        "p90": float(samples[math.ceil(len(samples) * 0.9) - 1]),
    }


@dataclass
class Conversion:
    name: str
    leads: int = 0
    won: int = 0

    def count(self, won: bool) -> None:
        self.leads += 1
        self.won += won

    def json(self, key: str) -> dict[str, Any]:
        return {
            "key": key,
            "name": self.name,
            "leads": self.leads,
            "won": self.won,
            "rate": self.won / self.leads,
        }


def report(
    db: Session,
    org_id: uuid.UUID,
    team_ids: tuple[uuid.UUID, ...] | None = None,
) -> dict[str, Any]:
    """Use the source of the creating message and the lead's current team for attribution."""
    attached = aliased(Message)
    duplicates = (
        select(func.count())
        .where(attached.lead_id == Lead.id, attached.status == "attached")
        .correlate(Lead)
        .scalar_subquery()
    )
    escalations = (
        select(func.count()).where(Escalation.lead_id == Lead.id).correlate(Lead).scalar_subquery()
    )
    followups = (
        select(func.count())
        .where(Followup.lead_id == Lead.id, Followup.state != "cancelled")
        .correlate(Lead)
    )
    # A completed task keeps the due date of the team that owned it when it closed.
    # The first later move records that team, even if the lead has moved again since.
    done = aliased(LeadEvent)
    move = aliased(LeadEvent)
    former = aliased(Team)
    original_zone = (
        select(former.timezone)
        .select_from(done)
        .join(move, (move.lead_id == done.lead_id) & (move.seq > done.seq))
        .join(former, cast(former.id, String) == move.payload["from_team"].as_string())
        .where(
            done.lead_id == Lead.id,
            done.type == "followup.done",
            done.payload["followup_id"].as_string() == cast(Followup.id, String),
            move.type == "lead.moved_team",
        )
        .order_by(move.seq)
        .limit(1)
        .correlate(Lead, Followup)
        .scalar_subquery()
    )
    on_time = followups.where(
        Followup.state == "done",
        cast(
            func.timezone(func.coalesce(original_zone, Team.timezone, "UTC"), Followup.closed_at),
            Date,
        )
        <= Followup.due_on,
    ).correlate(Lead, Team)
    contacts = (
        select(func.count()).select_from(Contact).where(Contact.lead_id == Lead.id).correlate(Lead)
    )
    loss_reason = (
        select(LeadEvent.payload["reason"].as_string())
        .where(LeadEvent.lead_id == Lead.id, LeadEvent.payload["outcome"].as_string() == "lost")
        .order_by(LeadEvent.seq.desc())
        .limit(1)
        .correlate(Lead)
        .scalar_subquery()
    )
    query = (
        select(
            Lead.state,
            Lead.possible_duplicates,
            Lead.claim_minutes,
            Lead.claim_business_minutes,
            Lead.first_contact_minutes,
            Lead.first_contact_business_minutes,
            Source.slug.label("source"),
            Team.slug.label("team"),
            Team.name.label("team_name"),
            duplicates.label("duplicates"),
            escalations.label("escalations"),
            followups.scalar_subquery().label("followups"),
            on_time.scalar_subquery().label("on_time"),
            contacts.scalar_subquery().label("contacts"),
            contacts.join(Note, Note.id == Contact.note_id)
            .where(Note.source == "voice")
            .scalar_subquery()
            .label("voice"),
            loss_reason.label("loss_reason"),
        )
        .join(Message, Message.id == Lead.created_by_message_id)
        .join(Source, Source.id == Message.source_id)
        .outerjoin(Team, Team.id == Lead.team_id)
        .where(Lead.org_id == org_id, Lead.deleted_at.is_(None))
    )
    if team_ids is not None:
        query = query.where(Lead.team_id.in_(team_ids))
    rows = db.execute(query).all()
    sources: dict[str, Conversion] = {}
    teams: dict[str, Conversion] = {}
    lost: Counter[str] = Counter()
    for row in rows:
        won = row.state == "won"
        sources.setdefault(row.source, Conversion(row.source)).count(won)
        teams.setdefault(row.team or "", Conversion(row.team_name or "Unassigned")).count(won)
        if row.state == "lost" and row.loss_reason:
            lost[row.loss_reason] += 1

    contact_count = sum(row.contacts for row in rows)
    voice_count = sum(row.voice for row in rows)
    followup_count = sum(row.followups for row in rows)
    timely_count = sum(row.on_time for row in rows)
    return {
        "leads": len(rows),
        "duplicates_merged": sum(row.duplicates for row in rows),
        "possible_duplicates": sum(bool(row.possible_duplicates) for row in rows),
        "unclaimed": sum(row.state == "pool" for row in rows),
        "escalations": sum(row.escalations for row in rows),
        "speed": {
            "claim": {
                "business": _times(row.claim_business_minutes for row in rows),
                "wall": _times(row.claim_minutes for row in rows),
            },
            "contact": {
                "business": _times(row.first_contact_business_minutes for row in rows),
                "wall": _times(row.first_contact_minutes for row in rows),
            },
        },
        "followups": {
            "on_time": timely_count,
            "total": followup_count,
            "rate": timely_count / followup_count if followup_count else None,
        },
        "voice": {
            "count": voice_count,
            "total": contact_count,
            "rate": voice_count / contact_count if contact_count else None,
        },
        "sources": [sources[key].json(key) for key in sorted(sources)],
        "teams": [teams[key].json(key) for key in sorted(teams)],
        "lost_reasons": dict(sorted(lost.items())),
    }
