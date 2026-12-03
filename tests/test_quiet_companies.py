"""Demo flags silence outward delivery and scheduled rereads even with old queues."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from unittest.mock import Mock

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.board import accounts, alerts
from firstcall.db import (
    Alert,
    Escalation,
    Lead,
    Message,
    Note,
    Org,
    PushSend,
    PushSubscription,
    Source,
    User,
)
from firstcall.intake.store import accept
from firstcall.notes import reader as note_reads
from firstcall.outbound.dispatch import Outbound
from firstcall.outbound.mail import Mailer
from firstcall.outbound.push import PushSender
from firstcall.pipeline import reread as message_reads
from firstcall.pipeline.jobs import run_one
from firstcall.pipeline.model_read import ModelReader
from firstcall.pipeline.worker import alert_tick
from firstcall.settings import Settings
from tests.conftest import FakeClock
from tests.model_fakes import FakeTransport, gateway


@dataclass(frozen=True)
class CompanyData:
    org_id: uuid.UUID
    message_id: uuid.UUID
    lead_id: uuid.UUID
    note_id: uuid.UUID
    endpoint: str
    email: str


@pytest.fixture
def companies(sessions: sessionmaker[Session], clock: FakeClock) -> dict[str, CompanyData]:
    rows = {}
    for slug in ("timing", "replay", "ordinary"):
        endpoint = f"https://fcm.googleapis.com/{slug}"
        email = f"monitor@{slug}.example"
        with sessions.begin() as db:
            org = Org(slug=slug, name=slug)
            db.add(org)
            db.flush()
            user = accounts.create_user(db, org.id, email, slug, ["monitor", "admin"])
            source = Source(
                org_id=org.id,
                slug=slug,
                kind="form",
                auth_method="token",
                field_mapping={"name": "name"},
            )
            db.add(source)
            db.flush()
            db.add(
                PushSubscription(
                    org_id=org.id,
                    user_id=user.id,
                    endpoint=endpoint,
                    created_at=clock.now(),
                    p256dh="fake",
                    auth="fake",
                )
            )
        raw = json.dumps({"name": f"Buyer {slug}"}).encode()
        message_id = accept(
            sessions, source, raw, "application/json", {}, received_at=clock.now()
        ).message_id
        assert run_one(sessions, clock)
        with sessions.begin() as db:
            message = db.get_one(Message, message_id)
            assert message.lead_id is not None
            note = Note(
                org_id=org.id,
                lead_id=message.lead_id,
                author_id=user.id,
                text=f"Note for {slug}",
                created_at=clock.now(),
                read_state="needs_model",
            )
            db.add(note)
            db.flush()
            stored = db.get_one(Org, org.id)
            stored.demo_timing = slug == "timing"
            stored.demo_replay = slug == "replay"
            rows[slug] = CompanyData(org.id, message_id, message.lead_id, note.id, endpoint, email)
        clock.advance(seconds=1)
    return rows


def test_alert_pass_silences_both_demo_flags_but_keeps_escalations(
    sessions: sessionmaker[Session], clock: FakeClock, companies: dict[str, CompanyData]
) -> None:
    mailer = Mock(spec=Mailer)
    pusher = Mock(spec=PushSender)
    pusher.send.return_value = 201
    outbound = Outbound(sessions, clock, Settings(), mailer, pusher)
    clock.advance(minutes=20)
    quiet = {companies["timing"].org_id, companies["replay"].org_id}
    ordinary = companies["ordinary"]

    with sessions.begin() as db:
        assert set(db.scalars(select(Alert.org_id))) == quiet | {ordinary.org_id}
        assert set(db.scalars(select(PushSend.org_id))) == quiet | {ordinary.org_id}
        old_alerts = list(db.scalars(select(Alert).where(Alert.org_id.in_(quiet))))
        for alert in old_alerts:
            lead = db.get_one(Lead, alert.lead_id)
            user = db.get_one(User, alert.user_id)
            assert alerts.queue(db, lead, "manual", "new", [user], clock.now()) == 0

    assert alert_tick(sessions, clock, outbound) == {"escalated": 3, "pushed": 2, "emailed": 1}
    assert {call.args[0] for call in pusher.send.call_args_list} == {ordinary.endpoint}
    mailer.send.assert_called_once()
    assert mailer.send.call_args.args[1].email == ordinary.email
    with sessions() as db:
        assert set(db.scalars(select(Escalation.org_id))) == quiet | {ordinary.org_id}
        queued = db.execute(select(Alert.id, Alert.email_state).where(Alert.org_id.in_(quiet)))
        assert set(queued) == {(alert.id, "pending") for alert in old_alerts}
        assert set(db.scalars(select(PushSend.state).where(PushSend.org_id.in_(quiet)))) == {
            "pending"
        }


def test_quiet_messages_and_notes_do_not_take_a_batch_slot(
    sessions: sessionmaker[Session],
    clock: FakeClock,
    companies: dict[str, CompanyData],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = gateway(sessions, clock, FakeTransport(default="unreadable"))
    messages = ModelReader(gate)
    notes = note_reads.NoteReader(gate)
    message_spy = Mock(wraps=messages.read)
    note_spy = Mock(wraps=notes.read)
    monkeypatch.setattr(messages, "read", message_spy)
    monkeypatch.setattr(notes, "read", note_spy)

    assert message_reads.reread(sessions, messages, limit=1) == {"unreadable": 1}
    assert note_reads.reread_notes(sessions, notes, limit=1) == {"failed": 1}
    message_spy.assert_called_once()
    note_spy.assert_called_once()
    assert message_spy.call_args.args[0].id == companies["ordinary"].message_id
    assert note_spy.call_args.args[1] == companies["ordinary"].note_id


def test_each_rereader_rechecks_a_company_marked_quiet_after_selection(
    sessions: sessionmaker[Session],
    clock: FakeClock,
    companies: dict[str, CompanyData],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    company = companies["ordinary"]
    gate = gateway(sessions, clock)
    messages = ModelReader(gate)
    notes = note_reads.NoteReader(gate)
    message_spy = Mock()
    note_spy = Mock()
    monkeypatch.setattr(messages, "read", message_spy)
    monkeypatch.setattr(notes, "read", note_spy)

    def set_quiet(quiet: bool) -> None:
        with sessions.begin() as db:
            db.get_one(Org, company.org_id).demo_replay = quiet

    due = message_reads._due

    def mark_message_after_selection(db: Session, limit: int) -> list[uuid.UUID]:
        selected = due(db, limit)
        assert selected == [company.message_id]
        set_quiet(True)
        return selected

    monkeypatch.setattr(message_reads, "_due", mark_message_after_selection)
    assert message_reads.reread(sessions, messages) == {"skipped": 1}
    message_spy.assert_not_called()

    set_quiet(False)
    zone = note_reads._zone

    def mark_note_after_selection(db: Session, lead_id: uuid.UUID) -> str:
        assert lead_id == company.lead_id
        set_quiet(True)
        return zone(db, lead_id)

    monkeypatch.setattr(note_reads, "_zone", mark_note_after_selection)
    assert note_reads.reread_notes(sessions, notes) == {}
    note_spy.assert_not_called()
