"""Sandbox lifetimes and the counters that admit new companies and paid reads."""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from firstcall.board.accounts import create_user, hash_token
from firstcall.core.clock import Clock
from firstcall.corpus.industries import Industry
from firstcall.db import Membership, Org, SandboxSession, Team
from firstcall.locks import lock_all
from firstcall.seed import seed_company

COOKIE = "__Host-firstcall_sandbox"
LIFETIME = timedelta(days=1)
GRACE = timedelta(minutes=5)
MAX_LIVE = 300
MAX_PAID_READS = 30


class CreationRefusedError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def expires_at(row: SandboxSession) -> datetime:
    return row.created_at.astimezone(UTC) + LIFETIME


def live_at(now: datetime):
    return (SandboxSession.ended_at.is_(None), SandboxSession.created_at > now - LIFETIME)


def find_live(
    db: Session,
    token: str | None,
    clock: Clock,
    *,
    lock: Literal["key_share", "update"] | None = None,
) -> SandboxSession | None:
    if not token or len(token) != 43:
        return None
    query = select(SandboxSession).where(SandboxSession.token_hash == hash_token(token))
    if lock is not None:
        shared = lock == "key_share"
        query = query.with_for_update(read=shared, key_share=shared)
    row = db.scalar(query)
    if row is None or row.ended_at is not None:
        return None
    expires = expires_at(row)
    if clock.now() >= expires:
        db.execute(
            update(SandboxSession)
            .where(SandboxSession.org_id == row.org_id, SandboxSession.ended_at.is_(None))
            .values(ended_at=expires)
        )
        return None
    return row


def create(
    db: Session, industry: Industry, now: datetime, allow_address: Callable[[], bool]
) -> tuple[SandboxSession, str]:
    # A single lock covers only admission, so two API processes cannot take the last slot.
    lock_all(db, [("sandbox-creation",)])
    count = db.scalar(select(func.count()).select_from(SandboxSession).where(*live_at(now)))
    if (count or 0) >= MAX_LIVE:
        raise CreationRefusedError(503, "The demo is busy. Try again shortly.")
    if not allow_address():
        raise CreationRefusedError(429, "Too many new demos from this address. Try again later.")
    world = industry.world
    org_id = uuid.uuid4()
    org = Org(id=org_id, slug=org_id.hex, name=world.raw["org"]["name"], demo_timing=True)
    db.add(org)
    db.flush()
    seed_company(db, org, world, sandbox=True)
    # The visitor starts as the salesperson of the pack's first team, which its samples fill.
    first_team = world.teams[0]["slug"]
    selected = None
    for team in db.scalars(select(Team).where(Team.org_id == org_id).order_by(Team.slug)):
        for role, label in (("salesperson", "Salesperson"), ("team_lead", "Team lead")):
            user = create_user(
                db, org_id, f"{team.slug}.{role}@demo.example", f"{team.name} {label}"
            )
            db.add(Membership(org_id=org_id, user_id=user.id, team_id=team.id, role=role))
            if team.slug == first_team and role == "salesperson":
                selected = user.id
    create_user(db, org_id, "admin@demo.example", "Admin", ["admin"])
    assert selected is not None
    token = secrets.token_urlsafe(32)
    row = SandboxSession(
        org_id=org_id,
        user_id=selected,
        token_hash=hash_token(token),
        created_at=now,
        industry=industry.slug,
    )
    db.add(row)
    return row, token


def reserve_paid_read(db: Session, org_id: uuid.UUID) -> bool:
    # FOR NO KEY UPDATE lets a worker reserve while a board write holds FOR KEY SHARE.
    row = db.get(SandboxSession, org_id, with_for_update={"key_share": True})
    if row is None:
        return True
    if row.paid_reads >= MAX_PAID_READS:
        return False
    row.paid_reads += 1
    return True
