"""Erase ended companies and their rows, one transaction per company."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import delete, literal_column, select, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from firstcall.db import (
    Base,
    Job,
    Lead,
    Message,
    Org,
    SandboxSession,
)
from firstcall.errors import log_failure
from firstcall.sandbox.sessions import GRACE, LIFETIME

log = logging.getLogger("firstcall.sandbox")
DELETE_ORDER = (
    "push_sends",
    "alerts",
    "push_subscriptions",
    "inbox_emails",
    "jobs",
    "model_calls",
    "followups",
    "followup_runs",
    "escalations",
    "contacts",
    "note_suggestions",
    "voice_audio",
    "lead_profiles",
    "outcomes",
    "lead_events",
    "activities",
    "identities",
    "notes",
    "leads",
    "messages",
    "sources",
    "user_sessions",
    "memberships",
    "sandbox_sessions",
    "users",
    "agents",
    "teams",
    "budget_ledger",
)


def _erase(db: Session, org_id: uuid.UUID, now: datetime) -> bool:
    db.execute(text("SET LOCAL lock_timeout = '100ms'"))
    row = db.get(SandboxSession, org_id, with_for_update={"nowait": True})
    if row is None:
        return False
    # Hold queued jobs too, so a worker cannot claim one between the check and deletion.
    states = db.scalars(select(Job.state).where(Job.org_id == org_id).with_for_update(nowait=True))
    if "running" in states:
        return False
    db.execute(
        update(Lead).where(Lead.org_id == org_id, Lead.deleted_at.is_(None)).values(deleted_at=now)
    )
    db.execute(update(Message).where(Message.org_id == org_id).values(lead_id=None))
    for name in DELETE_ORDER:
        table = Base.metadata.tables[name]
        db.execute(delete(table).where(table.c.org_id == org_id))
    db.execute(delete(Org).where(Org.id == org_id))
    return True


def sweep(sessions: sessionmaker[Any], now: datetime) -> int:
    with sessions.begin() as db:
        db.execute(
            update(SandboxSession)
            .where(SandboxSession.ended_at.is_(None), SandboxSession.created_at <= now - LIFETIME)
            .values(ended_at=SandboxSession.created_at + literal_column("interval '24 hours'"))
        )
        ended = list(
            db.scalars(
                select(SandboxSession.org_id)
                .where(SandboxSession.ended_at <= now - GRACE)
                .order_by(SandboxSession.ended_at, SandboxSession.created_at)
            )
        )
    erased = 0
    for org_id in ended:
        try:
            with sessions.begin() as db:
                removed = _erase(db, org_id, now)
            erased += removed
        except SQLAlchemyError as error:
            log_failure(log, error, "sandbox erasure deferred")
    return erased
