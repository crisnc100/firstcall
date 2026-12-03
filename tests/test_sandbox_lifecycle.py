"""The sandbox uses the normal worker and gateway, and its sweep owns every company row."""

from __future__ import annotations

import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

from firstcall.board import accounts
from firstcall.db import (
    NOT_DOMAIN_TABLES,
    Activity,
    Alert,
    Base,
    BudgetLedger,
    Escalation,
    Followup,
    FollowupRun,
    InboxEmail,
    Job,
    Lead,
    Message,
    ModelCall,
    Note,
    NoteSuggestion,
    Org,
    PushSend,
    PushSubscription,
    SandboxSession,
    SiteBudgetLedger,
    User,
    VoiceAudio,
    is_quiet_org,
)
from firstcall.demo.replay import DEFAULT_SCRIPT, load_script, replay
from firstcall.model.gateway import BUDGET, DOWN, Gateway, ModelUnavailableError
from firstcall.model.transport import TransportError
from firstcall.pipeline.jobs import run_one
from firstcall.pipeline.model_read import ModelReader
from firstcall.pipeline.worker import tick
from firstcall.sandbox.sessions import MAX_PAID_READS
from firstcall.sandbox.sweep import DELETE_ORDER, sweep
from firstcall.seed import seed
from tests.conftest import FakeClock
from tests.model_fakes import FakeTransport, answer
from tests.test_sandbox_api import WRITE, client, org_of, send_form, settings, start
from tests.test_sandbox_api import app as app
from tests.test_site_budget import MODEL, _request
from tests.test_site_budget import _settings as model_settings


def test_committed_recording_matches_sandbox_intake(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    beta = client(app)
    cast = start(beta)
    org = org_of(sessions, cast)
    record = next(
        row
        for row in map(
            json.loads, Path("evals/gold/seed-11/messages.jsonl").read_text().splitlines()
        )
        if row["id"] == "s11-0002"
    )
    reply = beta.post(
        "/api/sandbox/intake",
        content=record["body"],
        headers={**WRITE, "Content-Type": "application/json"},
    )
    assert reply.status_code == 202, reply.text
    transport = FakeTransport()
    gateway = Gateway.from_settings(model_settings("replay"), sessions, clock, transport)
    assert run_one(sessions, clock, 60, 5, ModelReader(gateway))
    with sessions() as db:
        call = db.scalars(select(ModelCall).where(ModelCall.org_id == org)).one()
        assert (call.mode, call.model, call.ok) == ("replay", MODEL, True)
        assert call.message_id == uuid.UUID(reply.json()["message_id"])
        assert db.get_one(SandboxSession, org).paid_reads == 0
        assert db.scalar(select(SiteBudgetLedger.day)) is None
    assert transport.requests == []


def test_paid_attempts_count_retries_and_share_the_site_reservation(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    a, b = (org_of(sessions, start(client(app))) for _ in range(2))
    assert MAX_PAID_READS == 30
    with sessions.begin() as db:
        db.get_one(SandboxSession, a).paid_reads = 28
        db.get_one(SandboxSession, b).paid_reads = 29
    failing = FakeTransport(script=[TransportError("failed"), TransportError("failed")])
    gateway = Gateway.from_settings(model_settings(), sessions, clock, failing)
    request = _request(a)
    reserve = gateway.estimate(gateway.outbound(request))
    with pytest.raises(ModelUnavailableError) as failed:
        gateway.call(request)
    assert failed.value.reason == DOWN
    with pytest.raises(ModelUnavailableError) as blocked:
        gateway.call(request)
    assert blocked.value.reason == BUDGET
    assert len(failing.requests) == 2
    with sessions() as db:
        assert db.get_one(SiteBudgetLedger, clock.now().date()).spent_usd == 2 * reserve

    transport = FakeTransport(default=answer())
    gates = [Gateway.from_settings(model_settings(), sessions, clock, transport) for _ in range(2)]

    def attempt(gate: Gateway) -> Decimal | str:
        try:
            return gate.call(_request(b)).cost_usd
        except ModelUnavailableError as error:
            return error.reason

    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(attempt, gates))
    assert answers.count(BUDGET) == 1
    assert len(transport.requests) == 1
    cost = next(result for result in answers if isinstance(result, Decimal))
    with sessions() as db:
        assert db.get_one(SandboxSession, a).paid_reads == 30
        assert db.get_one(SandboxSession, b).paid_reads == 30
        assert db.get_one(SiteBudgetLedger, clock.now().date()).spent_usd == 2 * reserve + cost


def test_quiet_marker_and_operator_paths(
    app: FastAPI,
    sessions: sessionmaker[Session],
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from typer.testing import CliRunner

    from firstcall import cli

    local = seed(sessions, demo_timing=True)
    org = org_of(sessions, start(client(app)))
    with sessions.begin() as db:
        row = db.get_one(Org, org)
        row.demo_timing = False
        db.flush()
        assert is_quiet_org(db, org)
        row.demo_timing = True
        slug = row.slug

    with pytest.raises(ValueError, match="demo timing"):
        replay(sessions, slug, load_script(DEFAULT_SCRIPT), [], seed=11)
    monkeypatch.setattr(cli, "_sessions", lambda: sessions)
    reply = CliRunner().invoke(
        cli.app, ["user", "add", "operator@example.com", "--name", "Operator"]
    )
    assert reply.exit_code == 0, reply.output
    with sessions() as db:
        assert db.scalar(select(User.org_id).where(User.email == "operator@example.com")) == local


def _add_erase_rows(
    db: Session,
    org: uuid.UUID,
    message: uuid.UUID,
    user: uuid.UUID,
    lead: Lead,
    clock: FakeClock,
) -> None:
    now = clock.now()
    team = lead.team_id
    assert team is not None
    common = {"org_id": org, "lead_id": lead.id}
    voice = Note(**common, author_id=user, text="", source="voice", created_at=now)
    alert = Alert(
        **common, user_id=user, team_id=team, kind="assigned", cause="erase", created_at=now
    )
    device = PushSubscription(
        org_id=org,
        user_id=user,
        endpoint="https://push.example/device",
        p256dh="public-key",
        auth="test-auth",
        created_at=now,
    )
    db.add_all([voice, alert, device])
    db.flush()
    db.add_all(
        [
            VoiceAudio(
                **common,
                note_id=voice.id,
                format="wav",
                seconds=Decimal("1"),
                audio=b"voice",
                created_at=now,
            ),
            NoteSuggestion(**common, note_id=voice.id, kind="call", quote="Called", created_at=now),
            PushSend(org_id=org, alert_id=alert.id, subscription_id=device.id),
            Escalation(**common, level="team_unclaimed", stay=lead.arrival_at, fired_at=now),
            Activity(**common, message_id=message),
            InboxEmail(
                org_id=org,
                user_id=user,
                subject="Sandbox",
                text_body="text",
                html_body="text",
                created_at=now,
            ),
            ModelCall(org_id=org, message_id=message, model=MODEL, mode="replay", ok=True),
            Followup(
                **common,
                owner_id=user,
                due_on=now.date(),
                step="call",
                next_step="Call",
                state="done",
                created_at=now,
            ),
            FollowupRun(org_id=org, team_id=team, local_date=now.date(), ran_at=now),
            SiteBudgetLedger(day=now.date(), spent_usd=Decimal("0.09")),
        ]
    )
    accounts.start_session(db, db.get_one(User, user), clock, 1)


def test_sweep_erases_every_company_table_and_retries_after_a_late_writer(
    app: FastAPI,
    sessions: sessionmaker[Session],
    clock: FakeClock,
) -> None:
    a, b = client(app), client(app)
    started = start(a)
    user = uuid.UUID(started["viewer"]["id"])
    org = org_of(sessions, started)
    keep = org_of(sessions, start(b))
    key = send_form(a, "Buyer Alpha")
    assert run_one(sessions, clock, 60, 5)
    with sessions() as db:
        lead = db.get_one(Message, key).lead_id
    assert a.post(f"/api/leads/{lead}/claim", headers=WRITE).status_code == 200
    note = a.post(
        f"/api/leads/{lead}/notes", headers=WRITE, json={"text": "Called", "action": "call"}
    )
    assert note.status_code == 201
    assert (
        a.put(f"/api/leads/{lead}/profile", headers=WRITE, json={"need": "A garage"}).status_code
        == 200
    )
    assert (
        a.post(f"/api/leads/{lead}/outcome", headers=WRITE, json={"outcome": "won"}).status_code
        == 200
    )
    with sessions.begin() as db:
        _add_erase_rows(db, org, key, user, db.get_one(Lead, lead), clock)
        job = db.scalars(select(Job).where(Job.message_id == key)).one()
        job.state = "running"
        job_id = job.id

    assert a.delete("/api/sandbox", headers=WRITE).status_code == 204
    clock.advance(minutes=4, seconds=59)
    assert sweep(sessions, clock.now()) == 0
    clock.advance(seconds=1)
    assert sweep(sessions, clock.now()) == 0
    with sessions.begin() as db:
        db.get_one(Job, job_id).state = "done"

    assert set(DELETE_ORDER) == set(Base.metadata.tables) - NOT_DOMAIN_TABLES
    with sessions.begin() as writer:
        writer.add(BudgetLedger(org_id=org, day=clock.now().date()))
        writer.flush()
        assert sweep(sessions, clock.now()) == 0
        with sessions() as db:
            assert db.get_one(Lead, lead).deleted_at is None
            assert db.get_one(Message, key).lead_id == lead
            assert (
                db.scalars(select(VoiceAudio.audio).where(VoiceAudio.org_id == org)).one()
                == b"voice"
            )

    with sessions() as db:
        for name in DELETE_ORDER:
            table = Base.metadata.tables[name]
            assert db.scalar(
                select(func.count()).select_from(table).where(table.c.org_id == org)
            ), name
    assert tick(sessions, clock, settings(model_off=True))["swept_sandboxes"] == 1
    with sessions() as db:
        for name in DELETE_ORDER:
            table = Base.metadata.tables[name]
            assert (
                db.scalar(select(func.count()).select_from(table).where(table.c.org_id == org)) == 0
            ), name
        assert db.get(Org, org) is None
        assert db.get_one(Org, keep).name
        assert db.get_one(SiteBudgetLedger, clock.now().date()).spent_usd == Decimal("0.09")
    assert b.get("/api/sandbox").status_code == 200


def test_sweep_marks_natural_expiry_in_elapsed_hours(
    sessions: sessionmaker[Session],
    clock: FakeClock,
) -> None:
    from firstcall.api import create_app

    clock.current = datetime(2026, 3, 7, 20, tzinfo=UTC)
    org = org_of(sessions, start(client(create_app(settings(), sessions, clock))))
    clock.advance(hours=23)
    with sessions.begin() as db:
        db.execute(text("SET LOCAL TIME ZONE 'America/New_York'"))
        scoped = sessionmaker(db.connection(), join_transaction_mode="create_savepoint")
        assert sweep(scoped, clock.now()) == 0
        assert db.get_one(SandboxSession, org).ended_at is None
        clock.advance(hours=1)
        assert sweep(scoped, clock.now()) == 0
        db.expire_all()
        assert db.get_one(SandboxSession, org).ended_at == clock.now()
        clock.advance(minutes=5)
        assert sweep(scoped, clock.now()) == 1
