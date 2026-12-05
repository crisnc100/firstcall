"""Switching business in a browser: the new demo's samples start over, and a confirmed switch
cannot be changed or repeated while it runs."""

from __future__ import annotations

from playwright.sync_api import Browser, Page, Request, Route, expect
from sqlalchemy.orm import Session, sessionmaker

from tests.conftest import FakeClock
from tests.model_fakes import FakeTransport
from tests.test_front_page import browser as browser
from tests.test_sandbox_industries_page import demos
from tests.test_sandbox_page import beta_url as beta_url
from tests.test_sandbox_tryit import drain, live_reader


def open_demo(browser: Browser, beta_url: str) -> Page:
    context = browser.new_context(base_url=beta_url, ignore_https_errors=True)
    page = context.new_page()
    page.goto("/signin")
    page.get_by_role("button", name="Try the demo").click()
    expect(page).to_have_url(f"{beta_url}/pool")
    return page


def test_a_new_business_sends_its_own_first_sample_to_the_starting_pool(
    browser: Browser, beta_url: str, sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    page = open_demo(browser, beta_url)
    try:
        panel = page.get_by_role("complementary", name="Try it")
        sample = panel.get_by_role("button", name="Send a sample lead")
        for _ in range(3):
            sample.click()
            expect(sample).to_be_enabled()
        panel.get_by_role("button", name="Switch business").click()
        panel.get_by_role("group", name="Your business").get_by_role(
            "radio", name="Software (SaaS)"
        ).check()
        panel.get_by_role("button", name="Start over as Software (SaaS)").click()
        expect(page.get_by_role("button", name="Small Business Salesperson")).to_be_visible()

        sample.click()
        expect(sample).to_be_enabled()
        drain(sessions, clock, live_reader(sessions, clock, FakeTransport()))
        page.reload()
        # The pack's first sample, not the fourth, so the claim step has a lead to claim here.
        expect(page.get_by_role("heading", name="Small Business pool")).to_be_visible()
        expect(
            page.locator("main").get_by_role("listitem").filter(has_text="Devon Park")
        ).to_be_visible()
        expect(panel.get_by_role("region", name="Guide")).to_contain_text("Step 2 of 4")
    finally:
        page.context.close()


def test_a_confirmed_switch_is_locked_until_the_new_demo_opens(
    browser: Browser, beta_url: str, sessions: sessionmaker[Session]
) -> None:
    page = open_demo(browser, beta_url)
    held: list[Route] = []
    starts: list[str] = []

    def hold_delete(route: Route, request: Request) -> None:
        if request.method == "DELETE":
            held.append(route)
        else:
            route.continue_()

    def count(request: Request) -> None:
        if request.method == "POST" and request.url.split("?")[0].endswith("/api/sandbox"):
            starts.append(request.url)

    try:
        page.route("**/api/sandbox", hold_delete)
        page.on("request", count)
        panel = page.get_by_role("complementary", name="Try it")
        panel.get_by_role("button", name="Switch business").click()
        choices = panel.get_by_role("group", name="Your business")
        choices.get_by_role("radio", name="Software (SaaS)").check()
        confirm = panel.get_by_role("button", name="Start over as Software (SaaS)")
        confirm.click()
        page.wait_for_timeout(200)
        assert len(held) == 1
        # While the delete is pending, nothing can change the choice or start a second switch.
        expect(choices.get_by_role("radio", name="Home builder")).to_be_disabled()
        expect(choices.get_by_role("radio", name="Software (SaaS)")).to_be_checked()
        expect(confirm).to_be_disabled()
        expect(panel.get_by_role("button", name="Keep my demo")).to_be_disabled()
        expect(panel.get_by_role("button", name="Switch business")).to_be_disabled()
        held[0].continue_()

        expect(page).to_have_url(f"{beta_url}/pool")
        expect(panel.get_by_text("Business: Software (SaaS)")).to_be_visible()
        assert len(starts) == 1
        assert starts[0].endswith("?industry=saas")
        assert demos(sessions) == [("home", False), ("saas", True)]
    finally:
        page.context.close()
