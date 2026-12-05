"""Demo timing keeps every team open all day: no minute of the night is closed, so business
minutes match the wall clock across midnight, as the demo's second-by-second clock assumes."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.board.leads import team_hours
from firstcall.core.hours import after_business_minutes, business_minutes
from firstcall.corpus.industries import load_industries
from firstcall.db import Org, Team
from firstcall.seed import seed_company


@pytest.mark.parametrize("local", ["23:57:30", "23:58:30", "23:59:00", "23:59:59"])
def test_demo_teams_count_every_minute_across_midnight(
    local: str, sessions: sessionmaker[Session]
) -> None:
    world = load_industries()["home"].world
    with sessions.begin() as db:
        org = Org(id=uuid.uuid4(), slug="demo-hours", name="Demo hours", demo_timing=True)
        db.add(org)
        db.flush()
        seed_company(db, org, world)
        org_id = org.id
    with sessions() as db:
        teams = list(db.scalars(select(Team).where(Team.org_id == org_id)))
    assert teams
    for team in teams:
        hours = team_hours(team)
        zone = ZoneInfo(team.timezone)
        start = datetime.fromisoformat(f"2026-12-04T{local}").replace(tzinfo=zone)
        assert business_minutes(start, start + timedelta(minutes=5), hours) == pytest.approx(5)
        # The Very late alert at 4 minutes lands 4 wall minutes on, not a minute later.
        due = after_business_minutes(start, 4, hours)
        assert abs((due - start) - timedelta(minutes=4)) < timedelta(milliseconds=1)
