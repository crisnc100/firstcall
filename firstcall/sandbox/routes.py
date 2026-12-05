"""Cookie-based sandbox creation, cast selection, intake, the visitor's message trail, the
CRM preview and deletion."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from firstcall.board import dashboard
from firstcall.board.accounts import viewer
from firstcall.board.leads import team_thresholds, visible
from firstcall.board.tray import may_see_tray
from firstcall.core.access import Viewer
from firstcall.core.clock import Clock
from firstcall.corpus.industries import DEFAULT_INDUSTRY, load_industries
from firstcall.db import (
    WORKING_STATUSES,
    Lead,
    Message,
    ModelCall,
    SandboxSession,
    Source,
    Team,
    User,
)
from firstcall.intake.limits import BodyTooLargeError, RateLimiter, read_limited
from firstcall.intake.store import Accepted, MessageLimitError, accept_message
from firstcall.sandbox.access import SandboxViewer
from firstcall.sandbox.crm import crm_record
from firstcall.sandbox.sessions import (
    COOKIE,
    LIFETIME,
    CreationRefusedError,
    create,
    expires_at,
    find_live,
)

MAX_BYTES = 8 * 1024
MAX_MESSAGES = 200
SITE_FORM = "site-form"
JSON_TYPE = "application/json"
TRAIL_LIMIT = 20
# The page sends the expiry of the demo it loaded, exactly as the status gave it, on the two
# writes that act on the cookie's demo as a whole. Another tab may have replaced that demo
# since, and the shared cookie would then point these writes at the new one.
DEMO_HEADER = "X-Firstcall-Demo"
STALE_DEMO = "This demo was replaced in another tab."


def _same_demo(headers: Any, row: SandboxSession) -> bool:
    """False only when the page named a different demo; a request without the header is not
    checked."""
    loaded = headers.get(DEMO_HEADER)
    return loaded is None or loaded == expires_at(row).isoformat()


class Persona(BaseModel):
    user_id: uuid.UUID


def _status(db: Session, row: SandboxSession) -> dict[str, Any]:
    people = [
        {
            "id": str(user.id),
            "name": user.name,
            "email": user.email,
            "active": user.active,
            "roles": user.roles,
            "teams": dict(viewer(db, user).teams),
        }
        for user in db.scalars(select(User).where(User.org_id == row.org_id).order_by(User.name))
    ]
    teams = db.scalars(select(Team).where(Team.org_id == row.org_id).order_by(Team.name))
    pack = load_industries()[row.industry]
    return {
        "industry": row.industry,
        "company": pack.world.raw["org"]["name"],
        "vocabulary": pack.vocabulary,
        # The team whose salesperson the demo starts as, and whose items the first samples name.
        "first_team": {key: pack.world.teams[0][key] for key in ("slug", "name")},
        "cast": people,
        "viewer": next(person for person in people if person["id"] == str(row.user_id)),
        "expires_at": expires_at(row).isoformat(),
        "listings": [
            {"name": str(item), "team": team.name} for team in teams for item in sorted(team.items)
        ],
    }


def _read_by(db: Session, message: Message) -> str | None:
    """Who read the message: the model live, a recorded model answer, or the rules alone.
    None while it waits to be read."""
    if message.status in WORKING_STATUSES:
        return None
    if message.model_answer is None:
        return "rules"
    replayed = db.scalar(
        select(ModelCall.id)
        .where(ModelCall.message_id == message.id, ModelCall.ok, ModelCall.mode == "replay")
        .limit(1)
    )
    return "recording" if replayed is not None else "model"


def _shown(db: Session, message: Message, seen_by: Viewer) -> bool:
    """Whether the selected person may see what was read from the message. The board's own
    rules decide: the lead it joined, or the Not-a-lead tray."""
    if message.lead_id is not None:
        lead = db.get(Lead, message.lead_id)
        return lead is not None and visible(seen_by, lead)
    if message.status == "not_a_lead":
        return may_see_tray(seen_by)
    return True


def _trail_row(db: Session, message: Message, seen_by: Viewer) -> dict[str, Any]:
    extracted = message.extracted or {}
    team = db.get(Team, message.team_id) if message.team_id else None
    shown = _shown(db, message, seen_by)
    return {
        "id": str(message.id),
        "received_at": message.received_at.isoformat(),
        "status": message.status,
        "reason": message.reason,
        "category": message.category,
        "read_by": _read_by(db, message),
        "model_unavailable": message.model_unavailable,
        "hidden": not shown,
        "fields": {
            name: extracted.get(name) if shown else None
            for name in ("name", "phone", "email", "item")
        },
        "team": None if team is None else {"id": str(team.id), "name": team.name},
        "lead_id": str(message.lead_id) if message.lead_id else None,
    }


def _selected(db: Session, scope: SandboxViewer) -> Viewer | None:
    user = db.scalar(
        select(User).where(User.id == scope.user_id, User.org_id == scope.org_id, User.active)
    )
    return None if user is None else viewer(db, user)


def _claim_speed(db: Session, org_id: uuid.UUID) -> dict[str, Any]:
    """Every first claim in the demo, all of them the visitor's own. A claim is on time when
    it came before the lead's team would show it as Late, counting from arrival as time to
    claim does."""
    rows = db.execute(
        select(Lead.claim_minutes, Team)
        .join(Team, Team.id == Lead.team_id)
        .where(
            Lead.org_id == org_id,
            Lead.deleted_at.is_(None),
            Lead.claim_minutes.is_not(None),
        )
    ).all()
    times: list[float] = []
    on_time = late = very_late = 0
    for minutes, team in rows:
        if minutes is None:
            continue
        times.append(float(minutes))
        # A claim needs a team, and leads never move back to Unassigned, so a claimed lead
        # always has one; a team config that does not read leaves the claim unsorted.
        try:
            late_at, very_late_at = team_thresholds(team)
        except (ValueError, KeyError, TypeError):
            continue
        if minutes >= very_late_at:
            very_late += 1
        elif minutes >= late_at:
            late += 1
        else:
            on_time += 1
    return {
        "count": len(times),
        "fastest_minutes": min(times, default=None),
        "on_time": on_time,
        "late": late,
        "very_late": very_late,
    }


def sandbox_router(
    sessions: sessionmaker[Any],
    clock: Clock,
    monotonic: Callable[[], float],
    client_ip: Callable[[Request], str],
    per_ip: RateLimiter,
    per_source: RateLimiter,
) -> APIRouter:
    router = APIRouter(prefix="/api/sandbox")
    packs = load_industries()
    creation = RateLimiter(10, monotonic, window=3600)

    @router.post("")
    def start(
        request: Request, response: Response, industry: str = DEFAULT_INDUSTRY
    ) -> dict[str, Any]:
        # A live demo is returned as it is, whatever was asked: switching business is a
        # delete first, so a stray second start never wipes the visitor's demo.
        pack = packs.get(industry)
        if pack is None:
            raise HTTPException(400, "unknown industry")
        address = client_ip(request)
        token = None
        try:
            with sessions.begin() as db:
                now = clock.now()
                row = find_live(db, request.cookies.get(COOKIE), clock)
                if row is None:
                    row, token = create(db, pack, now, lambda: creation.allow(address))
                result = _status(db, row)
        except CreationRefusedError as denied:
            raise HTTPException(denied.status, denied.detail) from denied
        if token is not None:
            response.status_code = 201
            response.set_cookie(
                COOKIE,
                token,
                path="/",
                max_age=int(LIFETIME.total_seconds()),
                httponly=True,
                secure=True,
                samesite="strict",
            )
        return result

    @router.get("")
    def status(request: Request) -> dict[str, Any]:
        with sessions.begin() as db:
            row = find_live(db, request.cookies.get(COOKIE), clock)
            if row is not None:
                return _status(db, row)
        raise HTTPException(404, "not found")

    @router.get("/messages")
    def trail(request: Request) -> list[dict[str, Any]]:
        # Every person in a demo is the same visitor, so each message is listed whoever is
        # selected, but what was read from it shows only to a person the board lets see it.
        scope: SandboxViewer = request.state.sandbox
        with sessions.begin() as db:
            seen_by = _selected(db, scope)
            if seen_by is not None:
                rows = db.scalars(
                    select(Message)
                    .where(Message.org_id == scope.org_id)
                    .order_by(Message.received_at.desc(), Message.id)
                    .limit(TRAIL_LIMIT)
                )
                return [_trail_row(db, row, seen_by) for row in rows]
        raise HTTPException(404, "not found")

    @router.get("/scorecard")
    def scorecard(request: Request) -> dict[str, Any]:
        # Counts for the whole demo, whoever is selected: like the message trail, it is all
        # the one visitor's own traffic, and no lead's details are shown.
        scope: SandboxViewer = request.state.sandbox
        with sessions.begin() as db:
            metrics = dashboard.report(db, scope.org_id)
            in_team, waiting = db.execute(
                select(func.count(), func.count().filter(Lead.state == "pool")).where(
                    Lead.org_id == scope.org_id,
                    Lead.deleted_at.is_(None),
                    Lead.team_id.is_not(None),
                )
            ).one()
            claims = _claim_speed(db, scope.org_id)
        return {
            "leads": metrics["leads"],
            "claim_median_minutes": metrics["speed"]["claim"]["wall"]["median"],
            "in_team": in_team,
            "without_owner": waiting,
            "unassigned_waiting": metrics["unclaimed"] - waiting,
            "escalations": metrics["escalations"],
            "claims": claims,
        }

    @router.get("/leads/{lead_id}/crm")
    def crm(request: Request, lead_id: uuid.UUID) -> dict[str, Any]:
        scope: SandboxViewer = request.state.sandbox
        with sessions.begin() as db:
            seen_by = _selected(db, scope)
            lead = db.get(Lead, lead_id)
            if seen_by is not None and lead is not None and visible(seen_by, lead):
                return crm_record(db, lead)
        raise HTTPException(404, "not found")

    @router.post("/persona")
    def persona(request: Request, body: Persona) -> dict[str, Any]:
        with sessions.begin() as db:
            row = find_live(db, request.cookies.get(COOKIE), clock, lock="update")
            if row is not None:
                target = db.scalar(
                    select(User.id).where(
                        User.id == body.user_id, User.org_id == row.org_id, User.active
                    )
                )
                if target is not None:
                    row.user_id = target
                    return _status(db, row)
        raise HTTPException(404, "not found")

    @router.delete("", status_code=204)
    def end(request: Request) -> Response:
        with sessions.begin() as db:
            row = find_live(db, request.cookies.get(COOKIE), clock, lock="update")
            if row is not None:
                if not _same_demo(request.headers, row):
                    raise HTTPException(412, STALE_DEMO)
                row.ended_at = clock.now()
        if row is None:
            raise HTTPException(404, "not found")
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
        return response

    def store(token: str | None, slug: str, raw: bytes, headers: Any) -> Accepted:
        with sessions.begin() as db:
            # Intake holds the session row through the count and insert, including across APIs.
            row = find_live(db, token, clock, lock="update")
            if row is not None:
                if not _same_demo(headers, row):
                    raise HTTPException(412, STALE_DEMO)
                source = db.scalar(
                    select(Source).where(Source.org_id == row.org_id, Source.slug == slug)
                )
                if source is not None:
                    return accept_message(
                        db, source, raw, JSON_TYPE, headers, max_messages=MAX_MESSAGES
                    )
        raise HTTPException(404, "not found")

    @router.post("/intake")
    async def intake(request: Request) -> JSONResponse:
        slug = f"{request.state.sandbox.org_id}-{SITE_FORM}"
        if not per_ip.allow(client_ip(request)):
            raise HTTPException(429, "too many requests from this address")
        if request.headers.get("content-type", "").partition(";")[0].strip().lower() != JSON_TYPE:
            raise HTTPException(415, f"this source takes {JSON_TYPE}")
        declared = request.headers.get("content-length", "")
        try:
            if declared.isascii() and declared.isdecimal() and int(declared) > MAX_BYTES:
                raise BodyTooLargeError
            raw = await read_limited(request.stream(), MAX_BYTES)
        except BodyTooLargeError as large:
            raise HTTPException(413, f"the body is over {MAX_BYTES} bytes") from large
        except (ValueError, ClientDisconnect) as invalid:
            raise HTTPException(400, "invalid request body") from invalid
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError) as invalid:
            raise HTTPException(400, "expected a JSON object") from invalid
        if not isinstance(body, dict):
            raise HTTPException(400, "expected a JSON object")
        if not per_source.allow(slug):
            raise HTTPException(429, "too many requests for this source")
        try:
            accepted = await run_in_threadpool(
                store, request.cookies.get(COOKIE), slug, raw, request.headers
            )
        except MessageLimitError as full:
            raise HTTPException(429, "This demo has reached its message limit.") from full
        return JSONResponse(
            {"status": accepted.status, "message_id": str(accepted.message_id)},
            status_code=202 if accepted.status == "received" else 200,
        )

    return router
