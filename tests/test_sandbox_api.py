"""Beta access before body reads, cookie isolation, and bounded intake."""

from __future__ import annotations

import base64
import hashlib
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from starlette.routing import Route
from starlette.types import Message as ASGIMessage

from firstcall import api
from firstcall.board import accounts, leads
from firstcall.core.escalation import DEMO_MINUTES
from firstcall.core.hours import WEEKDAYS
from firstcall.corpus.world import load_world
from firstcall.db import (
    Agent,
    Job,
    Lead,
    LeadProfile,
    Message,
    Note,
    NoteSuggestion,
    Org,
    SandboxSession,
    Source,
    Team,
    User,
)
from firstcall.pipeline.jobs import run_one
from firstcall.sandbox import routes
from firstcall.sandbox import sessions as sandbox_sessions
from firstcall.sandbox.access import BETA_ROUTES, CLOSED, PUBLIC, SANDBOX
from firstcall.sandbox.sessions import COOKIE, LIFETIME
from firstcall.seed import seed, set_secret
from firstcall.settings import Settings
from tests.conftest import FakeClock

ORIGIN = "https://demo.example"
WRITE = {"Origin": ORIGIN}
MISSING = uuid.UUID(int=0)
NOT_FOUND = {"detail": "not found"}


def settings(**kwargs: Any) -> Settings:
    return Settings(env="beta", base_url=ORIGIN, trust_proxy=True, **kwargs)


def client(app: FastAPI) -> TestClient:
    return TestClient(app, base_url=ORIGIN)


@pytest.fixture
def app(sessions: sessionmaker[Session], clock: FakeClock) -> FastAPI:
    return api.create_app(settings(), sessions, clock)


def start(browser: TestClient, **headers: str) -> dict[str, Any]:
    response = browser.post("/api/sandbox", headers={**WRITE, **headers})
    assert response.status_code == 201, response.text
    return response.json()


def switch(browser: TestClient, cast: dict[str, Any], name: str) -> dict[str, Any]:
    person = next(person for person in cast["cast"] if person["name"] == name)
    response = browser.post("/api/sandbox/persona", headers=WRITE, json={"user_id": person["id"]})
    assert response.status_code == 200, response.text
    return person


def org_of(sessions: sessionmaker[Session], cast: dict[str, Any]) -> uuid.UUID:
    with sessions() as db:
        return db.get_one(User, uuid.UUID(cast["viewer"]["id"])).org_id


def send_form(browser: TestClient, name: str) -> uuid.UUID:
    accepted = browser.post(
        "/api/sandbox/intake",
        headers=WRITE,
        json={
            "name": name,
            "email": f"{name.lower().replace(' ', '.')}@buyers.example",
            "listing": "Cedar Point Lofts",
            "message": "Can I tour next week?",
        },
    )
    assert accepted.status_code == 202, accepted.text
    return uuid.UUID(accepted.json()["message_id"])


def test_route_table_matches_registered_routes_and_refuses_closed_routes() -> None:
    app = api.create_app(settings())
    registered = set()
    for route in app.routes:
        assert isinstance(route, Route)
        registered.update((method, route.path) for method in route.methods or ())
    assert registered == set(BETA_ROUTES) - {
        ("GET", path)
        for path in ("/inbox", "/account", "/admin/users", "/manifest.webmanifest", "/sw.js")
    }
    assert len(BETA_ROUTES) == len(PUBLIC) + len(SANDBOX) + len(CLOSED)
    app.get("/api/unlisted")(lambda: pytest.fail("unlisted handler ran"))
    beta = client(app)
    for method, template in CLOSED | SANDBOX:
        path = re.sub(r"\{[^}]+\}", str(MISSING), template)
        reply = beta.request(method, path, headers=WRITE)
        assert (reply.status_code, reply.json()) == (404, NOT_FOUND), (method, template)
        assert reply.headers["Cache-Control"] == "no-store"
    for method, path in (
        ("POST", "/pool"),
        ("HEAD", "/healthz"),
        ("GET", "/api/unlisted"),
        ("GET", "/extra"),
        ("POST", "/api/sandbox/"),
    ):
        reply = beta.request(method, path)
        assert reply.status_code == 404
        if method != "HEAD":
            assert reply.json() == NOT_FOUND


def test_public_beta_shells_and_confined_assets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("index.html", "results.html", "app.html"):
        (tmp_path / name).write_text(f'<html lang="en">{name}</html>')
    (tmp_path / "assets").mkdir()
    (tmp_path / "fonts").mkdir()
    (tmp_path / "assets" / "test.css").write_text("asset file")
    (tmp_path / "fonts" / "test.woff2").write_text("font file")
    (tmp_path / "assets" / "outside").symlink_to(tmp_path / "app.html")
    monkeypatch.setattr(api, "WEB_DIST", tmp_path)
    beta = client(api.create_app(settings()))
    for method, template in PUBLIC - {("POST", "/api/sandbox")}:
        path = re.sub(r"\{[^}]+\}", str(MISSING), template)
        if template.startswith("/assets"):
            path = "/assets/test.css"
        if template.startswith("/fonts"):
            path = "/fonts/test.woff2"
        reply = beta.request(method, path)
        assert reply.status_code == 200, template
        assert reply.headers["Cache-Control"] == "no-store"
        if path == "/" or "app.html" in reply.text:
            assert "data-beta" in reply.text
    assert beta.get("/assets/outside").json() == NOT_FOUND
    assert beta.get("/assets/missing.css").json() == NOT_FOUND


async def request_without_body_read(
    app: FastAPI, method: str, path: str, headers: dict[str, str]
) -> int:
    status = 0

    async def receive() -> dict[str, Any]:
        pytest.fail("request body was read before access was checked")

    async def send(event: ASGIMessage) -> None:
        nonlocal status
        if event["type"] == "http.response.start":
            status = event["status"]

    await app(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "method": method,
            "path": path,
            "root_path": "",
            "query_string": b"",
            "scheme": "https",
            "headers": [(name.lower().encode(), value.encode()) for name, value in headers.items()],
        },
        receive,
        send,
    )
    return status


@pytest.mark.anyio
async def test_beta_refusals_happen_before_lookup_or_body() -> None:
    class NoDatabase(sessionmaker[Session]):
        def __call__(self, **kwargs: Any) -> Session:
            pytest.fail("a closed or cross-origin route touched the database")

    beta = api.create_app(settings(), sessions=NoDatabase())
    for method in ("POST", "OPTIONS"):
        for path in ("/intake/site-form", "/intake/site-form/example"):
            assert await request_without_body_read(beta, method, path, WRITE) == 404
    for path in ("/api/sandbox", "/api/sandbox/intake", f"/api/leads/{MISSING}/notes"):
        assert await request_without_body_read(beta, "POST", path, {"origin": "null"}) == 403


def test_https_and_exact_origin(app: FastAPI) -> None:
    with pytest.raises(ValueError, match="FIRSTCALL_BASE_URL"):
        Settings(env="beta", base_url="http://demo.example")
    beta = client(app)
    for headers in ({}, {"Origin": ORIGIN + "/"}, {"Origin": "https://other.example"}):
        assert beta.post("/api/sandbox", headers=headers).status_code == 403
    assert (
        beta.post("/api/sandbox", headers=[("Origin", ORIGIN), ("Origin", ORIGIN)]).status_code
        == 403
    )


def test_start_reuse_rollback_delete_and_expiry(
    app: FastAPI,
    sessions: sessionmaker[Session],
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    beta = client(app)
    assert beta.get("/api/sandbox").json() == NOT_FOUND
    with sessions() as db:
        assert db.scalar(select(Org.id)) is None

    with monkeypatch.context() as patch:
        original = sandbox_sessions.seed_company

        def broken(db: Session, org: Org, world: Any, *, sandbox: bool) -> None:
            original(db, org, world, sandbox=sandbox)
            raise IntegrityError("seed failed", {}, RuntimeError())

        patch.setattr(sandbox_sessions, "seed_company", broken)
        refused = beta.post("/api/sandbox", headers=WRITE)
        assert refused.status_code == 503
        assert "set-cookie" not in refused.headers
    with sessions() as db:
        assert db.scalar(select(Org.id)) is None
        assert db.scalar(select(Team.id)) is None

    new = beta.post("/api/sandbox", headers=WRITE)
    assert new.status_code == 201, new.text
    token = beta.cookies[COOKIE]
    cookie = new.headers["set-cookie"]
    assert all(
        part in cookie
        for part in ("HttpOnly", "Secure", "SameSite=strict", "Path=/", "Max-Age=86400")
    )
    assert "Domain=" not in cookie
    assert len(base64.urlsafe_b64decode(token + "=")) == 32
    status = new.json()
    assert status["viewer"]["name"] == "North Salesperson"
    assert len(status["cast"]) == 11
    assert datetime.fromisoformat(status["expires_at"]) == clock.now() + LIFETIME
    org = org_of(sessions, status)
    with sessions() as db:
        stored = db.get_one(SandboxSession, org)
        assert stored.token_hash == hashlib.sha256(token.encode()).hexdigest()
        assert db.scalar(select(Lead.id)) is None

    clock.advance(minutes=5)
    reused = beta.post("/api/sandbox", headers=WRITE)
    assert reused.status_code == 200
    assert reused.json() == status
    assert "set-cookie" not in reused.headers
    assert (
        client(app).get("/api/sandbox", headers={"Authorization": f"Bearer {token}"}).json()
        == NOT_FOUND
    )

    clear_cookie = routes.Response.delete_cookie

    def check_end(response: routes.Response, *args: Any, **kwargs: Any) -> None:
        with sessions() as db:
            assert db.get_one(SandboxSession, org).ended_at == clock.now()
        clear_cookie(response, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(routes.Response, "delete_cookie", check_end)
        clear = beta.delete("/api/sandbox", headers=WRITE)
    assert clear.status_code == 204
    assert "Max-Age=0" in clear.headers["set-cookie"]
    stale = client(app)
    stale.cookies.set(COOKIE, token)
    assert stale.get("/api/session").json() == NOT_FOUND
    next_demo = start(stale)
    assert next_demo["viewer"]["id"] != status["viewer"]["id"]
    clock.advance(hours=24)
    assert stale.get("/api/sandbox").json() == NOT_FOUND
    with sessions() as db:
        assert db.get_one(SandboxSession, org_of(sessions, next_demo)).ended_at == clock.now()
    assert start(stale)["viewer"]["id"] != next_demo["viewer"]["id"]


def test_creation_limits_and_atomic_live_capacity(
    sessions: sessionmaker[Session], clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_time = [0.0]
    beta = api.create_app(settings(), sessions, clock, monotonic=lambda: fake_time[0])
    for _ in range(10):
        start(client(beta))
    assert client(beta).post("/api/sandbox", headers=WRITE).status_code == 429
    fake_time[0] += 3600
    start(client(beta))
    assert sandbox_sessions.MAX_LIVE == 300
    monkeypatch.setattr(sandbox_sessions, "MAX_LIVE", 12)
    other = api.create_app(settings(), sessions, clock)
    with ThreadPoolExecutor(2) as pool:
        statuses = list(
            pool.map(
                lambda app: client(app).post("/api/sandbox", headers=WRITE).status_code,
                (beta, other),
            )
        )
    assert sorted(statuses) == [201, 503]
    clock.advance(hours=24)
    start(client(other))


def test_sandbox_seed_and_local_source_boundaries(
    app: FastAPI,
    sessions: sessionmaker[Session],
    clock: FakeClock,
) -> None:
    local_org = seed(sessions)
    beta = client(app)
    cast = start(beta)
    org = org_of(sessions, cast)
    with sessions.begin() as db:
        assert db.get_one(Org, org).name == db.get_one(Org, local_org).name
        teams = list(db.scalars(select(Team).where(Team.org_id == org)))
        source = db.scalar(select(Source).where(Source.slug == f"{org}-site-form"))
        assert source is not None
        source.allowed_origins = [ORIGIN]
        sandbox_user = db.get_one(User, uuid.UUID(cast["viewer"]["id"]))
        same_email = accounts.create_user(db, local_org, sandbox_user.email, "Local user")
        accounts.set_password(db, same_email, "local-test-password")
        assert accounts.verify(db, sandbox_user.email, "local-test-password") == same_email
        assert sandbox_user.password_hash is None
        assert {t.slug: t.items for t in teams} == {
            t["slug"]: t["items"] for t in load_world().teams
        }
        for team in teams:
            assert team.business_hours == {
                "days": list(WEEKDAYS),
                "open": "00:00",
                "close": "23:59:59.999999",
            }
            assert all(team.escalation[key] == value for key, value in DEMO_MINUTES.items())
        assert db.scalar(select(func.count()).select_from(Agent).where(Agent.org_id == org)) == len(
            load_world().agents
        )
        for copy in db.scalars(select(Source).where(Source.org_id == org)):
            assert copy.slug.startswith(f"{org}-")
            assert not any(
                (copy.token_hash, copy.basic_user, copy.basic_password_hash, copy.hmac_secret_env)
            )
            if copy is not source:
                assert copy.allowed_origins == []
    with pytest.raises(LookupError):
        set_secret(sessions, f"{org}-site-form")
    local = client(api.create_app(Settings(ip_rate_per_minute=1), sessions, clock))
    path = f"/intake/{org}-site-form"
    assert local.options(path, headers=WRITE).headers.get("Access-Control-Allow-Origin") is None
    assert local.post(path, headers=WRITE).headers.get("Access-Control-Allow-Origin") is None
    local = client(api.create_app(Settings(), sessions, clock))
    assert local.post(path).json() == {"detail": "unknown source"}


def test_foreign_ids_match_missing_and_viewer_changes_permissions(
    app: FastAPI,
    sessions: sessionmaker[Session],
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a, b = client(app), client(app)
    cast_a, cast_b = start(a), start(b)
    org_a, org_b = org_of(sessions, cast_a), org_of(sessions, cast_b)
    ma, mb = send_form(a, "Buyer Alpha"), send_form(b, "Buyer Beta")
    for _ in range(2):
        assert run_one(sessions, clock, 60, 5)
    with sessions.begin() as db:
        lead_a, lead_b = (db.get_one(Message, key).lead_id for key in (ma, mb))
        team_a, team_b = (db.get_one(Lead, lead).team_id for lead in (lead_a, lead_b))
        note = Note(
            org_id=org_a,
            lead_id=lead_a,
            text="Call",
            created_at=clock.now(),
            author_id=uuid.UUID(cast_a["viewer"]["id"]),
        )
        db.add(note)
        db.flush()
        suggestion = NoteSuggestion(
            org_id=org_a,
            lead_id=lead_a,
            note_id=note.id,
            kind="call",
            quote="Call",
            created_at=clock.now(),
        )
        db.add(suggestion)
        db.flush()
        suggestion_id = suggestion.id
    assert b.get(f"/api/leads?view=pool&team_id={team_b}").json()[0]["name"] == "Buyer Beta"
    assert b.get("/api/dashboard").status_code == 403
    lead_b_person = switch(b, cast_b, "North Team lead")
    assert b.get("/api/session").json()["user"]["id"] == lead_b_person["id"]
    assert b.get("/api/dashboard").status_code == 200
    switch(b, cast_b, "Admin")
    assert b.get("/api/users").status_code == 200
    assert {u["id"] for u in b.get("/api/users").json()} == {u["id"] for u in cast_b["cast"]}

    def unexpected(*_args: Any) -> None:
        pytest.fail("a foreign target reached a mutation")

    monkeypatch.setattr(leads, "reassign", unexpected)
    monkeypatch.setattr(leads, "move_team", unexpected)
    monkeypatch.setattr(leads, "place", unexpected)
    for other in (True, False):
        lead = lead_a if other else MISSING
        message = ma if other else MISSING
        team = team_a if other else MISSING
        user = cast_a["viewer"]["id"] if other else str(MISSING)
        suggestion = suggestion_id if other else MISSING
        for method, path, body in (
            ("GET", f"/api/leads/{lead}", None),
            ("DELETE", f"/api/leads/{lead}", None),
            ("POST", f"/api/leads/{lead}/notes", {}),
            ("GET", f"/api/tray/{message}", None),
            ("POST", f"/api/tray/{message}/rescue", None),
            ("GET", f"/api/teams/{team}/members", None),
            ("GET", f"/api/leads?view=mine&team_id={team}", None),
            ("POST", f"/api/leads/{lead_b}/move", {"team_id": str(team)}),
            ("POST", f"/api/leads/{lead_b}/place", {"team_id": str(team)}),
            ("POST", f"/api/leads/{lead_b}/reassign", {"user_id": user}),
            ("POST", f"/api/leads/{lead_b}/suggestions/{suggestion}/confirm", None),
            ("POST", "/api/sandbox/persona", {"user_id": user}),
        ):
            response = b.request(method, path, headers=WRITE, json=body)
            assert (response.status_code, response.json()) == (404, NOT_FOUND), path
    with sessions() as db:
        assert db.get_one(Lead, lead_a).deleted_at is None
        assert db.get_one(Message, ma).org_id == org_a
        assert db.get_one(Message, mb).org_id == org_b
        assert db.get_one(NoteSuggestion, suggestion_id).state == "open"
    assert a.post(f"/api/leads/{lead_a}/claim", headers=WRITE).status_code == 200


@pytest.mark.anyio
async def test_foreign_lead_refused_before_body(
    app: FastAPI,
    sessions: sessionmaker[Session],
    clock: FakeClock,
) -> None:
    a, b = client(app), client(app)
    start(a)
    start(b)
    message = send_form(a, "Buyer Alpha")
    assert run_one(sessions, clock, 60, 5)
    with sessions() as db:
        lead = db.get_one(Message, message).lead_id
    headers = {
        **WRITE,
        "cookie": f"{COOKIE}={b.cookies[COOKIE]}",
        "content-type": "application/json",
    }
    assert await request_without_body_read(app, "POST", f"/api/leads/{lead}/notes", headers) == 404


def test_database_rejects_a_foreign_selected_user(
    app: FastAPI,
    sessions: sessionmaker[Session],
) -> None:
    a, b = start(client(app)), start(client(app))
    org = org_of(sessions, a)
    with pytest.raises(IntegrityError, match="sandbox_user_in_org"), sessions.begin() as db:
        db.get_one(SandboxSession, org).user_id = uuid.UUID(b["viewer"]["id"])


def test_intake_caps_stream_and_deduplicates_at_atomic_message_limit(
    app: FastAPI,
    sessions: sessionmaker[Session],
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    beta = client(app)
    cast = start(beta)
    org = org_of(sessions, cast)
    assert routes.MAX_MESSAGES == 200
    assert routes.MAX_BYTES == 8192
    monkeypatch.setattr(routes, "MAX_MESSAGES", 2)
    path = "/api/sandbox/intake"
    content_type = {**WRITE, "Content-Type": "application/json"}
    assert beta.post(path, headers=content_type, content=b'{"bad":').status_code == 400
    assert beta.post(path, headers=content_type, content=b"x" * 8193).status_code == 413
    assert (
        beta.post(path, headers=content_type, content=iter([b"x" * 5000, b"x" * 4000])).status_code
        == 413
    )
    exact = b'{"website":"trap"}'.ljust(routes.MAX_BYTES, b" ")
    first = beta.post(path, headers=content_type, content=exact)
    assert first.status_code == 202, first.text

    other = client(api.create_app(settings(), sessions, clock))
    other.cookies.set(COOKIE, beta.cookies[COOKIE])
    with ThreadPoolExecutor(2) as pool:
        codes = list(
            pool.map(
                lambda work: work[0].post(path, headers=WRITE, json={"name": work[1]}).status_code,
                [(beta, "A"), (other, "B")],
            )
        )
    assert sorted(codes) == [202, 429]
    repeat = beta.post(path, headers=content_type, content=exact)
    assert repeat.status_code == 200
    assert repeat.json()["message_id"] == first.json()["message_id"]
    with sessions() as db:
        assert (
            db.scalar(select(func.count()).select_from(Message).where(Message.org_id == org)) == 2
        )
        assert db.scalar(select(func.count()).select_from(Job).where(Job.org_id == org)) == 2
        assert db.get_one(Message, uuid.UUID(first.json()["message_id"])).raw == exact


@pytest.mark.anyio
@pytest.mark.parametrize("change", ["delete", "switch", "expire"])
async def test_profile_rechecks_session_after_body_wait(
    app: FastAPI,
    sessions: sessionmaker[Session],
    clock: FakeClock,
    change: str,
) -> None:
    beta = client(app)
    cast = start(beta)
    message = send_form(beta, "Buyer Alpha")
    assert run_one(sessions, clock, 60, 5)
    with sessions() as db:
        lead = db.get_one(Message, message).lead_id
    path = f"/api/leads/{lead}/profile"
    assert beta.post(f"/api/leads/{lead}/claim", headers=WRITE).status_code == 200

    async def body():
        if change == "delete":
            assert beta.delete("/api/sandbox", headers=WRITE).status_code == 204
        elif change == "switch":
            switch(beta, cast, "South Salesperson")
        else:
            clock.advance(hours=24)
        yield b'{"need":"A garage"}'

    headers = {
        **WRITE,
        "Cookie": f"{COOKIE}={beta.cookies[COOKIE]}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN
    ) as delayed:
        reply = await delayed.put(path, headers=headers, content=body())
    assert (reply.status_code, reply.json()) == (404, NOT_FOUND)
    with sessions() as db:
        assert db.scalar(select(LeadProfile.id).where(LeadProfile.lead_id == lead)) is None


def test_board_session_lock_allows_paid_admission(
    app: FastAPI,
    sessions: sessionmaker[Session],
    clock: FakeClock,
) -> None:
    beta = client(app)
    org = org_of(sessions, start(beta))
    with sessions.begin() as board:
        assert sandbox_sessions.find_live(board, beta.cookies[COOKIE], clock, lock="key_share")
        with sessions.begin() as paid:
            paid.execute(text("SET LOCAL lock_timeout = '100ms'"))
            assert sandbox_sessions.reserve_paid_read(paid, org)
    with sessions() as db:
        assert db.get_one(SandboxSession, org).paid_reads == 1
