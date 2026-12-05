"""A Rush hour run whose demo is replaced underneath it sends nothing into the new demo, even
while the page is still on its way to the new one."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

from playwright.sync_api import Browser, expect
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.db import SandboxSession
from tests.conftest import FakeClock
from tests.model_fakes import FakeTransport
from tests.test_front_page import browser as browser
from tests.test_sandbox_demo_guard import messages
from tests.test_sandbox_page import beta_url as beta_url
from tests.test_sandbox_rush_hour_page import SPREAD_MS, tick
from tests.test_sandbox_tryit import drain, live_reader


def test_a_run_started_in_a_replaced_demo_sends_nothing_into_the_new_one(
    browser: Browser, beta_url: str, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    context = browser.new_context(base_url=beta_url, ignore_https_errors=True)
    try:
        page, other = context.new_page(), context.new_page()
        page.clock.install()
        page.goto("/signin")
        page.get_by_role("button", name="Try the demo").click()
        expect(page.get_by_role("button", name="North Salesperson")).to_be_visible()
        panel = page.get_by_role("complementary", name="Try it")
        panel.get_by_role("button", name="Rush hour", exact=True).click()
        rush = panel.get_by_role("region", name="Rush hour")
        tick(rush, "Danielle Lynch", "Luke Kent")
        # Time stands still, so the run's sends wait until the demo has been replaced.
        now = datetime.fromtimestamp(page.evaluate("Date.now()") / 1000, UTC)
        page.clock.pause_at(now + timedelta(seconds=1))
        rush.get_by_role("button", name="Start rush hour").click()
        expect(rush.get_by_role("status")).to_have_text("Arriving: 0 of 2 so far.")

        clock.advance(minutes=1)
        other.goto("/pool")
        switcher = other.get_by_role("complementary", name="Try it")
        switcher.get_by_role("button", name="Switch business").click()
        switcher.get_by_role("group", name="Your business").get_by_role(
            "radio", name="Software (SaaS)"
        ).check()
        switcher.get_by_role("button", name="Start over as Software (SaaS)").click()
        expect(other.get_by_role("button", name="Small Business Salesperson")).to_be_visible()
        with sessions() as db:
            org = db.scalars(
                select(SandboxSession.org_id).where(SandboxSession.ended_at.is_(None))
            ).one()

        # A board read that misses makes the page load the new demo and leave for its pool.
        # The page refuses to leave, so the old page and its run's timers stay alive after the
        # new demo is loaded, as during a slow navigation.
        page.evaluate("""() => window.addEventListener("beforeunload", (event) => {
            event.preventDefault();
            event.returnValue = "";
        })""")
        with page.expect_event("dialog") as leaving:
            page.evaluate("""() => {
                history.pushState(null, "", "/leads/00000000-0000-0000-0000-000000000000");
                window.dispatchEvent(new PopStateEvent("popstate"));
            }""")
        leaving.value.dismiss()
        page.clock.run_for(SPREAD_MS)
        # The server stores a send whether or not the page still listens, so a short wait
        # here is enough for any that went out to land.
        time.sleep(1)

        transport = FakeTransport()
        drain(sessions, clock, live_reader(sessions, clock, transport))
        assert messages(sessions, org) == 0
        assert transport.requests == []
        with sessions() as db:
            assert db.get_one(SandboxSession, org).paid_reads == 0
    finally:
        context.close()
