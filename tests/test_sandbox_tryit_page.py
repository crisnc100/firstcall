"""The Try it panel in a browser: the guide's first step, the sample, the contact form, the
latest message and the full trail, and the CRM preview, at desktop and phone width."""

from __future__ import annotations

import pytest
from playwright.sync_api import Browser, ViewportSize, expect
from sqlalchemy.orm import Session, sessionmaker

from tests.conftest import FakeClock
from tests.model_fakes import FakeTransport, answer
from tests.test_front_page import browser as browser
from tests.test_sandbox_page import beta_url as beta_url
from tests.test_sandbox_tryit import drain, live_reader


@pytest.mark.parametrize(
    "viewport",
    [{"width": 1440, "height": 900}, {"width": 390, "height": 844}],
    ids=["desktop", "phone"],
)
def test_sample_form_trail_and_crm_preview(
    browser: Browser,
    beta_url: str,
    sessions: sessionmaker[Session],
    clock: FakeClock,
    viewport: ViewportSize,
) -> None:
    context = browser.new_context(base_url=beta_url, ignore_https_errors=True, viewport=viewport)
    try:
        page = context.new_page()
        page.goto("/signin")
        page.get_by_role("button", name="Try the demo").click()
        expect(page).to_have_url(f"{beta_url}/pool")
        panel = page.get_by_role("complementary", name="Try it")
        guide = panel.get_by_role("region", name="Guide")
        happened = panel.get_by_role("region", name="What happened")
        expect(guide).to_contain_text("Step 1 of 4")
        expect(panel.get_by_text("Nothing sent yet.")).to_be_visible()
        expect(panel.get_by_label("Name", exact=True)).to_be_hidden()

        panel.get_by_role("button", name="Send a sample lead").click()
        expect(guide).to_contain_text("Step 2 of 4")
        expect(happened.get_by_text("Waiting to be read.").filter(visible=True)).to_have_count(1)
        trail = panel.get_by_role("list", name="Your messages")
        expect(trail).to_be_hidden()
        panel.get_by_role("button", name="See all").click()
        expect(trail.get_by_text("Waiting to be read.")).to_be_visible()
        recorded = FakeTransport()
        drain(sessions, clock, live_reader(sessions, clock, recorded))
        assert recorded.requests == []
        sample = trail.locator(":scope > li").filter(has_text="Connie Kent")
        expect(sample.get_by_text("from a recorded answer, at no cost")).to_be_visible()
        expect(sample.get_by_text("Listing: Cedar Point Lofts")).to_be_visible()
        expect(
            sample.get_by_text("New lead in the North pool: Cedar Point Lofts is a North listing.")
        ).to_be_visible()

        latest = happened.get_by_text(
            "New lead in the North pool: Cedar Point Lofts is a North listing."
        )
        expect(latest).to_have_count(2)
        panel.get_by_role("button", name="Hide", exact=True).click()
        expect(trail).to_be_hidden()
        expect(latest.filter(visible=True)).to_have_count(1)
        panel.get_by_role("button", name="See all").click()

        expect(panel.get_by_label("Name", exact=True)).to_be_hidden()
        panel.get_by_role("button", name="Write your own").click()
        panel.get_by_label("Name", exact=True).fill("Typed Buyer")
        panel.get_by_label("Email", exact=True).fill("typed.buyer@buyers.example")
        panel.get_by_label("Message", exact=True).fill("Do you have anything near the park?")
        expect(panel.get_by_label("Listing", exact=True)).to_have_value("")
        expect(panel.get_by_text("A live AI model reads what you type")).to_be_visible()
        panel.get_by_role("button", name="Send", exact=True).click()
        typed = trail.locator(":scope > li").filter(has_text="Received").first
        expect(typed.get_by_text("Waiting to be read.")).to_be_visible()
        live = FakeTransport(default=answer(name="Typed Buyer"))
        drain(sessions, clock, live_reader(sessions, clock, live))
        assert len(live.requests) == 1
        # An Unassigned lead is hidden from a salesperson, so only its route shows.
        typed = trail.locator(":scope > li").filter(has_text="Unassigned")
        expect(typed.get_by_text("Details hidden from North Salesperson")).to_be_visible()
        expect(typed.get_by_text("Typed Buyer")).to_have_count(0)
        expect(typed.get_by_text("Read by the model.")).to_be_visible()
        expect(
            typed.get_by_text(
                "New lead in Unassigned: no listing was named, so no team owns it yet."
            )
        ).to_be_visible()
        expect(typed.get_by_text("Act as Admin to open the lead.")).to_be_visible()
        expect(trail.locator(":scope > li").first).to_contain_text(
            "Details hidden from North Salesperson"
        )

        # With the list closed, What happened names only the newest of the two.
        panel.get_by_role("button", name="Hide", exact=True).click()
        expect(trail).to_be_hidden()
        expect(
            happened.get_by_text("Details hidden from North Salesperson").filter(visible=True)
        ).to_have_count(1)
        expect(happened.get_by_text("Connie Kent").filter(visible=True)).to_have_count(0)
        panel.get_by_role("button", name="See all").click()

        panel.get_by_role("button", name="Send", exact=True).click()
        expect(typed.get_by_text("a duplicate, so nothing new was stored")).to_be_visible()
        expect(trail.locator(":scope > li")).to_have_count(2)

        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= viewport["width"], width

        sample.get_by_role("link", name="Open the lead").click()
        expect(page.get_by_role("heading", name="Connie Kent")).to_be_visible()
        page.get_by_role("button", name="Show it").click()
        expect(page.get_by_role("heading", name="What your CRM would receive")).to_be_visible()
        expect(page.get_by_text("Deal stage")).to_be_visible()
        preview = page.locator("main pre")
        expect(preview).to_contain_text('"stage": "New"')
        expect(preview).to_contain_text('"name": "Connie Kent"')
        expect(page.get_by_role("list", name="Activities")).to_contain_text("Lead created")
    finally:
        context.close()


def test_guide_next_and_back_on_a_fresh_demo(browser: Browser, beta_url: str) -> None:
    context = browser.new_context(base_url=beta_url, ignore_https_errors=True)
    try:
        page = context.new_page()
        page.goto("/signin")
        page.get_by_role("button", name="Try the demo").click()
        expect(page).to_have_url(f"{beta_url}/pool")
        guide = page.get_by_role("region", name="Guide")
        expect(guide).to_contain_text("Step 1 of 4")
        expect(guide.get_by_role("button", name="Back")).to_be_disabled()
        guide.get_by_role("button", name="Next").click()
        expect(guide).to_contain_text("Step 2 of 4")
        expect(guide.get_by_role("heading", name="Claim one before it goes late")).to_be_focused()
        guide.get_by_role("button", name="Back").click()
        expect(guide).to_contain_text("Step 1 of 4")
        expect(guide.get_by_role("button", name="Rush hour")).to_be_visible()
    finally:
        context.close()
