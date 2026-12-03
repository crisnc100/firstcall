"""The model gateway: the only code that calls a model.

Every call goes through four checks in order: the kill switch, the mode, the key, and the
budget pre-check. Then it is made (or replayed) and logged with its model, tokens, cost and
latency. Intake text is placed only in the user message; the system prompt is a fixed
constant per task, so text written to steer a reader never gains a system prompt's weight.

Modes:
- replay: answers recorded from earlier runs. A miss raises ReplayMissError.
- record: real calls whose answers are saved; a request already recorded is answered from
  its recording. Input that is not from the synthetic generator raises NotSyntheticError
  before any call.
- live: real calls under the budget guard. In beta, a request already recorded is answered
  from its recording first, so the demo's sample messages cost nothing, reserve nothing and
  still replay once the site cap is reached.
- offline: no calls; every message takes the rules path.

Each reservation and settlement locks the ledger row. Failed or interrupted attempts
keep their reservations because the provider may bill a call that timed out on our side.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, date
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from firstcall.core.clock import Clock
from firstcall.db import BudgetLedger, ModelCall, SiteBudgetLedger
from firstcall.model.prices import Price, load_prices
from firstcall.model.prompts import SYSTEM_PROMPTS, user_message
from firstcall.model.recordings import Recording, Recordings, request_key
from firstcall.model.synthetic import SyntheticIndex
from firstcall.model.transport import (
    Transport,
    TransportError,
    TransportReply,
    TransportRequest,
    make_transport,
)
from firstcall.sandbox.sessions import reserve_paid_read
from firstcall.settings import Settings

ATTEMPTS = 2
CHARS_PER_TOKEN = 3
SITE_DAILY_CAP_USD = Decimal("1.00")
SITE_COST_UNIT = Decimal("0.000000001")

KILL_SWITCH = "kill_switch"
OFFLINE = "offline"
NO_KEY = "no_key"
BUDGET = "budget"
DOWN = "down"


class ModelUnavailableError(Exception):
    """No answer this time. The caller takes the rules path and marks the message for a
    reread. `reason` is one of the constants above."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ReplayMissError(Exception):
    """Replay mode has no recorded answer for this request."""


class NotSyntheticError(Exception):
    """Record mode was given input that is not from the synthetic generator."""


@dataclass(frozen=True)
class ModelRequest:
    org_id: uuid.UUID
    message_id: uuid.UUID | None
    task: str
    # The message as the model reads it. It goes only into the user message.
    intake_text: str
    # Org configuration the model chooses from (items, teams). Never message text.
    context: str
    schema: dict[str, Any]
    # The stored intake bytes, which record mode checks against the synthetic corpus.
    raw: bytes
    # The note being read, for a read_note request; its calls are logged against it.
    note_id: uuid.UUID | None = None


@dataclass(frozen=True)
class ModelReply:
    model: str
    content: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: Decimal
    latency_ms: int


@dataclass(frozen=True)
class GatewayConfig:
    mode: str
    model: str
    has_key: bool
    off: bool
    daily_cap_usd: Decimal
    timeout_seconds: float
    max_output_tokens: int
    site_budget: bool = False

    @classmethod
    def from_settings(cls, settings: Settings) -> GatewayConfig:
        return cls(
            mode=settings.model_mode,
            model=settings.model_name,
            has_key=bool(settings.model_key.get_secret_value()),
            off=settings.model_off,
            daily_cap_usd=settings.model_daily_cap_usd,
            timeout_seconds=settings.model_timeout_seconds,
            max_output_tokens=settings.model_max_output_tokens,
            site_budget=settings.env == "beta",
        )


class Gateway:
    def __init__(
        self,
        sessions: sessionmaker[Any],
        clock: Clock,
        config: GatewayConfig,
        *,
        transport: Transport | None = None,
        recordings: Recordings | None = None,
        synthetic: SyntheticIndex | None = None,
        prices: dict[str, Price] | None = None,
    ) -> None:
        self.sessions = sessions
        self.clock = clock
        self.config = config
        self.transport = transport
        self.recordings = recordings
        self.synthetic = synthetic
        self.price: Price | None = None
        if config.mode in ("live", "record", "replay") and not config.model:
            raise ValueError(f"model mode {config.mode} needs FIRSTCALL_MODEL_NAME")
        if config.mode in ("replay", "record") and recordings is None:
            raise ValueError(f"model mode {config.mode} needs a recordings folder")
        if config.mode == "record" and synthetic is None:
            raise ValueError("record mode needs the synthetic corpus index")
        if config.mode in ("live", "record"):
            if transport is None:
                raise ValueError(f"model mode {config.mode} needs a transport")
            listed = load_prices() if prices is None else prices
            if config.model not in listed:
                raise ValueError(f"no listed price for {config.model}; the budget cannot be kept")
            self.price = listed[config.model]

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        sessions: sessionmaker[Any],
        clock: Clock,
        transport: Transport | None = None,
    ) -> Gateway:
        config = GatewayConfig.from_settings(settings)
        live = config.mode in ("live", "record") and config.has_key and not config.off
        if live and transport is None:
            transport = make_transport(settings)
        if config.mode in ("live", "record") and transport is None:
            # Off or without a key, no call will be made, so no transport is needed; a
            # placeholder keeps the constructor's checks uniform.
            transport = _Unused()
        recordings = (
            Recordings(Path(settings.model_recordings))
            if config.mode in ("replay", "record") or (config.mode == "live" and config.site_budget)
            else None
        )
        synthetic = SyntheticIndex.from_gold() if config.mode == "record" else None
        return cls(
            sessions,
            clock,
            config,
            transport=transport,
            recordings=recordings,
            synthetic=synthetic,
        )

    def unavailable(self, org_id: uuid.UUID) -> str | None:
        """Why no call would be made now, or None when one would be tried."""
        config = self.config
        if config.off:
            return KILL_SWITCH
        if config.mode == "offline":
            return OFFLINE
        if config.mode in ("live", "record"):
            if not config.has_key:
                return NO_KEY
            cap = SITE_DAILY_CAP_USD if config.site_budget else config.daily_cap_usd
            if self._spent(org_id) >= cap:
                return BUDGET
        return None

    def call(self, request: ModelRequest) -> ModelReply:
        outbound = self.outbound(request)
        # A recorded answer spends nothing, so the cap does not stop it; the kill switch and
        # a missing key still do.
        recorded = (
            self.config.mode == "live"
            and self.recordings is not None
            and self._recordings(request).find(outbound) is not None
        )
        reason = self.unavailable(request.org_id)
        if reason is not None and not (recorded and reason == BUDGET):
            raise ModelUnavailableError(reason)
        if self.config.mode == "replay":
            return self._replay(request, outbound)
        if self.config.mode == "record":
            assert self.synthetic is not None
            assert self.recordings is not None
            if request.raw not in self.synthetic:
                raise NotSyntheticError("record mode only sends text from the synthetic corpus")
            if self._recordings(request).find(outbound) is not None:
                # Already recorded: answered from the recording, so a rerun spends nothing.
                return self._replay(request, outbound)
        elif recorded:
            # Logged as a replay so the demo can tell a recorded answer from a paid one.
            return self._replay(request, outbound, mode="replay")
        return self._live(request, outbound)

    def outbound(self, request: ModelRequest) -> TransportRequest:
        """What the transport is sent: the task's fixed system prompt, and the intake text
        inside the user message."""
        return TransportRequest(
            model=self.config.model,
            system=SYSTEM_PROMPTS[request.task],
            user=user_message(request.context, request.intake_text, request.task),
            schema=request.schema,
            max_output_tokens=self.config.max_output_tokens,
            timeout_seconds=self.config.timeout_seconds,
            # A schema fallback needs its own paid reservation in beta.
            retry_in_transport=not self.config.site_budget,
        )

    def _recordings(self, request: ModelRequest) -> Recordings:
        """Note answers are kept in their own file beside the message answers."""
        assert self.recordings is not None
        return self.recordings.for_task(request.task)

    def _replay(
        self, request: ModelRequest, outbound: TransportRequest, mode: str | None = None
    ) -> ModelReply:
        found = self._recordings(request).find(outbound)
        if found is None:
            raise ReplayMissError(
                f"no recorded answer for {outbound.model} (key {request_key(outbound)[:12]})"
            )
        reply = ModelReply(
            model=found.model,
            content=found.content,
            prompt_tokens=found.prompt_tokens,
            completion_tokens=found.completion_tokens,
            cost_usd=found.cost,
            latency_ms=found.latency_ms,
        )
        self._log(request, reply, ok=True, mode=mode)
        return reply

    def estimate(self, outbound: TransportRequest) -> Decimal:
        """The most a call should cost: its estimated prompt and a full-length answer."""
        assert self.price is not None
        if self.config.site_budget:
            schema = json.dumps(outbound.schema, ensure_ascii=False, separators=(",", ":"))
            prompt_tokens = sum(
                len(part.encode("utf-8")) for part in (outbound.system, outbound.user, schema)
            )
            return self.price.cost(prompt_tokens, outbound.max_output_tokens).quantize(
                SITE_COST_UNIT, rounding=ROUND_CEILING
            )
        chars = len(outbound.system) + len(outbound.user) + len(str(outbound.schema))
        prompt_tokens = -(-chars // CHARS_PER_TOKEN)
        return self.price.cost(prompt_tokens, outbound.max_output_tokens)

    def _live(self, request: ModelRequest, outbound: TransportRequest) -> ModelReply:
        assert self.transport is not None
        assert self.price is not None
        estimate = self.estimate(outbound)
        for _ in range(ATTEMPTS):
            if self.config.site_budget:
                reserved_day = self.clock.now().astimezone(UTC).date()
                self._reserve_site(reserved_day, estimate, request.org_id)
            else:
                reserved_day = None
                self._reserve(request.org_id, estimate)
            started = time.monotonic()
            try:
                answer: TransportReply = self.transport.complete(outbound)
            except TransportError:
                failed = ModelReply(outbound.model, "", 0, 0, Decimal(0), _elapsed_ms(started))
                self._log(request, failed, ok=False)
                continue
            cost = answer.cost_usd
            if cost is None:
                cost = self.price.cost(answer.prompt_tokens, answer.completion_tokens)
            reply = ModelReply(
                model=outbound.model,
                content=answer.content,
                prompt_tokens=answer.prompt_tokens,
                completion_tokens=answer.completion_tokens,
                cost_usd=cost,
                latency_ms=_elapsed_ms(started),
            )
            if reserved_day is None:
                self._settle(request.org_id, cost - estimate)
            else:
                self._settle_site(reserved_day, cost - estimate)
            self._log(request, reply, ok=True)
            if self.config.mode == "record":
                self._recordings(request).save(
                    Recording(
                        key=request_key(outbound),
                        model=reply.model,
                        content=reply.content,
                        prompt_tokens=reply.prompt_tokens,
                        completion_tokens=reply.completion_tokens,
                        cost_usd=str(reply.cost_usd),
                        latency_ms=reply.latency_ms,
                        output_mode=answer.output_mode,
                    )
                )
            return reply
        raise ModelUnavailableError(DOWN)

    def _ledger(self, session: Session, org_id: uuid.UUID) -> BudgetLedger:
        day = self.clock.now().date()
        session.execute(
            insert(BudgetLedger)
            .values(id=uuid.uuid4(), org_id=org_id, day=day, spent_usd=Decimal(0), calls=0)
            .on_conflict_do_nothing(index_elements=["org_id", "day"])
        )
        return session.scalars(
            select(BudgetLedger)
            .where(BudgetLedger.org_id == org_id, BudgetLedger.day == day)
            .with_for_update()
        ).one()

    def _spent(self, org_id: uuid.UUID) -> Decimal:
        with self.sessions() as session:
            if self.config.site_budget:
                row = session.get(SiteBudgetLedger, self.clock.now().astimezone(UTC).date())
                return row.spent_usd if row is not None else Decimal(0)
            spent = session.scalar(
                select(BudgetLedger.spent_usd).where(
                    BudgetLedger.org_id == org_id, BudgetLedger.day == self.clock.now().date()
                )
            )
        return Decimal(spent or 0)

    def _reserve(self, org_id: uuid.UUID, estimate: Decimal) -> None:
        """The budget pre-check. Refuses a call that could take the day past the cap."""
        with self.sessions.begin() as session:
            row = self._ledger(session, org_id)
            if row.spent_usd + estimate > self.config.daily_cap_usd:
                raise ModelUnavailableError(BUDGET)
            row.spent_usd += estimate
            row.calls += 1

    def _settle(self, org_id: uuid.UUID, difference: Decimal) -> None:
        with self.sessions.begin() as session:
            row = self._ledger(session, org_id)
            row.spent_usd += difference

    def _reserve_site(self, day: date, estimate: Decimal, org_id: uuid.UUID) -> None:
        with self.sessions.begin() as session:
            session.execute(
                insert(SiteBudgetLedger)
                .values(day=day)
                .on_conflict_do_nothing(index_elements=["day"])
            )
            row = session.get_one(SiteBudgetLedger, day, with_for_update=True)
            if row.spent_usd + estimate > SITE_DAILY_CAP_USD or not reserve_paid_read(
                session, org_id
            ):
                raise ModelUnavailableError(BUDGET)
            row.spent_usd += estimate

    def _settle_site(self, day: date, difference: Decimal) -> None:
        with self.sessions.begin() as session:
            row = session.get_one(SiteBudgetLedger, day, with_for_update=True)
            row.spent_usd += difference.quantize(SITE_COST_UNIT, rounding=ROUND_CEILING)

    def _log(
        self, request: ModelRequest, reply: ModelReply, ok: bool, mode: str | None = None
    ) -> None:
        try:
            self._insert_call(request, reply, ok, request.note_id, mode)
        except IntegrityError:
            if request.note_id is None:
                raise
            # The note was deleted while the model read it; the call and its cost stay.
            self._insert_call(request, reply, ok, None, mode)

    def _insert_call(
        self,
        request: ModelRequest,
        reply: ModelReply,
        ok: bool,
        note_id: uuid.UUID | None,
        mode: str | None,
    ) -> None:
        with self.sessions.begin() as session:
            session.add(
                ModelCall(
                    org_id=request.org_id,
                    message_id=request.message_id,
                    note_id=note_id,
                    model=reply.model,
                    mode=mode or self.config.mode,
                    prompt_tokens=reply.prompt_tokens,
                    completion_tokens=reply.completion_tokens,
                    cost_usd=reply.cost_usd,
                    latency_ms=reply.latency_ms,
                    ok=ok,
                )
            )


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


class _Unused:
    def complete(self, request: TransportRequest) -> TransportReply:
        raise AssertionError("no call is made while the model is off or has no key")
