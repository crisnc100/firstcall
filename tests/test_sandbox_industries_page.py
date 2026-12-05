"""Pick your business in a browser, at desktop and phone width: a Software demo's leads reach
its own teams and can be claimed, and switching business asks before it wipes the demo."""

from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import Browser, Locator, Page, ViewportSize, expect
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.db import SandboxSession
from tests.conftest import FakeClock
from tests.model_fakes import FakeTransport
from tests.test_front_page import browser as browser
from tests.test_sandbox_page import beta_url as beta_url
from tests.test_sandbox_tryit import drain, live_reader

SHOTS = Path("builds/industries/screenshots")


def shot(target: Page | Locator, name: str) -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    target.screenshot(path=str(SHOTS / f"{name}.png"))


def demos(sessions: sessionmaker[Session]) -> list[tuple[str, bool]]:
    with sessions() as db:
        rows = db.scalars(select(SandboxSession).order_by(SandboxSession.created_at))
        return [(row.industry, row.ended_at is None) for row in rows]


@pytest.mark.parametrize(
    "viewport",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    ids=["desktop", "phone"],
)
def test_pick_software_claim_a_lead_then_switch_business(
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
        picker = page.get_by_role("group", name="Your business")
        expect(page.get_by_role("heading", name="Pick your business")).to_be_visible()
        expect(picker.get_by_role("radio", name="Home builder")).to_be_checked()
        picker.get_by_role("radio", name="Software (SaaS)").check()
        shot(page, f"{size}-1-pick")
        page.get_by_role("button", name="Try the demo").click()
        expect(page).to_have_url(f"{beta_url}/pool")
        expect(page.get_by_role("button", name="Small Business Salesperson")).to_be_visible()
        panel = page.get_by_role("complementary", name="Try it")
        expect(panel.get_by_text("Business: Software (SaaS)")).to_be_visible()
        assert demos(sessions) == [("saas", True)]

        # Rush hour offers the pack's own prospects and products.
        panel.get_by_role("button", name="Rush hour", exact=True).click()
        rush = panel.get_by_role("region", name="Rush hour")
        expect(rush.get_by_text("Grace Liu")).to_be_visible()
        expect(rush.get_by_text("Keystone Data Hub · Website form").first).to_be_visible()
        expect(rush.get_by_text("No product named · Website form").first).to_be_visible()
        panel.get_by_role("button", name="Rush hour", exact=True).click()

        sample = panel.get_by_role("button", name="Send a sample lead")
        for _ in range(4):
            sample.click()
            expect(sample).to_be_enabled()
        drain(sessions, clock, live_reader(sessions, clock, FakeTransport()))
        page.reload()

        pool = page.locator("main")
        expect(page.get_by_role("heading", name="Small Business pool")).to_be_visible()
        devon = pool.get_by_role("listitem").filter(has_text="Devon Park")
        expect(devon).to_be_visible()
        expect(pool.get_by_text("Rita Okonkwo")).to_be_visible()
        panel.get_by_role("button", name="See all").click()
        trail = panel.get_by_role("list", name="Your messages")
        expect(
            trail.get_by_text(
                "New lead in the Small Business pool: Pocketdesk Plus is a Small Business product."
            )
        ).to_be_visible()
        expect(trail.get_by_text("Product: Pocketdesk Plus").first).to_be_visible()
        # The mid-market prospect went to that team's pool, out of this salesperson's view.
        expect(trail.get_by_text("Act as a Mid-Market person to open the lead.")).to_be_visible()
        shot(page, f"{size}-2-routed")

        devon.get_by_role("button", name="Claim Devon Park").click()
        toast = page.locator("#toast")
        expect(toast).to_contain_text("You claimed Devon Park")
        shot(page, f"{size}-3-claimed")
        toast.get_by_role("link", name="Open lead").click()
        steps = page.get_by_role("region", name="What a salesperson does next")
        expect(steps.get_by_role("listitem").nth(0)).to_contain_text("Contact the prospect.")

        # The scripted column is labelled as a homebuilding day, never as the visitor's own.
        page.goto("/pool")
        panel.get_by_role("button", name="Scorecard", exact=True).click()
        scorecard = panel.get_by_role("region", name="Your demo's scorecard")
        expect(
            scorecard.get_by_role("columnheader", name="Without a shared queue (scripted)")
        ).to_contain_text("A homebuilding day")
        expect(scorecard.get_by_text("one made-up homebuilding day")).to_be_visible()
        shot(scorecard, f"{size}-4-scorecard")
        panel.get_by_role("button", name="Scorecard", exact=True).click()

        # Switching asks first; keeping the demo leaves it as it was.
        switch = panel.get_by_role("button", name="Switch business")
        switch.click()
        choices = panel.get_by_role("group", name="Your business")
        expect(panel.get_by_text("Pick another business to switch.")).to_be_visible()
        expect(panel.get_by_role("button", name="Start over", exact=True)).to_be_disabled()
        choices.get_by_role("radio", name="Home builder").check()
        expect(
            panel.get_by_text("Start over? This demo's leads, messages and claims")
        ).to_be_visible()
        shot(panel.locator(".business"), f"{size}-5-switch-asks")
        panel.get_by_role("button", name="Keep my demo").click()
        expect(choices).to_be_hidden()
        assert demos(sessions) == [("saas", True)]

        # The guide tells demos apart by their expiry, so the new one starts a moment later,
        # as it would for a real visitor.
        clock.advance(minutes=1)
        switch.click()
        choices.get_by_role("radio", name="Home builder").check()
        panel.get_by_role("button", name="Start over as Home builder").click()
        expect(page).to_have_url(f"{beta_url}/pool")
        expect(page.get_by_role("button", name="North Salesperson")).to_be_visible()
        expect(panel.get_by_text("Business: Home builder")).to_be_visible()
        expect(panel.get_by_text("Nothing sent yet.")).to_be_visible()
        expect(panel.get_by_role("region", name="Guide")).to_contain_text("Step 1 of 4")
        assert demos(sessions) == [("saas", False), ("home", True)]
        shot(page, f"{size}-6-switched")
        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= viewport["width"], width
    finally:
        context.close()


MORE_SHOTS = Path("builds/more-industries/screenshots")


def more_shot(target: Page | Locator, name: str) -> None:
    MORE_SHOTS.mkdir(parents=True, exist_ok=True)
    target.screenshot(path=str(MORE_SHOTS / f"{name}.png"))


@pytest.mark.parametrize(
    ("slug", "label", "first_team", "other_team", "lead_a", "lead_b", "item_word", "item_name"),
    [
        (
            "auto",
            "Auto dealer",
            "New Vehicles",
            "Used Vehicles",
            "Naomi Brooks",
            "Carlos Vega",
            "option",
            "2027 Linden SUV",
        ),
        (
            "insurance",
            "Insurance agency",
            "Personal Auto",
            "Home",
            "Malcolm Grant",
            "Vivian Cho",
            "policy",
            "Milepost Multi-Driver",
        ),
    ],
    ids=["auto", "insurance"],
)
@pytest.mark.parametrize(
    "viewport",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    ids=["desktop", "phone"],
)
def test_pick_auto_and_insurance_route_a_lead(
    browser: Browser,
    beta_url: str,
    sessions: sessionmaker[Session],
    clock: FakeClock,
    viewport: ViewportSize,
    slug: str,
    label: str,
    first_team: str,
    other_team: str,
    lead_a: str,
    lead_b: str,
    item_word: str,
    item_name: str,
) -> None:
    size = "desktop" if viewport["width"] > 800 else "phone"
    context = browser.new_context(base_url=beta_url, ignore_https_errors=True, viewport=viewport)
    try:
        page = context.new_page()
        page.goto("/signin")
        picker = page.get_by_role("group", name="Your business")
        picker.get_by_role("radio", name=label).check()
        more_shot(page, f"{size}-{slug}-1-pick")
        page.get_by_role("button", name="Try the demo").click()
        expect(page).to_have_url(f"{beta_url}/pool")
        expect(page.get_by_role("button", name=f"{first_team} Salesperson")).to_be_visible()
        panel = page.get_by_role("complementary", name="Try it")
        expect(panel.get_by_text(f"Business: {label}")).to_be_visible()
        assert demos(sessions) == [(slug, True)]

        sample = panel.get_by_role("button", name="Send a sample lead")
        for _ in range(4):
            sample.click()
            expect(sample).to_be_enabled()
        drain(sessions, clock, live_reader(sessions, clock, FakeTransport()))
        page.reload()

        pool = page.locator("main")
        expect(page.get_by_role("heading", name=f"{first_team} pool")).to_be_visible()
        expect(pool.get_by_role("listitem").filter(has_text=lead_a)).to_be_visible()
        expect(pool.get_by_text(lead_b)).to_be_visible()
        panel.get_by_role("button", name="See all").click()
        trail = panel.get_by_role("list", name="Your messages")
        expect(
            trail.get_by_text(
                f"New lead in the {first_team} pool: {item_name} is a {first_team} {item_word}."
            )
        ).to_be_visible()
        expect(trail.get_by_text(f"{item_word.title()}: {item_name}").first).to_be_visible()
        expect(trail.get_by_text(f"Act as a {other_team} person to open the lead.")).to_be_visible()
        more_shot(page, f"{size}-{slug}-2-routed")
        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= viewport["width"], width
    finally:
        context.close()
