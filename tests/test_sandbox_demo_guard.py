"""A tab left open on a replaced demo cannot delete the new demo or send into it."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import Browser, expect
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.db import Message, SandboxSession
from firstcall.sandbox.routes import DEMO_HEADER, STALE_DEMO
from firstcall.sandbox.sessions import COOKIE
from tests.conftest import FakeClock
from tests.model_fakes import FakeTransport
from tests.test_front_page import browser as browser
from tests.test_sandbox_api import WRITE, client, org_of, start
from tests.test_sandbox_api import app as app
from tests.test_sandbox_industries import cards, start_as
from tests.test_sandbox_page import beta_url as beta_url
from tests.test_sandbox_tryit import JSON_BODY, drain, live_reader

REFUSED = (412, {"detail": STALE_DEMO})


def replaced(browser: TestClient, clock: FakeClock) -> tuple[dict[str, Any], dict[str, Any]]:
    """A demo, then a new one in the same browser. The clock moves between them, as it would
    for a visitor, so the two do not share an expiry."""
    old = start(browser)
    assert browser.delete("/api/sandbox", headers=WRITE).status_code == 204
    clock.advance(minutes=1)
    return old, start_as(browser, "saas")


def messages(sessions: sessionmaker[Session], org: Any) -> int:
    with sessions() as db:
        return db.scalar(select(func.count()).where(Message.org_id == org)) or 0


def test_a_stale_tab_cannot_delete_the_demo_that_replaced_its_own(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    beta = client(app)
    old, new = replaced(beta, clock)
    assert old["expires_at"] != new["expires_at"]
    token = beta.cookies[COOKIE]

    refused = beta.delete("/api/sandbox", headers={**WRITE, DEMO_HEADER: old["expires_at"]})
    assert (refused.status_code, refused.json()) == REFUSED
    assert "set-cookie" not in refused.headers
    assert beta.cookies[COOKIE] == token
    with sessions() as db:
        assert db.get_one(SandboxSession, org_of(sessions, new)).ended_at is None
    assert beta.get("/api/sandbox").json()["industry"] == "saas"

    ended = beta.delete("/api/sandbox", headers={**WRITE, DEMO_HEADER: new["expires_at"]})
    assert ended.status_code == 204
    with sessions() as db:
        assert db.get_one(SandboxSession, org_of(sessions, new)).ended_at is not None


def test_a_stale_tab_cannot_send_into_the_demo_that_replaced_its_own(
    app: FastAPI, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    beta = client(app)
    old, new = replaced(beta, clock)
    org = org_of(sessions, new)
    # A Home card sent into the Software demo would miss its recording and be read live.
    body = cards("home", "samples")[0]["body"].encode()

    refused = beta.post(
        "/api/sandbox/intake", content=body, headers={**JSON_BODY, DEMO_HEADER: old["expires_at"]}
    )
    assert (refused.status_code, refused.json()) == REFUSED
    transport = FakeTransport()
    drain(sessions, clock, live_reader(sessions, clock, transport))
    assert messages(sessions, org) == 0
    assert transport.requests == []
    with sessions() as db:
        assert db.get_one(SandboxSession, org).paid_reads == 0

    own = cards("saas", "samples")[0]["body"].encode()
    sent = beta.post(
        "/api/sandbox/intake", content=own, headers={**JSON_BODY, DEMO_HEADER: new["expires_at"]}
    )
    assert sent.status_code == 202
    assert messages(sessions, org) == 1


def test_stale_tabs_reload_onto_the_new_demo_instead_of_sending_or_deleting(
    browser: Browser, beta_url: str, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    context = browser.new_context(base_url=beta_url, ignore_https_errors=True)
    try:
        sender, deleter, switching = context.new_page(), context.new_page(), context.new_page()
        sender.goto("/signin")
        sender.get_by_role("button", name="Try the demo").click()
        expect(sender.get_by_role("button", name="North Salesperson")).to_be_visible()
        deleter.goto("/pool")
        expect(deleter.get_by_role("button", name="North Salesperson")).to_be_visible()

        clock.advance(minutes=1)
        switching.goto("/pool")
        panel = switching.get_by_role("complementary", name="Try it")
        panel.get_by_role("button", name="Switch business").click()
        panel.get_by_role("group", name="Your business").get_by_role(
            "radio", name="Software (SaaS)"
        ).check()
        panel.get_by_role("button", name="Start over as Software (SaaS)").click()
        expect(switching.get_by_role("button", name="Small Business Salesperson")).to_be_visible()
        with sessions() as db:
            [new] = db.scalars(select(SandboxSession).where(SandboxSession.ended_at.is_(None)))
            org = new.org_id

        # The sender still shows the Home demo; its sample is refused and it reloads.
        sender.get_by_role("complementary", name="Try it").get_by_role(
            "button", name="Send a sample lead"
        ).click()
        expect(sender.get_by_role("button", name="Small Business Salesperson")).to_be_visible()
        assert messages(sessions, org) == 0

        # The deleter's own switch would delete the Software demo; it is refused and reloads.
        stale = deleter.get_by_role("complementary", name="Try it")
        stale.get_by_role("button", name="Switch business").click()
        stale.get_by_role("group", name="Your business").get_by_role(
            "radio", name="Software (SaaS)"
        ).check()
        stale.get_by_role("button", name="Start over as Software (SaaS)").click()
        expect(deleter.get_by_role("button", name="Small Business Salesperson")).to_be_visible()
        expect(
            deleter.get_by_role("complementary", name="Try it").get_by_text(
                "Business: Software (SaaS)"
            )
        ).to_be_visible()
        with sessions() as db:
            assert db.get_one(SandboxSession, org).ended_at is None
            live = db.scalars(select(SandboxSession).where(SandboxSession.ended_at.is_(None)))
            assert [row.org_id for row in live] == [org]
    finally:
        context.close()
