"""Rush hour and the scorecard in a browser, at desktop and phone width. The page's clock is
faked, so the 30-second spread runs at once."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import pytest
from playwright.sync_api import Browser, Locator, ViewportSize, expect
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.board.escalate import escalate
from firstcall.db import Message, SandboxSession
from tests.conftest import FakeClock
from tests.model_fakes import FakeTransport
from tests.test_front_page import browser as browser
from tests.test_sandbox_page import beta_url as beta_url
from tests.test_sandbox_tryit import drain, live_reader

SPREAD_MS = 31_000
POLL_MS = 15_000


def stored(sessions: sessionmaker[Session]) -> int:
    with sessions() as db:
        org = db.scalar(select(SandboxSession.org_id))
        return db.scalar(select(func.count()).where(Message.org_id == org)) or 0


def tick(rush: Locator, *names: str) -> None:
    for name in names:
        rush.get_by_role("checkbox", name=re.compile(f"^{name}")).check()


def own(panel: Locator, measure: str) -> Locator:
    return panel.get_by_role("row", name=re.compile(f"^{re.escape(measure)}")).locator("td").first


@pytest.mark.parametrize(
    "viewport",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    ids=["desktop", "phone"],
)
def test_rush_hour_fills_the_board_and_the_scorecard(
    browser: Browser,
    beta_url: str,
    sessions: sessionmaker[Session],
    clock: FakeClock,
    viewport: ViewportSize,
) -> None:
    context = browser.new_context(base_url=beta_url, ignore_https_errors=True, viewport=viewport)
    try:
        page = context.new_page()
        page.clock.install()
        page.goto("/signin")
        page.get_by_role("button", name="Try the demo").click()
        expect(page).to_have_url(f"{beta_url}/pool")
        panel = page.get_by_role("complementary", name="Try it")
        rush = panel.get_by_role("region", name="Rush hour")
        expect(rush).to_be_hidden()
        scorecard = panel.get_by_role("region", name="Your demo's scorecard")
        expect(scorecard).to_be_hidden()
        panel.get_by_role("button", name="Scorecard", exact=True).click()
        expect(scorecard).to_be_visible()
        expect(own(panel, "Leads in")).to_have_text("0")
        expect(own(panel, "Median time to first claim")).to_have_text("No claims yet")
        scripted = panel.get_by_role("row", name=re.compile("^Leads in")).locator("td").last
        expect(scripted).to_have_text("385")
        # The scripted day as rates: 56 of 255 team leads unowned, 723 escalations on 385.
        reference = panel.get_by_role("row", name=re.compile("^Without an owner")).locator("td")
        expect(reference.last.locator(".figure")).to_have_text("22%")
        expect(reference.last.locator(".raw")).to_have_text("56 of 255")
        per_lead = panel.get_by_role("row", name=re.compile("^Escalations per lead")).locator("td")
        expect(per_lead.last.locator(".figure")).to_have_text("1.9")
        expect(per_lead.first.locator(".figure")).to_have_text("—")
        expect(
            panel.get_by_role("columnheader", name="Without a shared queue (scripted)")
        ).to_be_visible()
        expect(panel.get_by_text("not measurements of real teams")).to_be_visible()

        panel.get_by_role("button", name="Rush hour").click()
        expect(rush).to_be_visible()
        boxes = rush.get_by_role("checkbox")
        assert 20 <= boxes.count() <= 30
        expect(rush.get_by_role("button", name="Start rush hour")).to_be_disabled()
        for index in range(15):
            boxes.nth(index).check()
        expect(rush.get_by_role("status")).to_have_text("15 picked. Up to 15 a run.")
        expect(boxes.nth(15)).to_be_disabled()

        rush.get_by_role("button", name="Surprise me").click()
        picked = rush.locator("input:checked").count()
        assert 10 <= picked <= 15
        for _ in range(picked):
            rush.locator("input:checked").first.uncheck()
        tick(rush, "Danielle Lynch", "Luke Kent", "Thomas White", "James Jordan")
        # Time stands still from here, so the first arrival waits for run_for and the guide
        # is seen on step 1 before any lead lands.
        now = datetime.fromtimestamp(page.evaluate("Date.now()") / 1000, UTC)
        page.clock.pause_at(now + timedelta(seconds=1))
        rush.get_by_role("button", name="Start rush hour").click()
        expect(rush.get_by_role("button", name="Stop")).to_be_visible()
        expect(rush.get_by_role("list", name="Incoming leads to pick")).to_be_hidden()
        guide = panel.get_by_role("region", name="Guide")
        expect(guide).to_contain_text("Step 1 of 4")
        expect(rush.get_by_role("status")).to_have_text("Arriving: 0 of 4 so far.")
        assert stored(sessions) == 0
        page.clock.run_for(0)
        expect(rush.get_by_role("status")).to_have_text("Arriving: 1 of 4 so far.")
        expect(guide).to_contain_text("Step 2 of 4")
        page.clock.run_for(SPREAD_MS)
        expect(rush.get_by_role("status")).to_have_text(
            "All 4 arrived. Claim them before they go late, or run it again."
        )
        assert stored(sessions) == 4
        expect(panel.get_by_role("region", name="Guide")).to_contain_text("Step 2 of 4")
        recorded = FakeTransport()
        drain(sessions, clock, live_reader(sessions, clock, recorded))
        assert recorded.requests == []

        page.clock.run_for(POLL_MS)
        pool = page.locator("main")
        expect(pool.get_by_text("Danielle Lynch")).to_be_visible()
        expect(pool.get_by_text("Luke Kent")).to_be_visible()
        expect(own(panel, "Leads in")).to_have_text("4")
        owner = own(panel, "Without an owner")
        expect(owner.locator(".figure")).to_have_text("100%")
        expect(owner.locator(".raw")).to_have_text("3 of 3")
        expect(panel.get_by_text("Plus 1 in Unassigned")).to_be_visible()
        expect(rush.get_by_text("Sent", exact=True).filter(visible=True)).to_have_count(4)

        clock.advance(minutes=5)
        with sessions() as db:
            org = db.scalar(select(SandboxSession.org_id))
        escalate(sessions, clock, org_id=org)
        page.clock.run_for(POLL_MS)
        escalations = own(panel, "Escalations per lead")
        expect(escalations.locator(".figure")).to_have_text("1.8")
        expect(escalations.locator(".raw")).to_have_text("7 in all")

        tick(rush, "Andrea Tate", "Kelly Daniel", "Gloria Morris")
        rush.get_by_role("button", name="Start rush hour").click()
        page.clock.run_for(0)
        expect(rush.get_by_role("status")).to_have_text("Arriving: 1 of 3 so far.")
        rush.get_by_role("button", name="Stop").click()
        page.clock.run_for(SPREAD_MS)
        expect(rush.get_by_role("status")).to_have_text("Stopped after 1 of 3.")
        assert stored(sessions) == 5

        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= viewport["width"], width
    finally:
        context.close()
