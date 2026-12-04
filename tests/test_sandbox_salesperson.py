"""Your speed: the scorecard sorts the visitor's own first claims against the demo's Late and
Very late times, and counts only that visitor's demo."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import FastAPI
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from firstcall.db import Lead, Team
from tests.conftest import FakeClock
from tests.test_sandbox_api import WRITE, client, org_of, start, switch
from tests.test_sandbox_api import app as app
from tests.test_sandbox_rush_hour import scorecard
from tests.test_sandbox_tryit import SAMPLES, drain, send_sample, trail

NO_CLAIMS = {"count": 0, "fastest_minutes": None, "on_time": 0, "late": 0, "very_late": 0}


def north_leads(browser: Any, sessions: sessionmaker[Session], clock: FakeClock) -> list[str]:
    """Three North leads, all arriving at the fake clock's now so claim times are exact."""
    for sample in SAMPLES[:3]:
        assert send_sample(browser, sample["body"]).status_code == 202
    drain(sessions, clock, None)
    ids = [row["lead_id"] for row in trail(browser)]
    assert len(ids) == 3
    assert all(ids)
    with sessions.begin() as db:
        db.execute(
            update(Lead)
            .where(Lead.id.in_([uuid.UUID(lead) for lead in ids]))
            .values(arrival_at=clock.current, pool_since=None)
        )
    return ids


def claim(browser: Any, lead: str) -> None:
    reply = browser.post(f"/api/leads/{lead}/claim", headers=WRITE)
    assert reply.status_code == 200, reply.text


def test_your_speed_sorts_first_claims_by_the_demo_late_times(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    visitor, other = client(app), client(app)
    cast = start(visitor)
    start(other)
    assert scorecard(visitor)["claims"] == NO_CLAIMS
    first, second, third = north_leads(visitor, sessions, clock)
    with sessions() as db:
        north = db.query(Team).filter_by(org_id=org_of(sessions, cast), slug="north").one()
        # Demo timing: Late at 1.5 minutes, Very late at 4.
        assert {
            key: north.escalation[key] for key in ("team_unclaimed", "team_still_unclaimed")
        } == {
            "team_unclaimed": 1.5,
            "team_still_unclaimed": 4,
        }

    clock.advance(seconds=48)
    claim(visitor, first)
    clock.advance(seconds=72)
    claim(visitor, second)
    clock.advance(minutes=3)
    claim(visitor, third)
    speed = scorecard(visitor)["claims"]
    assert speed == {"count": 3, "fastest_minutes": 0.8, "on_time": 1, "late": 1, "very_late": 1}
    assert scorecard(visitor)["claim_median_minutes"] == 2.0

    # Only the first claim counts: claiming the same lead again after a release adds nothing.
    assert visitor.post(f"/api/leads/{first}/release", headers=WRITE).status_code == 200
    clock.advance(minutes=10)
    claim(visitor, first)
    assert scorecard(visitor)["claims"] == speed

    # The boundary: a claim exactly at the Late time reads late, as the board's label does.
    with sessions.begin() as db:
        db.execute(update(Lead).where(Lead.id == uuid.UUID(first)).values(claim_minutes=1.5))
    assert scorecard(visitor)["claims"] == {
        **speed,
        "fastest_minutes": 1.5,
        "on_time": 0,
        "late": 2,
    }

    # The whole demo is the one visitor, whoever is selected; another demo sees none of it.
    switch(visitor, cast, "South Salesperson")
    assert scorecard(visitor)["claims"]["count"] == 3
    assert scorecard(other)["claims"] == NO_CLAIMS


def test_a_deleted_lead_leaves_your_speed(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    visitor = client(app)
    start(visitor)
    first, _, _ = north_leads(visitor, sessions, clock)
    clock.advance(seconds=30)
    claim(visitor, first)
    assert scorecard(visitor)["claims"]["count"] == 1
    with sessions.begin() as db:
        db.execute(update(Lead).where(Lead.id == uuid.UUID(first)).values(deleted_at=clock.current))
    assert scorecard(visitor)["claims"] == NO_CLAIMS
