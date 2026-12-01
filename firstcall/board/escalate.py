"""The escalation pass, run by the scheduler's tick."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from firstcall.board import alerts
from firstcall.board.leads import team_hours
from firstcall.core import escalation
from firstcall.core.clock import Clock
from firstcall.core.hours import Hours
from firstcall.db import Escalation, Lead, Org, Team, User

log = logging.getLogger("firstcall.escalation")


def _audience(session: Session, lead: Lead, level: escalation.Level) -> list[User]:
    if level.audience == "owner":
        owner = session.get(User, lead.owner_id) if lead.owner_id else None
        return [owner] if owner is not None and owner.active else []
    if level.audience == "team_leads":
        assert lead.team_id is not None
        return alerts.team_leads(session, lead.team_id)
    if level.audience == "admins_and_monitors":
        return alerts.with_role(session, lead.org_id, "admin", "monitor")
    return alerts.with_role(session, lead.org_id, "admin")


def _team_rules(team: Team) -> tuple[Hours, dict[str, float]]:
    return team_hours(team), escalation.overrides_from(team.escalation or {})


def escalate(sessions: sessionmaker[Any], clock: Clock) -> int:
    """Fire every level that is due. Each (lead, level, stay) is stored once, so a second
    tick, or two schedulers at once, alert nobody twice. A team whose hours or minutes do
    not read is logged and skipped, so one bad config cannot stop the others. Returns how
    many levels fired."""
    now = clock.now()
    fired_count = 0
    with sessions.begin() as session:
        rules: dict[uuid.UUID, tuple[Hours, dict[str, float]]] = {}
        for team in session.scalars(select(Team)):
            try:
                rules[team.id] = _team_rules(team)
            except (ValueError, KeyError, TypeError) as error:
                log.error("team %s skipped by escalation: %s", team.slug, error)
        demos = set(session.scalars(select(Org.id).where(Org.demo_timing)))
        pool = session.scalars(
            select(Lead)
            .where(Lead.state == "pool", Lead.deleted_at.is_(None))
            .order_by(Lead.arrival_at)
            .with_for_update(skip_locked=True)
        )
        for lead in pool:
            if lead.team_id is not None and lead.team_id not in rules:
                continue
            unassigned = escalation.DEMO_MINUTES if lead.org_id in demos else {}
            hours, overrides = rules[lead.team_id] if lead.team_id else (None, unassigned)
            stay = lead.pool_since or lead.arrival_at
            fired = _fired(session, lead, stay)
            due = escalation.due(
                lead.state, lead.team_id is not None, stay, now, hours, fired, overrides
            )
            fired_count += _fire(session, lead, due, stay, now)
        owned = session.scalars(
            select(Lead)
            .where(
                Lead.state == "owned",
                Lead.uncontacted_since.is_not(None),
                Lead.deleted_at.is_(None),
            )
            .order_by(Lead.uncontacted_since)
            .with_for_update(skip_locked=True)
        )
        for lead in owned:
            if lead.team_id not in rules:
                continue
            hours, overrides = rules[lead.team_id]
            stay = lead.uncontacted_since
            assert stay is not None
            due = escalation.contact_due(
                lead.state, stay, now, hours, _fired(session, lead, stay), overrides
            )
            fired_count += _fire(session, lead, due, stay, now)
    return fired_count


def _fired(session: Session, lead: Lead, stay: datetime) -> frozenset[str]:
    return frozenset(
        session.scalars(
            select(Escalation.level).where(Escalation.lead_id == lead.id, Escalation.stay == stay)
        )
    )


def _fire(
    session: Session, lead: Lead, due: list[escalation.Level], stay: datetime, now: datetime
) -> int:
    """Store each due level once for this stay and queue its alerts."""
    fired = 0
    for level in due:
        stored = session.scalar(
            insert(Escalation)
            .values(
                id=uuid.uuid4(),
                org_id=lead.org_id,
                lead_id=lead.id,
                level=level.name,
                stay=stay,
                fired_at=now,
            )
            .on_conflict_do_nothing(index_elements=["lead_id", "level", "stay"])
            .returning(Escalation.id)
        )
        if stored is None:
            continue
        fired += 1
        kind = f"escalation:{level.name}"
        cause = f"{kind}:{stay.isoformat()}"
        alerts.queue(session, lead, kind, cause, _audience(session, lead, level), now)
    return fired
