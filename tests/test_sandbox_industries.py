"""Pick your business: each industry pack's demo replays every card and sample for free, its
leads reach its own teams, and two demos of different businesses never see each other."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from firstcall import api
from firstcall.corpus.industries import DEFAULT_INDUSTRY, load_industries
from firstcall.db import Lead, Message, ModelCall, Org, SandboxSession, SiteBudgetLedger, Team
from firstcall.evaluation.model_eval import industry_messages
from tests.conftest import FakeClock
from tests.model_fakes import FakeTransport
from tests.test_sandbox_api import NOT_FOUND, WRITE, client, org_of, settings, switch
from tests.test_sandbox_api import app as app
from tests.test_sandbox_tryit import GOLD as HOME_GOLD
from tests.test_sandbox_tryit import drain, live_reader, send_sample, trail

PACKS = load_industries()


def cards(slug: str, name: str) -> list[dict[str, str]]:
    folder = Path("web/src") if slug == DEFAULT_INDUSTRY else Path("web/src/industries") / slug
    return json.loads((folder / f"{name}.json").read_text())


def gold(slug: str) -> dict[str, dict[str, Any]]:
    if slug == DEFAULT_INDUSTRY:
        return HOME_GOLD
    return {row["id"]: row for row in industry_messages(slug)}


def start_as(browser: TestClient, slug: str) -> dict[str, Any]:
    response = browser.post(f"/api/sandbox?industry={slug}", headers=WRITE)
    assert response.status_code == 201, response.text
    return response.json()


def team_names(slug: str) -> set[str | None]:
    return {team["name"] for team in PACKS[slug].world.teams} | {None}


def placed_teams(sessions: sessionmaker[Session], org: Any) -> set[str | None]:
    with sessions() as db:
        return set(
            db.scalars(
                select(Team.name)
                .select_from(Lead)
                .outerjoin(Team, Team.id == Lead.team_id)
                .where(Lead.org_id == org)
            )
        )


@pytest.mark.parametrize("slug", list(PACKS))
def test_every_card_and_sample_of_a_pack_replays_without_a_call(
    slug: str, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    rush, samples = cards(slug, "rushhour"), cards(slug, "samples")
    assert 20 <= len(rush) <= 30
    assert len(samples) >= 5
    # A card that is also a sample would be stored once, then refused as a duplicate.
    assert not {row["id"] for row in rush} & {row["id"] for row in samples}
    messages = gold(slug)
    for row in rush + samples:
        assert (messages[row["id"]]["source"], messages[row["id"]]["body"]) == (
            "site-form",
            row["body"],
        )
    # The cards and samples together pass the per-minute intake limit, so a minute passes
    # between them.
    seconds = [0.0]
    beta = client(api.create_app(settings(), sessions, clock, monotonic=lambda: seconds[0]))
    cast = start_as(beta, slug)
    assert cast["industry"] == slug
    assert cast["vocabulary"] == PACKS[slug].vocabulary
    org = org_of(sessions, cast)
    for row in rush:
        assert send_sample(beta, row["body"]).status_code == 202
    seconds[0] += 120
    for row in samples:
        assert send_sample(beta, row["body"]).status_code == 202
    transport = FakeTransport()
    drain(sessions, clock, live_reader(sessions, clock, transport))

    assert transport.requests == []
    with sessions() as db:
        modes = db.scalars(select(ModelCall.mode).where(ModelCall.org_id == org)).all()
        assert modes
        assert set(modes) == {"replay"}
        assert db.get_one(SandboxSession, org).paid_reads == 0
        assert db.scalar(select(SiteBudgetLedger.day)) is None
        statuses = Counter(db.scalars(select(Message.status).where(Message.org_id == org)))
    assert statuses["attached"] >= 2
    assert statuses["not_a_lead"] >= 1
    assert statuses["lead_created"] + statuses["attached"] + statuses["not_a_lead"] == len(
        rush + samples
    )
    assert placed_teams(sessions, org) == team_names(slug)


@pytest.mark.parametrize("slug", list(PACKS))
def test_rush_hour_alone_reaches_every_team_and_unassigned(
    slug: str, app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    beta = client(app)
    org = org_of(sessions, start_as(beta, slug))
    for row in cards(slug, "rushhour"):
        assert send_sample(beta, row["body"]).status_code == 202
    drain(sessions, clock, live_reader(sessions, clock, FakeTransport()))
    with sessions() as db:
        statuses = Counter(db.scalars(select(Message.status).where(Message.org_id == org)))
    assert statuses["attached"] >= 2
    assert statuses["not_a_lead"] >= 1
    assert placed_teams(sessions, org) == team_names(slug)


def test_a_software_demo_starts_as_its_first_teams_salesperson_with_samples_in_view(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    beta = client(app)
    cast = start_as(beta, "saas")
    first = PACKS["saas"].world.teams[0]
    assert cast["viewer"]["name"] == f"{first['name']} Salesperson"
    assert {item["team"] for item in cast["listings"]} == {
        t["name"] for t in PACKS["saas"].world.teams
    }
    with sessions() as db:
        org = db.get_one(Org, org_of(sessions, cast))
        assert org.name == "Cobaltline Software"
    samples = cards("saas", "samples")
    for row in samples:
        send_sample(beta, row["body"])
    drain(sessions, clock, live_reader(sessions, clock, FakeTransport()))
    # The first three samples name the first team's products, so the starting persona sees them.
    first_three = [json.loads(row["body"])["name"] for row in samples[:3]]
    seen = {row["fields"]["name"]: row["hidden"] for row in trail(beta)}
    assert all(seen[name] is False for name in first_three)


def test_rules_alone_place_software_leads_by_product(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    # With no model at all, the product named in the form still picks the team.
    beta = client(app)
    cast = start_as(beta, "saas")
    org = org_of(sessions, cast)
    item_team = PACKS["saas"].world.item_team
    expected: dict[str, str | None] = {}
    for row in cards("saas", "rushhour"):
        fields = json.loads(row["body"])
        if fields["product"] and "@prize-center" not in fields["email"] and not fields["website"]:
            named = next(i for i in item_team if i.casefold() == fields["product"].casefold())
            expected[fields["name"]] = item_team[named]
        send_sample(beta, row["body"])
    drain(sessions, clock, None)
    with sessions() as db:
        rows = db.execute(
            select(Message.extracted, Team.slug)
            .outerjoin(Team, Team.id == Message.team_id)
            .where(Message.org_id == org)
        ).all()
    placed = {extracted["name"]: team for extracted, team in rows if extracted}
    assert expected
    assert {name: placed[name] for name in expected} == expected


def test_an_unknown_business_is_refused_and_a_live_demo_is_kept_when_another_is_asked(
    app: FastAPI, sessions: sessionmaker[Session]
) -> None:
    beta = client(app)
    refused = beta.post("/api/sandbox?industry=bakery", headers=WRITE)
    assert (refused.status_code, refused.json()) == (400, {"detail": "unknown industry"})
    assert "set-cookie" not in refused.headers
    cast = start_as(beta, "home")
    again = beta.post("/api/sandbox?industry=saas", headers=WRITE)
    assert again.status_code == 200
    assert again.json()["industry"] == "home"
    assert org_of(sessions, again.json()) == org_of(sessions, cast)


def test_switching_business_deletes_then_starts_a_new_demo(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    beta = client(app)
    home = start_as(beta, "home")
    send_sample(beta, cards("home", "samples")[0]["body"])
    assert beta.delete("/api/sandbox", headers=WRITE).status_code == 204
    saas = start_as(beta, "saas")
    assert saas["industry"] == "saas"
    assert org_of(sessions, saas) != org_of(sessions, home)
    assert trail(beta) == []
    status = beta.get("/api/sandbox").json()
    assert (status["industry"], status["vocabulary"]["item"]) == ("saas", "product")
    with sessions() as db:
        ended = db.get_one(SandboxSession, org_of(sessions, home))
        assert ended.ended_at is not None
        assert ended.industry == "home"


def test_demos_of_different_businesses_never_see_each_other(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    home, saas = client(app), client(app)
    home_cast = start_as(home, "home")
    saas_cast = start_as(saas, "saas")
    send_sample(home, cards("home", "samples")[0]["body"])
    send_sample(saas, cards("saas", "samples")[0]["body"])
    drain(sessions, clock, live_reader(sessions, clock, FakeTransport()))
    switch(home, home_cast, "Admin")
    switch(saas, saas_cast, "Admin")
    [home_row] = trail(home)
    [saas_row] = trail(saas)
    assert saas.get(f"/api/leads/{home_row['lead_id']}").json() == NOT_FOUND
    assert home.get(f"/api/leads/{saas_row['lead_id']}").json() == NOT_FOUND
    assert saas.get(f"/api/sandbox/leads/{home_row['lead_id']}/crm").json() == NOT_FOUND
    assert {team["name"] for team in home.get("/api/teams").json()} == {
        "North",
        "South",
        "East",
        "West",
        "Central",
    }
    assert {team["name"] for team in saas.get("/api/teams").json()} == {
        team["name"] for team in PACKS["saas"].world.teams
    }
