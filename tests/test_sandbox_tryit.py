"""The demo's Try it panel: recorded samples replay for free, typed text is read live under the
site cap, and the message trail and CRM preview stay inside the visitor's own demo."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.db import Lead, Message, ModelCall, SandboxSession, SiteBudgetLedger
from firstcall.model.gateway import SITE_DAILY_CAP_USD, Gateway
from firstcall.pipeline.jobs import run_one
from firstcall.pipeline.model_read import ModelReader, load_field_methods
from firstcall.settings import Settings
from tests.conftest import FakeClock
from tests.model_fakes import FakeTransport, answer
from tests.test_sandbox_api import (
    MISSING,
    NOT_FOUND,
    WRITE,
    client,
    org_of,
    send_form,
    start,
    switch,
)
from tests.test_sandbox_api import app as app
from tests.test_site_budget import _settings as model_settings

SAMPLES = json.loads(Path("web/src/samples.json").read_text())
GOLD = {
    row["id"]: row
    for row in map(json.loads, Path("evals/gold/seed-11/messages.jsonl").read_text().splitlines())
}
JSON_BODY = {**WRITE, "Content-Type": "application/json"}


def send_sample(browser: TestClient, body: str) -> Any:
    return browser.post("/api/sandbox/intake", content=body.encode(), headers=JSON_BODY)


def drain(sessions: sessionmaker[Session], clock: FakeClock, reader: ModelReader | None) -> None:
    while run_one(sessions, clock, 60, 5, reader):
        pass


def live_reader(
    sessions: sessionmaker[Session], clock: FakeClock, transport: FakeTransport
) -> ModelReader:
    gateway = Gateway.from_settings(model_settings("live"), sessions, clock, transport)
    return ModelReader(gateway, load_field_methods())


def trail(browser: TestClient) -> list[dict[str, Any]]:
    reply = browser.get("/api/sandbox/messages")
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_samples_are_recorded_site_form_messages_that_replay_without_a_call(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    assert len(SAMPLES) >= 5
    for sample in SAMPLES:
        gold = GOLD[sample["id"]]
        assert (gold["source"], gold["body"]) == ("site-form", sample["body"])
    beta = client(app)
    cast = start(beta)
    org = org_of(sessions, cast)
    for sample in SAMPLES:
        assert send_sample(beta, sample["body"]).status_code == 202
    transport = FakeTransport()
    drain(sessions, clock, live_reader(sessions, clock, transport))

    assert transport.requests == []
    with sessions() as db:
        calls = db.scalars(select(ModelCall).where(ModelCall.org_id == org)).all()
        assert [(call.mode, call.ok) for call in calls] == [("replay", True)] * len(SAMPLES)
        assert db.get_one(SandboxSession, org).paid_reads == 0
        assert db.scalar(select(SiteBudgetLedger.day)) is None
    # The first sends land where the default persona, North's salesperson, can open them.
    seen = {row["fields"]["name"]: row["hidden"] for row in trail(beta)}
    assert cast["viewer"]["name"] == "North Salesperson"
    first_three = [json.loads(sample["body"])["name"] for sample in SAMPLES[:3]]
    assert first_three == ["Connie Kent", "Amanda Gordon", "Collin Golden"]
    assert all(seen[name] is False for name in first_three)
    switch(beta, cast, "Admin")
    rows = trail(beta)
    assert {(row["read_by"], row["hidden"]) for row in rows} == {("recording", False)}
    placed = {row["fields"]["name"]: row["team"] and row["team"]["name"] for row in rows}
    assert placed == {
        "Connie Kent": "North",
        "Amanda Gordon": "North",
        "Collin Golden": "North",
        "Sandra Owens": "South",
        "Mary Zimmerman": None,
        "Hayley Silva": "East",
        "Lauren Thompson": "West",
        "Scott Roberson": "Central",
    }
    assert {row["status"] for row in rows} == {"lead_created"}
    assert all(row["lead_id"] for row in rows)
    first = next(row for row in rows if row["fields"]["name"] == "Connie Kent")
    assert first["fields"] == {
        "name": "Connie Kent",
        "phone": "+12065550173",
        "email": "connie.kent@postnet.example",
        "item": "Cedar Point Lofts",
    }


def test_at_the_site_cap_typed_text_falls_to_rules_and_samples_still_replay(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    beta = client(app)
    org = org_of(sessions, start(beta))
    typed = send_form(beta, "Typed Buyer")
    transport = FakeTransport(default=answer(name="Typed Buyer"))
    reader = live_reader(sessions, clock, transport)
    drain(sessions, clock, reader)
    assert len(transport.requests) == 1
    with sessions() as db:
        assert db.get_one(SandboxSession, org).paid_reads == 1
        assert db.scalars(select(ModelCall.mode).where(ModelCall.org_id == org)).all() == ["live"]

    with sessions.begin() as db:
        db.get_one(SiteBudgetLedger, clock.now().date()).spent_usd = SITE_DAILY_CAP_USD
    capped = send_form(beta, "Capped Buyer")
    sample = send_sample(beta, SAMPLES[0]["body"])
    drain(sessions, clock, reader)
    assert len(transport.requests) == 1
    with sessions() as db:
        assert db.get_one(SiteBudgetLedger, clock.now().date()).spent_usd == SITE_DAILY_CAP_USD
        assert db.get_one(SandboxSession, org).paid_reads == 1
    rows = {row["id"]: row for row in trail(beta)}
    assert rows[str(typed)]["read_by"] == "model"
    assert rows[str(typed)]["model_unavailable"] is None
    assert (rows[str(capped)]["read_by"], rows[str(capped)]["model_unavailable"]) == (
        "rules",
        "budget",
    )
    assert rows[str(capped)]["status"] == "lead_created"
    # A recorded answer spends nothing, so a sample still replays at the cap.
    replayed = rows[sample.json()["message_id"]]
    assert (replayed["read_by"], replayed["model_unavailable"]) == ("recording", None)


def test_local_live_mode_never_reads_recordings(
    sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    local = Settings(
        model_mode="live",
        model_name="claude-haiku-5-5",
        model_key=model_settings().model_key,
        model_daily_cap_usd=Decimal("0.01"),
    )
    assert Gateway.from_settings(local, sessions, clock, FakeTransport()).recordings is None
    beta = Gateway.from_settings(model_settings("live"), sessions, clock, FakeTransport())
    assert beta.recordings is not None


def test_listings_trail_duplicates_and_waiting_messages(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    beta = client(app)
    cast = start(beta)
    world = yaml.safe_load(Path("config/demo.yaml").read_text())
    assert sorted((row["team"], row["name"]) for row in cast["listings"]) == sorted(
        (team["name"], item) for team in world["teams"] for item in team["items"]
    )
    assert trail(beta) == []
    first = send_sample(beta, SAMPLES[0]["body"])
    again = send_sample(beta, SAMPLES[0]["body"])
    assert (first.status_code, again.status_code) == (202, 200)
    assert again.json() == {
        "status": "duplicate_delivery",
        "message_id": first.json()["message_id"],
    }
    [waiting] = trail(beta)
    assert (waiting["id"], waiting["status"], waiting["read_by"]) == (
        first.json()["message_id"],
        "received",
        None,
    )
    drain(sessions, clock, None)
    [read] = trail(beta)
    assert (read["status"], read["read_by"], read["team"]["name"]) == (
        "lead_created",
        "rules",
        "North",
    )


def test_trail_and_crm_preview_stay_inside_the_demo_and_follow_the_board(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    a, b = client(app), client(app)
    cast_a, cast_b = start(a), start(b)
    north = send_form(a, "Buyer Alpha")
    palmetto = next(sample for sample in SAMPLES if sample["id"] == "s11-0002")
    south = send_sample(a, palmetto["body"]).json()["message_id"]
    other = send_form(b, "Buyer Beta")
    trap = a.post("/api/sandbox/intake", headers=WRITE, json={"name": "Bot", "website": "x"})
    spam = trap.json()["message_id"]
    drain(sessions, clock, None)
    with sessions() as db:
        lead_north, lead_south, lead_other = (
            db.get_one(Message, uuid.UUID(str(key))).lead_id for key in (north, south, other)
        )
    assert [row["fields"]["name"] for row in trail(b)] == ["Buyer Beta"]
    assert len(trail(a)) == 3
    # Both messages are listed, but North's salesperson sees nothing read from the South one.
    seen = {row["id"]: row for row in trail(a)}
    assert (seen[str(north)]["hidden"], seen[str(north)]["fields"]["name"]) == (
        False,
        "Buyer Alpha",
    )
    assert seen[south]["hidden"] is True
    assert seen[south]["fields"] == dict.fromkeys(("name", "phone", "email", "item"))
    assert (seen[south]["team"]["name"], seen[south]["lead_id"]) == ("South", str(lead_south))
    assert (seen[spam]["status"], seen[spam]["hidden"], seen[spam]["fields"]["name"]) == (
        "not_a_lead",
        True,
        None,
    )

    for lead in (lead_north, MISSING):
        reply = b.get(f"/api/sandbox/leads/{lead}/crm")
        assert (reply.status_code, reply.json()) == (404, NOT_FOUND)
    assert b.get(f"/api/sandbox/leads/{lead_other}/crm").status_code == 200
    # North's salesperson cannot see a South lead on the board, so not in the preview either.
    hidden = a.get(f"/api/sandbox/leads/{lead_south}/crm")
    assert (hidden.status_code, hidden.json()) == (404, NOT_FOUND)
    assert a.get(f"/api/leads/{lead_south}").status_code == 404

    assert a.post(f"/api/leads/{lead_north}/claim", headers=WRITE).status_code == 200
    record = a.get(f"/api/sandbox/leads/{lead_north}/crm").json()
    assert record["lead_id"] == str(lead_north)
    assert record["contact"] == {
        "name": "Buyer Alpha",
        "email": "buyer.alpha@buyers.example",
        "phone": None,
    }
    assert {key: record["deal"][key] for key in ("stage", "listing", "team", "owner")} == {
        "stage": "Working",
        "listing": "Cedar Point Lofts",
        "team": "North",
        "owner": "North Salesperson",
    }
    assert [(row["type"], row.get("by")) for row in record["activities"]] == [
        ("lead.created", None),
        ("lead.claimed", "North Salesperson"),
    ]
    switch(a, cast_a, "Admin")
    assert a.get(f"/api/sandbox/leads/{lead_south}/crm").json()["deal"]["team"] == "South"
    shown = {row["id"]: row for row in trail(a)}
    assert (shown[south]["hidden"], shown[south]["fields"]["item"]) == (False, "Palmetto Yard")
    assert (shown[spam]["hidden"], shown[spam]["fields"]["name"]) == (False, "Bot")
    with sessions() as db:
        assert db.get_one(Lead, lead_other).org_id == org_of(sessions, cast_b)
