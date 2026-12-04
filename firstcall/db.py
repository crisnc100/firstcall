"""Database tables and the session factory.

Every domain table carries a non-null org_id, so isolation per company can come later.
`orgs` is the root of that tree, and `heartbeats` records processes, not company data.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    Select,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    func,
    select,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

NOT_DOMAIN_TABLES = frozenset({"orgs", "heartbeats", "site_budget_ledger"})

WORKING_STATUSES = ("received", "processing")
TERMINAL_STATUSES = (
    "lead_created",
    "attached",
    "not_a_lead",
    "duplicate_content",
    "failed",
)
LEAD_STATES = ("pool", "owned", "nurture", "won", "lost", "not_real")
TEAM_ROLES = ("salesperson", "team_lead")
ORG_ROLES = ("monitor", "admin")
PUSH_STATES = ("pending", "sent", "failed", "gone")
EMAIL_STATES = ("pending", "sent", "refused", "failed")
# duplicate_delivery is a terminal answer, not a row: a repeat delivery stores nothing new.
MESSAGE_STATUSES = WORKING_STATUSES + TERMINAL_STATUSES


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {dict[str, Any]: JSON, list[Any]: JSON}


def _uuid() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def _org() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("orgs.id"), nullable=False, index=True)


class Org(Base):
    __tablename__ = "orgs"
    id: Mapped[uuid.UUID] = _uuid()
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))

    demo_timing: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    demo_replay: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


def quiet_orgs() -> Select[uuid.UUID]:
    return select(Org.id).where(Org.demo_timing | Org.demo_replay | ~outside_sandboxes(Org.id))


def is_quiet_org(session: Session, org_id: uuid.UUID) -> bool:
    return session.scalar(quiet_orgs().where(Org.id == org_id)) is not None


class Team(Base):
    __tablename__ = "teams"
    __table_args__ = (UniqueConstraint("org_id", "slug"),)
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    slug: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(64))
    business_hours: Mapped[dict[str, Any]] = mapped_column(JSON)
    # Items of interest (listings, products) that place a message into this team.
    items: Mapped[list[Any]] = mapped_column(JSON, default=list)
    # Minutes per escalation level, overriding the defaults in core/escalation.py.
    escalation: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # The follow-up cadence, overriding the defaults in core/cadence.py.
    cadence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, server_default="{}")


class Agent(Base):
    """A third party who writes on a buyer's behalf. Their contacts are never identities."""

    __tablename__ = "agents"
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(32))


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (
        CheckConstraint(_in("kind", ("email", "form", "call")), name="source_kind"),
        CheckConstraint(_in("auth_method", ("basic", "token", "hmac")), name="source_auth"),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(16))
    auth_method: Mapped[str] = mapped_column(String(16))
    basic_user: Mapped[str | None] = mapped_column(String(200))
    basic_password_hash: Mapped[str | None] = mapped_column(Text)
    token_hash: Mapped[str | None] = mapped_column(String(64))
    # The HMAC secret lives in this environment variable, never in the database.
    hmac_secret_env: Mapped[str | None] = mapped_column(String(100))
    field_mapping: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    default_team_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("teams.id"))
    delivery_id_header: Mapped[str | None] = mapped_column(String(100))
    relay_senders: Mapped[list[Any]] = mapped_column(JSON, default=list)
    tracking_numbers: Mapped[list[Any]] = mapped_column(JSON, default=list)
    spam_senders: Mapped[list[Any]] = mapped_column(JSON, default=list)
    honeypot_field: Mapped[str | None] = mapped_column(String(100))
    # Web origins whose pages may post to this source from a browser (CORS).
    allowed_origins: Mapped[list[Any]] = mapped_column(JSON, default=list)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("source_id", "delivery_key"),
        CheckConstraint(_in("status", MESSAGE_STATUSES), name="message_status"),
        CheckConstraint(
            f"{_in('status', WORKING_STATUSES)} OR (reason IS NOT NULL AND reason <> '')",
            name="terminal_has_reason",
        ),
        Index("messages_source_body", "source_id", "body_sha256", "received_at"),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sources.id"))
    # Arrival time: the database clock at insert. Every timer starts here.
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()")
    )
    source_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content_type: Mapped[str] = mapped_column(String(100))
    raw: Mapped[bytes] = mapped_column(LargeBinary)
    body_sha256: Mapped[str] = mapped_column(String(64))
    delivery_key: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(32), default="received")
    reason: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(16))
    extracted: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id"), index=True)
    team_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("teams.id"))
    clean_body_sha256: Mapped[str | None] = mapped_column(String(64))
    # Set when the model read gave no answer; a reread fills the empty fields later.
    needs_reread: Mapped[bool] = mapped_column(Boolean, default=False)
    # The model's parsed answer, kept apart from the combined reading in `extracted`.
    model_answer: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    # Why the last model read gave no answer: kill_switch, offline, no_key, budget, down or
    # unreadable; or set_aside or "error: <type>", set by the reread job.
    model_unavailable: Mapped[str | None] = mapped_column(String(32))
    # Rereads of this message that raised; the reread job gives up after a few.
    reread_errors: Mapped[int] = mapped_column(Integer, default=0)


class Lead(Base):
    __tablename__ = "leads"
    __table_args__ = (CheckConstraint(_in("state", LEAD_STATES), name="lead_state"),)
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    # None is the Unassigned pool.
    team_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("teams.id"), index=True)
    state: Mapped[str] = mapped_column(String(16), default="pool")
    created_by_message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("messages.id", use_alter=True), unique=True
    )
    arrival_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    name: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(320))
    item: Mapped[str | None] = mapped_column(String(200))
    # Lead ids this lead may duplicate; a person decides, nothing merges automatically.
    possible_duplicates: Mapped[list[Any]] = mapped_column(JSON, default=list)
    # Fields a person has set. The model reread never changes them.
    edited_fields: Mapped[list[Any]] = mapped_column(JSON, default=list)
    # Notes for the monitor, such as the reread finding that the message is not a lead.
    flags: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    # When the lead last entered a pool. Arrival never moves; this does.
    pool_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Time to claim, set by the first claim only: a return or reopen keeps the first figures.
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claim_minutes: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    claim_business_minutes: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    # When the current owner took the lead; claimed_at is the first claim only.
    owned_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Time to first real contact: the earliest contact on the lead, from arrival.
    first_contact_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_contact_minutes: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    first_contact_business_minutes: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    # The start of the current stretch with no contact, which the contact-due escalation
    # counts from. Set when the lead is first owned and on every reopen; a contact clears it.
    # Release, reclaim and reassign leave it alone, so they cannot restart the clock.
    uncontacted_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set by delete lead. The row stays, emptied of the buyer, as the anchor of its events.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Identity(Base):
    """A normalised phone or email that later messages from the same buyer match on."""

    __tablename__ = "identities"
    __table_args__ = (
        UniqueConstraint("lead_id", "kind", "value"),
        CheckConstraint(_in("kind", ("phone", "email")), name="identity_kind"),
        Index("identities_lookup", "org_id", "kind", "value"),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"))
    kind: Mapped[str] = mapped_column(String(8))
    value: Mapped[str] = mapped_column(String(320))


class Activity(Base):
    """A later message added to an existing lead."""

    __tablename__ = "activities"
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"), index=True)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("messages.id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LeadEvent(Base):
    """Append-only; written in the same transaction as the change it records (the outbox)."""

    __tablename__ = "lead_events"
    __table_args__ = (UniqueConstraint("lead_id", "seq"), UniqueConstraint("lead_id", "cause"))
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    org_id: Mapped[uuid.UUID] = _org()
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"))
    seq: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    # What caused the event, such as "message:<id>"; replaying a cause adds nothing.
    cause: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Job(Base):
    """Work for the workers: processing a message, reading a note or transcribing a voice
    note. Exactly one subject is set."""

    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("message_id", "kind"),
        UniqueConstraint("note_id", "kind"),
        CheckConstraint(_in("state", ("queued", "running", "done", "failed")), name="job_state"),
        CheckConstraint("(message_id IS NULL) <> (note_id IS NULL)", name="job_subject"),
        Index("jobs_ready", "state", "run_after"),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    message_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("messages.id"))
    note_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("notes.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    kind: Mapped[str] = mapped_column(String(32), default="process")
    state: Mapped[str] = mapped_column(String(16), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    run_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class ModelCall(Base):
    """One model call with its tokens, cost and latency."""

    __tablename__ = "model_calls"
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    message_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("messages.id"))
    note_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("notes.id"))
    model: Mapped[str] = mapped_column(String(200))
    mode: Mapped[str] = mapped_column(String(16))
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BudgetLedger(Base):
    """Model spend per org and day, so the daily cap survives a restart."""

    __tablename__ = "budget_ledger"
    __table_args__ = (UniqueConstraint("org_id", "day"),)
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    day: Mapped[date] = mapped_column(Date)
    spent_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    calls: Mapped[int] = mapped_column(BigInteger, default=0)


class SiteBudgetLedger(Base):
    __tablename__ = "site_budget_ledger"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    spent_usd: Mapped[Decimal] = mapped_column(Numeric(18, 9), server_default=text("0"))


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("org_id", "email"), UniqueConstraint("org_id", "id"))
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    # Stored lowercased; sign-in lowercases what is typed.
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str] = mapped_column(String(200))
    # None until an admin sets a password; such a user cannot sign in.
    password_hash: Mapped[str | None] = mapped_column(Text)
    # Org-wide roles: monitor, admin. Team roles live on memberships.
    roles: Mapped[list[Any]] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SandboxSession(Base):
    __tablename__ = "sandbox_sessions"
    __table_args__ = (
        ForeignKeyConstraint(
            ("org_id", "user_id"), ("users.org_id", "users.id"), name="sandbox_user_in_org"
        ),
    )
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orgs.id"), primary_key=True)
    user_id: Mapped[uuid.UUID]
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_reads: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # The pack in config/industries the demo was seeded from.
    industry: Mapped[str] = mapped_column(String(32), server_default="home")


def outside_sandboxes(org_id: Any) -> Any:
    return org_id.not_in(select(SandboxSession.org_id))


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "team_id"),
        CheckConstraint(_in("role", TEAM_ROLES), name="membership_role"),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))


class UserSession(Base):
    """A signed-in browser. The cookie holds a random token; only its hash is stored."""

    __tablename__ = "user_sessions"
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Alert(Base):
    """One alert for one user. Push goes out at once; email waits for the digest."""

    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint("lead_id", "kind", "user_id", "cause"),
        CheckConstraint(_in("email_state", EMAIL_STATES), name="alert_email_state"),
        Index("alerts_email_pending", "email_state", "user_id"),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    # The lead's team when the alert was made; None is Unassigned. Push tags and email
    # digests group by it.
    team_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("teams.id"))
    kind: Mapped[str] = mapped_column(String(32))
    cause: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    email_state: Mapped[str] = mapped_column(String(16), default="pending")
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # A failed digest is not tried again before this.
    email_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PushSend(Base):
    """One alert to one device. A subscription the push service calls gone leaves its sends
    behind with no subscription, so the record of what was tried survives."""

    __tablename__ = "push_sends"
    __table_args__ = (
        UniqueConstraint("alert_id", "subscription_id"),
        CheckConstraint(_in("state", PUSH_STATES), name="push_state"),
        Index("push_sends_pending", "state"),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    alert_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("alerts.id"), index=True)
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("push_subscriptions.id", ondelete="SET NULL")
    )
    state: Mapped[str] = mapped_column(String(16), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_status: Mapped[int | None] = mapped_column(Integer)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Escalation(Base):
    """A level that fired for one stay of a lead in a pool. The unique key stops a second
    tick sending it again; a lead that re-enters a pool starts a new stay."""

    __tablename__ = "escalations"
    __table_args__ = (UniqueConstraint("lead_id", "level", "stay"),)
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"), index=True)
    level: Mapped[str] = mapped_column(String(32))
    # The lead's pool_since when the level fired: which stay it belongs to.
    stay: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InboxEmail(Base):
    """The in-app inbox: where alert email lands when the email backend is the inbox."""

    __tablename__ = "inbox_emails"
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    subject: Mapped[str] = mapped_column(String(300))
    text_body: Mapped[str] = mapped_column(Text)
    html_body: Mapped[str] = mapped_column(Text)
    # In-app paths the page may link, built by the server; the page never links text.
    links: Mapped[list[Any]] = mapped_column(JSON, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


NOTE_READ_STATES = ("transcribing", "pending", "read", "needs_model", "failed")
NOTE_SOURCES = ("typed", "voice")


class Note(Base):
    """A note a person wrote or recorded on a lead. A typed note is never edited. A voice
    note is created empty and filled once, by its transcription. Delete lead removes both."""

    __tablename__ = "notes"
    __table_args__ = (
        CheckConstraint(_in("read_state", NOTE_READ_STATES), name="note_read_state"),
        CheckConstraint(_in("source", NOTE_SOURCES), name="note_source"),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(8), default="typed", server_default="typed")
    # transcribing while a voice note waits for its transcript; then the model's read:
    # pending until its job runs; needs_model when no model answered (a reread tries again);
    # failed when the answer was unreadable, a reread raised, its job ran out of attempts,
    # or the memo could not be transcribed.
    read_state: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    read_reason: Mapped[str | None] = mapped_column(String(32))
    clean_note: Mapped[str | None] = mapped_column(Text)
    model_answer: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VoiceAudio(Base):
    """A voice memo's audio while it waits to be transcribed. The row is deleted in the
    transaction that ends the transcription, whichever way it ends, or by the 30-minute
    expiry. Deleted means gone at commit; the bytes stay in Postgres's write-ahead log and
    backups until those turn over."""

    __tablename__ = "voice_audio"
    __table_args__ = (
        CheckConstraint(_in("format", ("webm", "mp4", "wav", "mp3", "ogg")), name="audio_format"),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"), index=True)
    note_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("notes.id"), unique=True)
    format: Mapped[str] = mapped_column(String(8))
    # The length measured by decoding at upload.
    seconds: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    audio: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class NoteSuggestion(Base):
    """A contact the model read in a note. It logs nothing until a person confirms it."""

    __tablename__ = "note_suggestions"
    __table_args__ = (
        UniqueConstraint("note_id", "kind"),
        CheckConstraint(_in("kind", ("call", "text", "email", "meeting")), name="suggestion_kind"),
        CheckConstraint(
            _in("state", ("open", "confirmed", "dismissed", "already_logged")),
            name="suggestion_state",
        ),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"), index=True)
    note_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("notes.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    # The note's own words that show the contact happened.
    quote: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(16), default="open")
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Contact(Base):
    """A real contact with the buyer, logged by a person from a note. One per note and kind,
    so a typed action and a confirmed suggestion of the same kind log it once."""

    __tablename__ = "contacts"
    __table_args__ = (
        UniqueConstraint("note_id", "kind"),
        CheckConstraint(_in("kind", ("call", "text", "email", "meeting")), name="contact_kind"),
        CheckConstraint(_in("source", ("typed", "suggestion")), name="contact_source"),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"), index=True)
    note_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("notes.id"))
    kind: Mapped[str] = mapped_column(String(16))
    # Who was in touch with the buyer (the note's author) and who logged it.
    made_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    logged_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    source: Mapped[str] = mapped_column(String(16))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LeadProfile(Base):
    """The buyer profile (BANT). `person_fields` lists fields a person set; the model never
    changes those."""

    __tablename__ = "lead_profiles"
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"), unique=True)
    budget_text: Mapped[str | None] = mapped_column(Text)
    budget_min: Mapped[int | None] = mapped_column(BigInteger)
    budget_max: Mapped[int | None] = mapped_column(BigInteger)
    authority: Mapped[str] = mapped_column(String(32), default="unknown")
    authority_others: Mapped[str | None] = mapped_column(Text)
    need: Mapped[str | None] = mapped_column(Text)
    timeline_text: Mapped[str | None] = mapped_column(Text)
    timeline_month: Mapped[str | None] = mapped_column(String(7))
    notes: Mapped[str | None] = mapped_column(Text)
    person_fields: Mapped[list[Any]] = mapped_column(JSON, default=list)
    # For each field the model set, the creation time of the note it came from, so an older
    # note read late never replaces a newer note's value.
    model_from: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, server_default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Outcome(Base):
    """An outcome set on a lead. Insert-only: a trigger refuses UPDATE, and refuses DELETE
    unless the lead has been deleted, so a reopen never erases one."""

    __tablename__ = "outcomes"
    __table_args__ = (
        CheckConstraint(_in("outcome", ("won", "lost", "not_real", "nurture")), name="outcome"),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"), index=True)
    outcome: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(String(32))
    reason_text: Mapped[str | None] = mapped_column(Text)
    competitor: Mapped[str | None] = mapped_column(String(200))
    by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Followup(Base):
    """A task for the lead's owner to get in touch. It never contacts the buyer. A lead has at
    most one open follow-up; a touch closes it as done, and the lead leaving its owner closes
    it as cancelled."""

    __tablename__ = "followups"
    __table_args__ = (
        CheckConstraint(_in("state", ("open", "done", "cancelled")), name="followup_state"),
        Index(
            "followups_one_open",
            "lead_id",
            unique=True,
            postgresql_where=text("state = 'open'"),
        ),
    )
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"), index=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    # The team's local date the step fell due; done on or before it is on time.
    due_on: Mapped[date] = mapped_column(Date)
    step: Mapped[str] = mapped_column(String(32))
    next_step: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(16), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # When the daily follow-up run last moved it to a newer step; null while it is on its
    # first.
    moved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FollowupRun(Base):
    """One nightly follow-up run for a team and its local date. The unique key makes a
    second run that day do nothing."""

    __tablename__ = "followup_runs"
    __table_args__ = (UniqueConstraint("team_id", "local_date"),)
    id: Mapped[uuid.UUID] = _uuid()
    org_id: Mapped[uuid.UUID] = _org()
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id"))
    local_date: Mapped[date] = mapped_column(Date)
    ran_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    leads: Mapped[int] = mapped_column(Integer, default=0)
    opened: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)


class Heartbeat(Base):
    """A worker or scheduler's last sign of life, read by its compose healthcheck."""

    __tablename__ = "heartbeats"
    process: Mapped[str] = mapped_column(String(200), primary_key=True)
    beat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def make_engine(url: str) -> Engine:
    # A failed statement's values (a note, a transcript, a message) never go into its error
    # text, so they cannot reach a log through it.
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


def make_sessions(engine: Engine) -> sessionmaker[Any]:
    return sessionmaker(engine, expire_on_commit=False)
