"""Industry packs: each loads as a demo company, its items cannot be mistaken for one another,
and recording a pack pays once and then replays every message."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.corpus.industries import DEFAULT_INDUSTRY, load_industries, load_industry
from firstcall.db import Org, Source, Team
from firstcall.evaluation.model_eval import (
    ModelRun,
    RecordingIncompleteError,
    industry_messages,
    record_industry,
)
from firstcall.model.synthetic import SyntheticIndex
from firstcall.seed import seed_company
from tests.model_fakes import MODEL, PRICES, FakeTransport, answer

PACKS = load_industries()
WEB_LIST = json.loads(Path("web/src/industries.json").read_text())


def test_home_comes_first_and_is_the_unchanged_demo_company() -> None:
    assert next(iter(PACKS)) == DEFAULT_INDUSTRY
    home = PACKS[DEFAULT_INDUSTRY]
    assert home.world.raw["org"]["name"] == "Larkspur Realty"
    assert [t["slug"] for t in home.world.teams] == ["north", "south", "east", "west", "central"]


def test_the_picker_lists_every_pack_in_order() -> None:
    assert [(row["slug"], row["label"]) for row in WEB_LIST] == [
        (slug, pack.label) for slug, pack in PACKS.items()
    ]


@pytest.mark.parametrize("slug", list(PACKS))
def test_no_item_name_sits_inside_another(slug: str) -> None:
    items = [item.casefold() for item in PACKS[slug].world.item_team]
    assert len(items) == len(set(items))
    for item in items:
        assert [other for other in items if other != item and item in other] == []


@pytest.mark.parametrize("slug", list(PACKS))
def test_the_site_form_sends_the_item_under_the_packs_own_word(slug: str) -> None:
    # The Try it form posts the item under vocabulary.item, so the mapping must read it there.
    form = PACKS[slug].world.source("site-form")
    assert form["field_mapping"]["item"] == PACKS[slug].vocabulary["item"]


@pytest.mark.parametrize("slug", list(PACKS))
def test_every_pack_loads_through_seed_company(slug: str, sessions: sessionmaker[Session]) -> None:
    world = PACKS[slug].world
    with sessions.begin() as db:
        org = Org(id=uuid.uuid4(), slug=f"pack-{slug}", name=world.raw["org"]["name"])
        db.add(org)
        db.flush()
        seed_company(db, org, world)
        org_id = org.id
    with sessions() as db:
        teams = {
            t.slug: list(t.items) for t in db.scalars(select(Team).where(Team.org_id == org_id))
        }
        sources = set(db.scalars(select(Source.slug).where(Source.org_id == org_id)))
    assert teams == {t["slug"]: list(t["items"]) for t in world.teams}
    assert "site-form" in sources


def test_a_pack_needs_exactly_the_three_words(tmp_path: Path) -> None:
    pack = tmp_path / "odd.yaml"
    pack.write_text("order: 1\nlabel: Odd\nvocabulary: {item: thing}\nworld: {}\n")
    with pytest.raises(ValueError, match="vocabulary"):
        load_industry(pack)


def test_new_pack_messages_are_synthetic_so_record_mode_may_send_them() -> None:
    index = SyntheticIndex.from_gold()
    for slug in PACKS:
        if slug == DEFAULT_INDUSTRY:
            continue
        messages = industry_messages(slug)
        assert messages
        assert all(row["body"].encode() in index for row in messages)


def _run(
    mode: str, folder: Path, transport: FakeTransport | None, budget: str = "1.00"
) -> ModelRun:
    return ModelRun(
        mode=mode, model=MODEL, budget_usd=Decimal(budget), recordings=folder,
        transport=transport, prices=PRICES,
    )  # fmt: skip


def test_recording_a_pack_pays_once_then_reruns_for_free(database_url: str, tmp_path: Path) -> None:
    transport = FakeTransport(default=answer(category="lead"))
    spent = record_industry("saas", database_url, _run("record", tmp_path, transport))
    assert spent > Decimal(0)
    calls = len(transport.requests)
    assert calls >= len(industry_messages("saas")) - 2
    # Every request carries the pack's own item list, as a visitor's demo sends it.
    assert all("Pocketdesk Starter" in request.user for request in transport.requests)

    again = record_industry("saas", database_url, _run("record", tmp_path, transport))
    assert again == Decimal(0)
    assert len(transport.requests) == calls


def test_a_pack_that_cannot_be_recorded_stops_with_what_it_spent(
    database_url: str, tmp_path: Path
) -> None:
    # The budget runs out after a few answers, so later messages are never recorded.
    transport = FakeTransport(default=answer(category="lead"))
    with pytest.raises(RecordingIncompleteError, match="industry saas"):
        record_industry("saas", database_url, _run("record", tmp_path, transport, "0.005"))
