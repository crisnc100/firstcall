"""A beta dollar is shared by every caller, including workers with their own gateway."""

from __future__ import annotations

import json
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from threading import Event
from typing import Literal

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.db import BudgetLedger, ModelCall, Org, SiteBudgetLedger
from firstcall.model.anthropic import AnthropicTransport
from firstcall.model.gateway import BUDGET, DOWN, Gateway, ModelRequest, ModelUnavailableError
from firstcall.model.prices import load_prices
from firstcall.model.prompts import READ_MESSAGE
from firstcall.model.recordings import Recording, Recordings, request_key
from firstcall.model.transport import TransportError
from firstcall.pipeline.jobs import run_one
from firstcall.pipeline.model_read import ModelReader
from firstcall.pipeline.reread import reread
from firstcall.settings import Settings
from tests.conftest import FakeClock
from tests.helpers import Pipeline
from tests.model_fakes import FakeTransport, answer

MODEL = "claude-haiku-5-5"
CAP = Decimal("1.00")


def _settings(
    model_mode: Literal["live", "replay"] = "live", model_recordings: str = "evals/recordings"
) -> Settings:
    return Settings(
        env="beta",
        base_url="https://demo.example",
        model_mode=model_mode,
        model_name=MODEL,
        model_key=SecretStr("fake"),
        model_off=False,
        model_daily_cap_usd=Decimal("0.01"),
        model_recordings=model_recordings,
    )


def _request(org: uuid.UUID) -> ModelRequest:
    return ModelRequest(
        org_id=org,
        message_id=None,
        task=READ_MESSAGE,
        intake_text="房子" * 100,
        context="Item list: Cedar Point Lofts",
        schema={"type": "object", "description": "物件"},
        raw=b"",
    )


@pytest.fixture
def companies(sessions: sessionmaker[Session]) -> tuple[uuid.UUID, uuid.UUID]:
    with sessions.begin() as db:
        a, b = Org(slug="a", name="A"), Org(slug="b", name="B")
        db.add_all([a, b])
        db.flush()
        return a.id, b.id


def _prefill(sessions: sessionmaker[Session], clock: FakeClock, spent: Decimal) -> None:
    with sessions.begin() as db:
        db.add(SiteBudgetLedger(day=clock.now().astimezone(UTC).date(), spent_usd=spent))


def _spend(sessions: sessionmaker[Session]) -> dict[date, Decimal]:
    with sessions() as db:
        rows = db.execute(select(SiteBudgetLedger.day, SiteBudgetLedger.spent_usd))
        return {row.day: row.spent_usd for row in rows}


def test_distinct_gateways_race_for_the_same_remaining_dollar(
    sessions: sessionmaker[Session], clock: FakeClock, companies: tuple[uuid.UUID, uuid.UUID]
) -> None:
    release = Event()

    def hold_answer(*_args: object) -> str:
        assert release.wait(10)
        return answer()

    transports = [FakeTransport(respond=hold_answer), FakeTransport(respond=hold_answer)]
    gates = [Gateway.from_settings(_settings(), sessions, clock, fake) for fake in transports]
    requests = [_request(org) for org in companies]
    reserve = gates[0].estimate(gates[0].outbound(requests[0]))
    spent = CAP - reserve - Decimal("0.000000001")
    assert spent > gates[0].config.daily_cap_usd
    _prefill(sessions, clock, spent)
    with ThreadPoolExecutor(2) as pool:
        contenders = [
            pool.submit(gate.call, req) for gate, req in zip(gates, requests, strict=True)
        ]
        try:
            refused, running = wait(contenders, timeout=8, return_when=FIRST_COMPLETED)
            assert len(refused) == len(running) == 1
            with pytest.raises(ModelUnavailableError) as error:
                refused.pop().result()
            assert error.value.reason == BUDGET
            assert _spend(sessions) == {clock.now().date(): spent + reserve}
        finally:
            release.set()
        paid = running.pop().result()
    assert sum(len(fake.requests) for fake in transports) == 1
    assert _spend(sessions) == {clock.now().date(): spent + paid.cost_usd}
    with sessions() as db:
        assert db.scalar(select(BudgetLedger.id)) is None


@pytest.mark.parametrize("all_fail", [False, True])
def test_retry_reserves_again_and_failed_attempts_keep_their_charge(
    sessions: sessionmaker[Session],
    clock: FakeClock,
    companies: tuple[uuid.UUID, uuid.UUID],
    all_fail: bool,
) -> None:
    req = _request(companies[0])
    fake = FakeTransport(
        script=[TransportError("timeout"), TransportError("timeout") if all_fail else answer()]
    )
    gate = Gateway.from_settings(_settings(), sessions, clock, fake)
    reserve = gate.estimate(gate.outbound(req))
    if all_fail:
        with pytest.raises(ModelUnavailableError) as error:
            gate.call(req)
        assert error.value.reason == DOWN
        expected = 2 * reserve
    else:
        expected = reserve + gate.call(req).cost_usd
    assert _spend(sessions) == {clock.now().date(): expected}
    assert len(fake.requests) == 2
    with sessions() as db:
        assert db.scalars(select(ModelCall.ok).order_by(ModelCall.created_at)).all() == [
            False,
            not all_fail,
        ]


@pytest.mark.parametrize("can_retry", [False, True])
def test_schema_fallback_reserves_before_a_second_http_request(
    sessions: sessionmaker[Session],
    clock: FakeClock,
    companies: tuple[uuid.UUID, uuid.UUID],
    can_retry: bool,
) -> None:
    bodies: list[dict[str, object]] = []

    def provider(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        if len(bodies) == 1:
            assert _spend(sessions)[clock.now().date()] == spent + reserve
            return httpx.Response(400, json={"error": {"message": "schema refused"}})
        assert _spend(sessions)[clock.now().date()] == spent + 2 * reserve
        return httpx.Response(
            200,
            json={
                "usage": {"input_tokens": 90, "output_tokens": 40},
                "content": [{"type": "text", "text": answer()}],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(provider))

    gate = Gateway.from_settings(_settings(), sessions, clock, AnthropicTransport("fake", client))
    req = _request(companies[0])
    reserve = gate.estimate(gate.outbound(req))
    spent = CAP - (2 if can_retry else 1) * reserve
    _prefill(sessions, clock, spent)
    if can_retry:
        paid = gate.call(req)
        assert len(bodies) == 2
        assert bodies[1]["output_config"] == {"effort": "low"}
        assert _spend(sessions) == {clock.now().date(): spent + reserve + paid.cost_usd}
    else:
        with pytest.raises(ModelUnavailableError) as error:
            gate.call(req)
        assert error.value.reason == BUDGET
        assert len(bodies) == 1
        assert _spend(sessions) == {clock.now().date(): CAP}


@pytest.mark.parametrize("unused_output", [0, 50])
def test_byte_bound_covers_long_price_and_settles_original_utc_day(
    sessions: sessionmaker[Session],
    clock: FakeClock,
    companies: tuple[uuid.UUID, uuid.UUID],
    unused_output: int,
) -> None:
    clock.current = datetime(2026, 3, 2, 18, 59, 59, tzinfo=timezone(timedelta(hours=-5)))
    reserved_day = clock.now().astimezone(UTC).date()
    req = replace(_request(companies[0]), intake_text="房" * 34_000)
    fake = FakeTransport()
    gate = Gateway.from_settings(_settings(), sessions, clock, fake)
    outbound = gate.outbound(req)
    schema = json.dumps(outbound.schema, ensure_ascii=False, separators=(",", ":"))
    fake.prompt_tokens = len((outbound.system + outbound.user + schema).encode())
    fake.completion_tokens = outbound.max_output_tokens - unused_output
    price = load_prices()[MODEL]
    assert price.long_above is not None
    assert fake.prompt_tokens > price.long_above
    reserve = gate.estimate(outbound)

    def answer_after_midnight(*_args: object) -> str:
        assert _spend(sessions) == {reserved_day: reserve}
        clock.advance(seconds=2)
        return answer()

    fake.respond = answer_after_midnight
    paid = gate.call(req)
    assert paid.cost_usd == price.cost(fake.prompt_tokens, fake.completion_tokens)
    assert paid.cost_usd <= reserve
    assert _spend(sessions) == {reserved_day: paid.cost_usd}


def test_full_site_cap_stops_reread_and_uses_rules_for_initial_messages(
    sessions: sessionmaker[Session], clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipe = Pipeline(sessions, clock)
    _prefill(sessions, clock, CAP)
    fake = FakeTransport(default=answer(name="Model Name"))
    reader = ModelReader(Gateway.from_settings(_settings(), sessions, clock, fake))
    message_id = pipe.form("site-form", {"name": "Rules Name", "listing": "Alder Ridge"})

    assert run_one(sessions, clock, reader=reader)
    message = pipe.message(message_id)
    assert message.model_unavailable == BUDGET
    assert message.needs_reread
    assert pipe.lead(message.lead_id).name == "Rules Name"

    def must_not_read(*_args: object) -> None:
        pytest.fail("the scheduler must check site spend before reading")

    monkeypatch.setattr(reader, "read", must_not_read)
    assert reread(sessions, reader) == {}
    assert fake.requests == []


def test_replay_at_a_full_site_cap_uses_only_the_recording(
    sessions: sessionmaker[Session],
    clock: FakeClock,
    companies: tuple[uuid.UUID, uuid.UUID],
    tmp_path: Path,
) -> None:
    _prefill(sessions, clock, CAP)
    fake = FakeTransport(default=answer())
    settings = _settings(model_mode="replay", model_recordings=str(tmp_path))
    gate = Gateway.from_settings(settings, sessions, clock, fake)
    req = _request(companies[1])
    Recordings(tmp_path).save(
        Recording(
            request_key(gate.outbound(req)),
            MODEL,
            answer(name="Recorded Name"),
            20,
            10,
            "0.00001",
            1,
        )
    )
    assert gate.call(req).content == answer(name="Recorded Name")
    assert fake.requests == []
    assert _spend(sessions) == {clock.now().date(): CAP}
