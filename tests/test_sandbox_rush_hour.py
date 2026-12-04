"""Rush hour and the demo's scorecard: every rush-hour card replays a recorded answer for free,
and the scorecard counts only the visitor's own demo."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.board.escalate import escalate
from firstcall.db import Lead, Message, ModelCall, SandboxSession, SiteBudgetLedger, Team
from tests.conftest import FakeClock
from tests.model_fakes import FakeTransport
from tests.test_sandbox_api import NOT_FOUND, WRITE, client, org_of, start, switch
from tests.test_sandbox_api import app as app
from tests.test_sandbox_tryit import GOLD, SAMPLES, drain, live_reader, send_sample, trail

CARDS = json.loads(Path("web/src/rushhour.json").read_text())
EMPTY = {
    "leads": 0,
    "claim_median_minutes": None,
    "in_team": 0,
    "without_owner": 0,
    "unassigned_waiting": 0,
    "escalations": 0,
    "claims": {"count": 0, "fastest_minutes": None, "on_time": 0, "late": 0, "very_late": 0},
}


def card(card_id: str) -> str:
    return next(row["body"] for row in CARDS if row["id"] == card_id)


def scorecard(browser: TestClient) -> dict[str, Any]:
    reply = browser.get("/api/sandbox/scorecard")
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_every_rush_hour_card_is_a_recorded_message_that_replays_without_a_call(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    assert 20 <= len(CARDS) <= 30
    assert len({row["id"] for row in CARDS}) == len(CARDS)
    # A card that is also a sample would be stored once, then refused as a duplicate.
    assert not {row["id"] for row in CARDS} & {row["id"] for row in SAMPLES}
    for row in CARDS:
        gold = GOLD[row["id"]]
        assert (gold["source"], gold["body"]) == ("site-form", row["body"])
    beta = client(app)
    cast = start(beta)
    org = org_of(sessions, cast)
    for row in CARDS:
        assert send_sample(beta, row["body"]).status_code == 202
    transport = FakeTransport()
    drain(sessions, clock, live_reader(sessions, clock, transport))

    assert transport.requests == []
    with sessions() as db:
        modes = db.scalars(select(ModelCall.mode).where(ModelCall.org_id == org)).all()
        # The spam card's sender is a known spam domain, so the rules drop it before any read.
        assert len(modes) == len(CARDS) - 1
        assert set(modes) == {"replay"}
        assert db.get_one(SandboxSession, org).paid_reads == 0
        assert db.scalar(select(SiteBudgetLedger.day)) is None
    # The mix the cards promise: every team, Unassigned, buyers writing twice, and spam.
    with sessions() as db:
        statuses = Counter(db.scalars(select(Message.status).where(Message.org_id == org)))
        teams = set(
            db.scalars(
                select(Team.name)
                .select_from(Lead)
                .outerjoin(Team, Team.id == Lead.team_id)
                .where(Lead.org_id == org)
            )
        )
    assert statuses["attached"] >= 2
    assert statuses["not_a_lead"] >= 1
    assert statuses["lead_created"] + statuses["attached"] + statuses["not_a_lead"] == len(CARDS)
    assert teams == {"North", "South", "East", "West", "Central", None}


def test_scorecard_counts_the_visitors_own_demo_live(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    # Sandbox intake stamps arrival with the database's clock, so the fake one starts there.
    with sessions() as db:
        clock.current = db.scalars(select(func.now())).one()
    a, b = client(app), client(app)
    cast_a = start(a)
    start(b)
    assert scorecard(a) == EMPTY
    north = send_sample(a, card("s11-0183")).json()["message_id"]
    send_sample(a, card("s11-0141"))
    send_sample(a, card("s11-0113"))
    drain(sessions, clock, None)
    assert scorecard(a) == {
        **EMPTY,
        "leads": 3,
        "in_team": 2,
        "without_owner": 2,
        "unassigned_waiting": 1,
    }

    clock.advance(minutes=1)
    [lead] = [row["lead_id"] for row in trail(a) if row["id"] == north]
    assert a.post(f"/api/leads/{lead}/claim", headers=WRITE).status_code == 200
    clock.advance(minutes=4)
    escalate(sessions, clock, org_id=org_of(sessions, cast_a))
    # South's lead went late and then very late; the Unassigned one went late once.
    after = scorecard(a)
    assert 0.9 <= after.pop("claim_median_minutes") <= 1.0
    claims = after.pop("claims")
    assert 0.9 <= claims.pop("fastest_minutes") <= 1.0
    assert claims == {"count": 1, "on_time": 1, "late": 0, "very_late": 0}
    assert after == {
        "leads": 3,
        "in_team": 2,
        "without_owner": 1,
        "unassigned_waiting": 1,
        "escalations": 3,
    }
    assert scorecard(b) == EMPTY
    switch(a, cast_a, "South Salesperson")
    assert scorecard(a)["leads"] == 3
    gone = client(app).get("/api/sandbox/scorecard")
    assert (gone.status_code, gone.json()) == (404, NOT_FOUND)
