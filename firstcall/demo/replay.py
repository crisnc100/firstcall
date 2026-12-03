"""Play a day of synthetic leads against the regular board and intake functions."""

from __future__ import annotations

import heapq
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from itertools import count
from pathlib import Path
from random import Random
from typing import Annotated, Any, Literal

import yaml
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.board import accounts, dashboard, escalate, followups, leads, notes
from firstcall.core.access import Viewer
from firstcall.core.outcomes import LOST_REASONS
from firstcall.db import Alert, Job, Message, Note, Org, PushSend, SandboxSession, Source, Team
from firstcall.intake.store import accept
from firstcall.pipeline.process import process

DEFAULT_SCRIPT = Path(__file__).resolve().parents[2] / "config" / "replay.yaml"
DAY_MINUTES = 24 * 60
Outcome = Literal["won", "lost", "open"]


class Salesperson(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    name: str = Field(min_length=1, max_length=200)
    claim_minutes: float = Field(ge=0, lt=DAY_MINUTES)
    claim_rate: float = Field(default=1, ge=0, le=1)
    contact_minutes: float = Field(ge=0, lt=DAY_MINUTES)
    contact_rate: float = Field(ge=0, le=1)
    outcome_mix: dict[Outcome, Annotated[int, Field(gt=0)]] = Field(min_length=1)
    voice: bool = False


class Script(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: AwareDatetime
    arrival_seconds: int = Field(gt=0, lt=DAY_MINUTES * 60)
    followup_minutes: list[Annotated[int, Field(ge=0, lt=DAY_MINUTES)]] = Field(
        default_factory=list
    )
    salespeople: list[Salesperson] = Field(min_length=1)
    sources: dict[str, str] = Field(default_factory=dict)
    limit: int | None = Field(default=None, gt=0)


def load_script(path: Path) -> Script:
    try:
        data = yaml.safe_load(path.read_text())
    except yaml.YAMLError as error:
        raise ValueError(f"The replay script is invalid YAML: {path}") from error
    return Script.model_validate(data)


@dataclass
class ReplayClock:
    current: datetime

    def now(self) -> datetime:
        return self.current


@dataclass(order=True)
class Action:
    at: datetime
    order: int
    call: Callable[[], None] = field(compare=False)


class Day:
    def __init__(
        self, sessions: sessionmaker[Session], org_id: uuid.UUID, script: Script, seed: int
    ) -> None:
        self.sessions = sessions
        self.org_id = org_id
        self.script = script
        self.clock = ReplayClock(script.start.astimezone(UTC))
        self.end = self.clock.now() + timedelta(days=1)
        self.random = Random(seed)  # noqa: S311 - the script must repeat from a public seed.
        self.actions: list[Action] = []
        self.order = count()

    def later(self, at: datetime, call: Callable[[], None]) -> None:
        if at < self.end:
            heapq.heappush(self.actions, Action(at, next(self.order), call))

    def play(self, rows: Sequence[dict[str, Any]]) -> None:
        selected = rows[: self.script.limit]
        if not selected or (len(selected) - 1) * self.script.arrival_seconds >= DAY_MINUTES * 60:
            raise ValueError("Choose a nonempty set of messages that fits inside one day.")
        with self.sessions.begin() as db:
            sources = {
                row.slug: row
                for row in db.scalars(select(Source).where(Source.org_id == self.org_id))
            }
            teams = list(db.scalars(select(Team).where(Team.org_id == self.org_id)))
            if not teams:
                raise ValueError("The replay company needs at least one team.")
            cast = []
            for number, person in enumerate(self.script.salespeople, start=1):
                user = accounts.create_user(
                    db,
                    self.org_id,
                    f"script-{number}@firstcall.example",
                    person.name,
                    [],
                )
                accounts.set_memberships(
                    db, user, {team.id: "salesperson" for team in teams}, self.clock
                )
                cast.append(accounts.viewer(db, user))

        for minute in self.script.followup_minutes:
            self.later(self.clock.now() + timedelta(minutes=minute), self.follow_up)
        # Stands in for the live scheduler, which escalates every 30 seconds.
        for minute in range(15, DAY_MINUTES, 15):
            self.later(self.clock.now() + timedelta(minutes=minute), self.escalate)
        for index, row in enumerate(selected):
            slug = self.script.sources.get(row["source"], row["source"])
            if slug not in sources:
                raise ValueError(f"The replay company has no source named {slug}.")
            at = self.clock.now() + timedelta(seconds=index * self.script.arrival_seconds)
            self.later(at, partial(self.receive, sources[slug], row, cast))

        while self.actions:
            action = heapq.heappop(self.actions)
            self.clock.current = action.at
            action.call()

    def follow_up(self) -> None:
        if followups.run_nightly(self.sessions, self.clock, org_id=self.org_id)["errors"]:
            raise ValueError("The replay company's follow-up run failed.")

    def escalate(self) -> None:
        escalate.escalate(self.sessions, self.clock, org_id=self.org_id)

    def receive(self, source: Source, row: dict[str, Any], cast: list[Viewer]) -> None:
        now = self.clock.now()
        accepted = accept(
            self.sessions,
            source,
            row["body"].encode(),
            row["content_type"],
            row["headers"],
            received_at=now,
        )
        if accepted.status != "received":
            return
        with self.sessions.begin() as db:
            status = process(db, accepted.message_id, self.clock)
            job = db.scalars(select(Job).where(Job.message_id == accepted.message_id)).one()
            if status == "failed":
                raise ValueError(f"Replay message {row['id']} could not be read.")
            job.state = "done"
            message = db.get_one(Message, accepted.message_id)
            if status != "lead_created" or message.team_id is None or message.lead_id is None:
                return
            lead_id = message.lead_id

        index = self.random.randrange(len(cast))
        person, viewer = self.script.salespeople[index], cast[index]
        if person.claim_rate < 1 and self.random.random() >= person.claim_rate:
            return
        self.later(
            now + timedelta(minutes=person.claim_minutes),
            partial(self.claim, lead_id, viewer, person),
        )

    def claim(self, lead_id: uuid.UUID, viewer: Viewer, person: Salesperson) -> None:
        with self.sessions.begin() as db:
            leads.claim(db, viewer, lead_id, self.clock)
        if self.random.random() < person.contact_rate:
            self.later(
                self.clock.now() + timedelta(minutes=person.contact_minutes),
                partial(self.contact, lead_id, viewer, person),
            )

    def contact(self, lead_id: uuid.UUID, viewer: Viewer, person: Salesperson) -> None:
        text = "Called the buyer and discussed the listing."
        with self.sessions.begin() as db:
            lead = notes.locked_lead(db, viewer, lead_id)
            # The script stands in for the salesperson and supplies the finished note.
            note = Note(
                org_id=lead.org_id,
                lead_id=lead.id,
                author_id=uuid.UUID(viewer.user_id),
                source="voice" if person.voice else "typed",
                text=text,
                clean_note=text,
                read_state="read",
                created_at=self.clock.now(),
            )
            db.add(note)
            db.flush()
            notes.record_added(db, lead, note, "call", self.clock.now())

        choices = sorted(person.outcome_mix)
        outcome = self.random.choices(choices, [person.outcome_mix[key] for key in choices])[0]
        if outcome != "open":
            self.later(
                self.clock.now() + timedelta(minutes=20),
                partial(self.close, lead_id, viewer, outcome),
            )

    def close(self, lead_id: uuid.UUID, viewer: Viewer, outcome: Outcome) -> None:
        reason = self.random.choice(LOST_REASONS[:-1]) if outcome == "lost" else None
        with self.sessions.begin() as db:
            leads.set_outcome(db, viewer, lead_id, outcome, reason, None, None, self.clock)


def replay(
    sessions: sessionmaker[Session],
    company: str,
    script: Script,
    rows: Sequence[dict[str, Any]],
    seed: int,
) -> dict[str, Any]:
    """Publish one replay atomically to an empty demo company. A failed run leaves it empty."""
    with sessions.begin() as transaction:
        scoped = sessionmaker(
            transaction.connection(),
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        with scoped.begin() as db:
            org = db.scalar(select(Org).where(Org.slug == company).with_for_update())
            if org is None or not org.demo_timing or db.get(SandboxSession, org.id) is not None:
                raise ValueError("Choose a company set up with demo timing.")
            if org.demo_replay or db.scalar(
                select(Message.id).where(Message.org_id == org.id).limit(1)
            ):
                raise ValueError("The replay company must be empty.")
            org_id = org.id

        day = Day(scoped, org_id, script, seed)
        scoped.configure(info={"replay_clock": day.clock})
        day.play(rows)
        with scoped.begin() as db:
            # The normal workflow queues alerts. Discard the replay's queue before any
            # sender can see it, even when real users belong to this demo company.
            alerts = select(Alert.id).where(Alert.org_id == org_id)
            db.execute(delete(PushSend).where(PushSend.alert_id.in_(alerts)))
            db.execute(delete(Alert).where(Alert.org_id == org_id))
            db.get_one(Org, org_id).demo_replay = True
            return {"banner": dashboard.DEMO_BANNER, "metrics": dashboard.report(db, org_id)}
