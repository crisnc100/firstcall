"""The beta browser confirms its secure cookie before showing a company's board."""

from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Browser, Route, expect
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.api import create_app
from firstcall.db import Lead, SandboxSession
from firstcall.pipeline.jobs import run_one
from firstcall.sandbox.sessions import COOKIE
from firstcall.settings import Settings
from tests.conftest import FakeClock
from tests.test_front_page import _free_port
from tests.test_front_page import browser as browser


@pytest.fixture
def beta_url(
    sessions: sessionmaker[Session],
    clock: FakeClock,
    tmp_path: Path,
) -> Iterator[str]:
    port = _free_port()
    base = f"https://127.0.0.1:{port}"
    key = tmp_path / "key.pem"
    cert = tmp_path / "cert.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
        timeout=15,
    )
    clock.current = datetime.now(UTC)
    app = create_app(Settings(env="beta", base_url=base, trust_proxy=True), sessions, clock)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="warning",
            access_log=False,
            ssl_keyfile=str(key),
            ssl_certfile=str(cert),
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < deadline, "the beta server did not start"
            time.sleep(0.05)
        yield base
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_browser_starts_switches_clears_and_deletes_a_private_demo(
    browser: Browser,
    beta_url: str,
    sessions: sessionmaker[Session],
    clock: FakeClock,
) -> None:
    context = browser.new_context(
        base_url=beta_url, ignore_https_errors=True, viewport={"width": 390, "height": 844}
    )
    other = browser.new_context(base_url=beta_url, ignore_https_errors=True)
    try:
        page = context.new_page()
        page.clock.install()
        page.goto("/")
        page.get_by_role("link", name="Try the demo").click()
        expect(page).to_have_url(f"{beta_url}/signin")
        with sessions() as db:
            assert db.scalar(select(SandboxSession.org_id)) is None
        page.get_by_role("button", name="Try the demo").click()
        expect(page).to_have_url(f"{beta_url}/pool")
        expect(page.get_by_role("button", name="North Salesperson")).to_be_visible()
        cookie = next(cookie for cookie in context.cookies() if cookie.get("name") == COOKIE)
        assert (
            cookie.get("secure"),
            cookie.get("httpOnly"),
            cookie.get("sameSite"),
            cookie.get("path"),
        ) == (
            True,
            True,
            "Strict",
            "/",
        )

        reply = context.request.post(
            "/api/sandbox/intake",
            headers={"Origin": beta_url},
            data={
                "name": "Buyer Alpha",
                "email": "alpha@buyers.example",
                "listing": "Cedar Point Lofts",
            },
        )
        assert reply.status == 202, reply.text()
        assert run_one(sessions, clock, 60, 5)
        with sessions() as db:
            lead = db.scalars(select(Lead.id)).one()
        assert context.request.post(f"/api/leads/{lead}/claim", headers={"Origin": beta_url}).ok
        assert context.request.post(
            f"/api/leads/{lead}/notes", headers={"Origin": beta_url}, data={"text": "Call Friday"}
        ).ok
        page.goto(f"/leads/{lead}")
        expect(page.get_by_role("heading", name="Buyer Alpha")).to_be_visible()

        pending = []
        page.route(f"**/api/leads/{lead}", lambda route: pending.append(route))
        with page.expect_request(f"**/api/leads/{lead}"):
            page.clock.fast_forward(15_000)
        page.get_by_role("button", name="North Salesperson").click()
        assert pending
        page.get_by_role("combobox", name="Act as").select_option(label="South Salesperson")
        expect(page).to_have_url(f"{beta_url}/pool")
        expect(page.get_by_role("button", name="South Salesperson")).to_be_visible()
        expect(page.get_by_text("Buyer Alpha")).to_have_count(0)

        newcomer = other.new_page()
        newcomer.goto(f"/leads/{lead}")
        expect(newcomer).to_have_url(f"{beta_url}/signin")
        newcomer.get_by_role("button", name="Try the demo").click()
        expect(newcomer.get_by_role("button", name="North Salesperson")).to_be_visible()
        assert other.request.get(f"/api/leads/{lead}").status == 404

        page.get_by_role("button", name="South Salesperson").click()
        page.get_by_role("combobox", name="Act as").select_option(label="Admin")
        expect(page.get_by_role("heading", name="Unassigned", exact=True)).to_be_visible()
        page.get_by_role("button", name="Admin").click()
        page.get_by_role("button", name="Delete now").click()
        expect(page).to_have_url(f"{beta_url}/signin")
        assert not any(cookie.get("name") == COOKIE for cookie in context.cookies())
        assert (
            context.request.get(
                "/api/sandbox", headers={"Cookie": f"{COOKIE}={cookie.get('value')}"}
            ).status
            == 404
        )

        clock.advance(hours=24)
        newcomer.reload()
        expect(newcomer).to_have_url(f"{beta_url}/signin")
        assert other.request.get("/api/sandbox").status == 404
    finally:
        other.close()
        context.close()


def test_browser_recovers_when_persona_switch_response_is_lost(
    browser: Browser, beta_url: str
) -> None:
    context = browser.new_context(base_url=beta_url, ignore_https_errors=True)
    try:
        page = context.new_page()
        page.goto("/signin")
        page.get_by_role("button", name="Try the demo").click()
        old = page.get_by_role("button", name="North Salesperson")
        old.click()

        def lose_reply(route: Route) -> None:
            assert route.fetch().ok
            route.abort()

        page.route("**/api/sandbox/persona", lose_reply)
        page.get_by_role("combobox", name="Act as").select_option(label="North Team lead")
        expect(page.get_by_role("button", name="North Team lead")).to_be_visible()
        expect(old).to_have_count(0)
    finally:
        context.close()


def test_browser_refreshes_its_viewer_on_existing_board_404_check(
    browser: Browser,
    beta_url: str,
) -> None:
    context = browser.new_context(base_url=beta_url, ignore_https_errors=True)
    try:
        stale, switching = context.new_page(), context.new_page()
        stale.goto("/signin")
        stale.get_by_role("button", name="Try the demo").click()
        expect(stale.get_by_role("button", name="North Salesperson")).to_be_visible()
        switching.goto("/pool")
        switching.get_by_role("button", name="North Salesperson").click()
        switching.get_by_role("combobox", name="Act as").select_option(label="North Team lead")
        expect(switching.get_by_role("button", name="North Team lead")).to_be_visible()

        stale.evaluate("""() => {
            history.pushState(null, "", "/leads/00000000-0000-0000-0000-000000000000");
            window.dispatchEvent(new PopStateEvent("popstate"));
        }""")
        expect(stale.get_by_role("button", name="North Team lead")).to_be_visible()
    finally:
        context.close()
