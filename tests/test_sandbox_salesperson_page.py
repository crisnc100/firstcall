"""Play the salesperson in a browser, at desktop and phone width: the guide's claim step, the
clock to the second, the claim result, the next steps on the lead, and Your speed on the
scorecard the guide ends on."""

from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Locator, Page, ViewportSize, expect
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from firstcall.db import Lead
from tests.conftest import FakeClock
from tests.model_fakes import FakeTransport
from tests.test_front_page import browser as browser
from tests.test_sandbox_page import beta_url as beta_url
from tests.test_sandbox_tryit import drain, live_reader

SHOTS = Path("builds/play-salesperson/screenshots")


def speed(panel: Locator, label: str) -> Locator:
    return (
        panel.get_by_role("group", name="Your speed")
        .locator("div", has=panel.page.get_by_text(label, exact=True))
        .locator("dd")
    )


def arrived_ago(sessions: sessionmaker[Session], clock: FakeClock, name: str, seconds: int) -> None:
    """Back-date a lead so the server's claim time is exact: the server's clock is the fake
    one, and the claim is stamped with it."""
    with sessions.begin() as db:
        db.execute(
            update(Lead)
            .where(Lead.name == name)
            .values(arrival_at=clock.current - timedelta(seconds=seconds), pool_since=None)
        )


def shot(target: Page | Locator, name: str) -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    target.screenshot(path=str(SHOTS / f"{name}.png"))


@pytest.mark.parametrize(
    "viewport",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    ids=["desktop", "phone"],
)
def test_play_the_salesperson_claims_and_scores(
    browser: Browser,
    beta_url: str,
    sessions: sessionmaker[Session],
    clock: FakeClock,
    viewport: ViewportSize,
) -> None:
    size = "desktop" if viewport["width"] > 800 else "phone"
    context = browser.new_context(base_url=beta_url, ignore_https_errors=True, viewport=viewport)
    try:
        page = context.new_page()
        page.goto("/signin")
        page.get_by_role("button", name="Try the demo").click()
        expect(page).to_have_url(f"{beta_url}/pool")
        panel = page.get_by_role("complementary", name="Try it")
        guide = panel.get_by_role("region", name="Guide")
        play = panel.get_by_role("region", name="Play the salesperson")
        expect(guide).to_contain_text("Step 1 of 4")
        expect(play).to_be_hidden()

        # As anyone else, a send moves the guide to the claim step, where the one button makes
        # the visitor North's salesperson again.
        page.get_by_role("button", name="North Salesperson").click()
        page.get_by_role("combobox", name="Act as").select_option(label="Admin")
        expect(page.get_by_role("heading", name="Unassigned", exact=True)).to_be_visible()
        expect(guide).to_contain_text("Step 1 of 4")
        expect(play).to_have_count(0)
        sample = panel.get_by_role("button", name="Send a sample lead")
        sample.click()
        expect(guide).to_contain_text("Step 2 of 4")
        expect(sample).to_be_enabled()
        expect(play).to_contain_text("Act as North Salesperson.")
        play.get_by_role("button", name="Play the salesperson").click()
        expect(page.get_by_role("button", name="North Salesperson")).to_be_visible()
        expect(page.get_by_role("heading", name="North pool")).to_be_visible()
        expect(guide).to_contain_text("Step 2 of 4")
        expect(guide).to_contain_text("Claim one before it goes late")
        expect(play).to_have_count(0)
        panel.get_by_role("button", name="Scorecard", exact=True).click()
        expect(panel.get_by_text("No claims yet.")).to_be_visible()

        sample.click()
        expect(sample).to_be_enabled()
        drain(sessions, clock, live_reader(sessions, clock, FakeTransport()))
        arrived_ago(sessions, clock, "Connie Kent", 48)
        arrived_ago(sessions, clock, "Amanda Gordon", 130)
        page.reload()

        pool = page.locator("main")
        connie = pool.get_by_role("listitem").filter(has_text="Connie Kent")
        amanda = pool.get_by_role("listitem").filter(has_text="Amanda Gordon")
        expect(connie.locator(".timer .t")).to_have_text(re.compile(r"^0:[45]\d$"))
        expect(connie.locator(".timer .badge")).to_have_text("New")
        expect(amanda.locator(".timer .t")).to_have_text(re.compile(r"^2:[1-5]\d$"))
        expect(amanda.locator(".timer .badge")).to_have_text("Late")
        before = connie.locator(".timer .t").inner_text()
        expect(connie.locator(".timer .t")).not_to_have_text(before, timeout=3000)
        shot(pool, f"{size}-1-clock")

        connie.get_by_role("button", name="Claim Connie Kent").click()
        toast = page.locator("#toast")
        expect(toast).to_contain_text("You claimed Connie Kent in 48 seconds: on time.")
        expect(guide).to_contain_text("Step 3 of 4")
        shot(page, f"{size}-2-claimed")
        amanda.get_by_role("button", name="Claim Amanda Gordon").click()
        expect(toast).to_contain_text("You claimed Amanda Gordon in 2 min 10 s: late.")

        toast.get_by_role("link", name="Open lead").click()
        steps = page.get_by_role("region", name="What a salesperson does next")
        expect(steps).to_contain_text("You claimed Amanda Gordon in 2 min 10 s: late.")
        items = steps.get_by_role("listitem")
        expect(items).to_have_count(3)
        expect(items.nth(0)).to_contain_text("Contact the buyer.")
        expect(items.nth(0).get_by_text("Done", exact=True)).to_have_count(0)
        expect(guide).to_contain_text("Step 3 of 4")
        shot(page, f"{size}-3-lead")
        steps.get_by_role("button", name="Go to the note form").click()
        expect(page.locator("#note-text")).to_be_focused()
        page.locator("#note-text").fill("Called, she wants a tour on Saturday.")
        page.get_by_label("This note records").select_option(label="Called")
        page.get_by_role("button", name="Save note").click()
        expect(items.nth(0).get_by_text("Done", exact=True)).to_be_visible()
        expect(steps.get_by_role("button", name="Go to the note form")).to_have_count(0)
        expect(items.nth(1).get_by_text("Done", exact=True)).to_be_visible()
        expect(items.nth(2).get_by_text("Done", exact=True)).to_have_count(0)
        expect(guide).to_contain_text("Step 4 of 4")
        page.evaluate("window.scrollTo(0, 0)")
        shot(steps, f"{size}-4-next-steps")

        speed_box = panel.get_by_role("group", name="Your speed")
        expect(speed_box).to_be_visible()
        expect(guide.get_by_role("group", name="Your speed")).to_be_visible()
        expect(speed(panel, "Claims").locator(".figure")).to_have_text("2")
        expect(speed(panel, "Fastest").locator(".figure")).to_have_text("48 s")
        expect(speed(panel, "Median").locator(".figure")).to_have_text("1 min 29 s")
        expect(speed(panel, "On time").locator(".figure")).to_have_text("1 of 2")
        expect(speed(panel, "On time").locator(".raw")).to_have_text("1 late")
        speed_box.scroll_into_view_if_needed()
        shot(panel.locator(".scorecard"), f"{size}-5-your-speed")
        on_score = page.evaluate("document.documentElement.scrollWidth")
        assert on_score <= viewport["width"], on_score

        guide.get_by_role("button", name="Back").click()
        expect(guide).to_contain_text("Step 3 of 4")
        guide.get_by_role("button", name="Next").click()
        expect(guide).to_contain_text("Step 4 of 4")
        guide.get_by_role("button", name="Start over").click()
        expect(guide).to_contain_text("Step 1 of 4")
        # Start over replays the guide, so a send moves it on by itself again.
        sample.click()
        expect(guide).to_contain_text("Step 2 of 4")
        expect(sample).to_be_enabled()

        with sessions() as db:
            assert db.scalar(
                select(Lead.claim_minutes).where(Lead.name == "Connie Kent")
            ) == Decimal("0.80")
        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= viewport["width"], width
    finally:
        context.close()
