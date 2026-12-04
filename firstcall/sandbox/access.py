"""Beta route admission before FastAPI reads request bodies."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import BaseRoute, Match
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from firstcall.core.clock import Clock
from firstcall.db import Lead, NoteSuggestion, Team
from firstcall.db import Message as IntakeMessage
from firstcall.errors import log_failure
from firstcall.sandbox.sessions import COOKIE, find_live

WEB_SHELLS = (
    "/signin",
    "/pool",
    "/pool/{team_id}",
    "/mine",
    "/leads/{lead_id}",
    "/unassigned",
    "/dashboard",
    "/waiting",
    "/tray",
    "/tray/{message_id}",
    "/alerts",
)
LEAD_ACTIONS = (
    "claim",
    "release",
    "return",
    "reassign",
    "move",
    "place",
    "notes",
    "outcome",
    "nurture",
    "resume",
    "reopen",
    "suggestions/{suggestion_id}/confirm",
    "suggestions/{suggestion_id}/dismiss",
)
PUBLIC = {
    ("GET", path)
    for path in (
        "/",
        "/results",
        "/results/",
        "/healthz",
        "/assets/{path:path}",
        "/fonts/{path:path}",
        *WEB_SHELLS,
    )
} | {("POST", "/api/sandbox")}
SANDBOX = (
    {
        ("GET", f"/api{path}")
        for path in (
            "/sandbox",
            "/session",
            "/dashboard",
            "/teams",
            "/teams/{team_id}/members",
            "/leads",
            "/leads/{lead_id}",
            "/escalations",
            "/tray",
            "/tray/{message_id}",
            "/users",
        )
    }
    | {("POST", f"/api/leads/{{lead_id}}/{action}") for action in LEAD_ACTIONS}
    | {
        ("DELETE", "/api/sandbox"),
        ("POST", "/api/sandbox/persona"),
        ("POST", "/api/sandbox/intake"),
        ("GET", "/api/sandbox/messages"),
        ("GET", "/api/sandbox/scorecard"),
        ("GET", "/api/sandbox/leads/{lead_id}/crm"),
        ("PUT", "/api/leads/{lead_id}/profile"),
        ("DELETE", "/api/leads/{lead_id}"),
        ("POST", "/api/tray/{message_id}/rescue"),
    }
)
CLOSED = (
    {
        (method, path)
        for method in ("POST", "OPTIONS")
        for path in ("/intake/{slug}", "/intake/{slug}/{token}")
    }
    | {
        ("GET", path)
        for path in (
            "/api/csrf",
            "/api/inbox",
            "/api/push/key",
            "/inbox",
            "/account",
            "/admin/users",
            "/manifest.webmanifest",
            "/sw.js",
        )
    }
    | {
        ("POST", "/api/session"),
        ("DELETE", "/api/session"),
        ("POST", "/api/leads/{lead_id}/voice"),
        ("POST", "/api/inbox/{email_id}/read"),
        ("POST", "/api/push/subscriptions"),
        ("DELETE", "/api/push/subscriptions"),
        ("POST", "/api/users"),
        ("PATCH", "/api/users/{user_id}"),
        ("PUT", "/api/users/{user_id}/password"),
    }
)
BETA_ROUTES: dict[tuple[str, str], Literal["public", "sandbox", "closed"]] = {
    **dict.fromkeys(PUBLIC, "public"),
    **dict.fromkeys(SANDBOX, "sandbox"),
    **dict.fromkeys(CLOSED, "closed"),
}
log = logging.getLogger("firstcall.sandbox")


@dataclass(frozen=True)
class SandboxViewer:
    org_id: uuid.UUID
    user_id: uuid.UUID


def _matched(routes: Sequence[BaseRoute], scope: Scope) -> tuple[str, dict[str, str]]:
    for route in routes:
        match, child = route.matches(scope)
        if match == Match.FULL:
            return getattr(route, "path", ""), child.get("path_params", {})
    return "", {}


def _scope_viewer(
    sessions: sessionmaker[Any], clock: Clock, token: str | None, ids: dict[str, str]
) -> SandboxViewer | None:
    with sessions.begin() as db:
        row = find_live(db, token, clock)
        if row is None:
            return None
        try:
            keys = {name: uuid.UUID(value) for name, value in ids.items()}
        except ValueError:
            return None
        if (lead := keys.get("lead_id")) and not db.scalar(
            select(Lead.id).where(
                Lead.id == lead, Lead.org_id == row.org_id, Lead.deleted_at.is_(None)
            )
        ):
            return None
        if (suggestion := keys.get("suggestion_id")) and not db.scalar(
            select(NoteSuggestion.id).where(
                NoteSuggestion.id == suggestion,
                NoteSuggestion.lead_id == lead,
                NoteSuggestion.org_id == row.org_id,
            )
        ):
            return None
        if (team := keys.get("team_id")) and not db.scalar(
            select(Team.id).where(Team.id == team, Team.org_id == row.org_id)
        ):
            return None
        if (message := keys.get("message_id")) and not db.scalar(
            select(IntakeMessage.id).where(
                IntakeMessage.id == message, IntakeMessage.org_id == row.org_id
            )
        ):
            return None
        return SandboxViewer(row.org_id, row.user_id)


class BetaAccess:
    def __init__(
        self,
        app: ASGIApp,
        *,
        routes: Sequence[BaseRoute],
        sessions: sessionmaker[Any],
        clock: Clock,
        origin: str,
    ) -> None:
        self.app = app
        self.routes = routes
        self.sessions = sessions
        self.clock = clock
        self.origin = origin

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def no_store(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        async def refuse(status: int, detail: str) -> None:
            await JSONResponse({"detail": detail}, status_code=status)(scope, receive, no_store)

        template, ids = _matched(self.routes, scope)
        method = scope["method"]
        access = BETA_ROUTES.get((method, template))
        if access is None or access == "closed":
            await refuse(404, "not found")
            return
        request = Request(scope)
        if method != "GET" and request.headers.getlist("origin") != [self.origin]:
            await refuse(403, "request origin must match the demo")
            return
        try:
            if access == "sandbox":
                if (
                    template == "/api/leads"
                    and (team_id := request.query_params.get("team_id")) is not None
                ):
                    ids = {**ids, "team_id": team_id}
                viewer = await run_in_threadpool(
                    _scope_viewer,
                    self.sessions,
                    self.clock,
                    request.cookies.get(COOKIE),
                    ids,
                )
                if viewer is None:
                    await refuse(404, "not found")
                    return
                request.state.sandbox = viewer
            await self.app(scope, receive, no_store)
        except SQLAlchemyError as error:
            if started:
                raise
            log_failure(log, error, "sandbox request failed")
            await refuse(503, "The demo is busy. Try again shortly.")
