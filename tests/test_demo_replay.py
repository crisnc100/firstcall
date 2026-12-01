"""Check the replay dashboard against an independent reading of its event history."""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from datetime import time as local_time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import uvicorn
from fastapi import FastAPI
from playwright.sync_api import Browser, expect
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from firstcall.api import create_app
from firstcall.board import accounts
from firstcall.cli import app
from firstcall.core.escalation import UNASSIGNED
from firstcall.db import Alert, Followup, LeadEvent, Message, Org, Source, Team
from firstcall.demo.replay import DEFAULT_SCRIPT, load_script
from firstcall.evaluation.run import throwaway_database
from firstcall.seed import seed
from tests.board_helpers import PASSWORD
from tests.conftest import server_url
from tests.test_front_page import _free_port
from tests.test_front_page import browser as browser

BANNER = "Demo data: scripted salespeople, not real work"
RESULTS = Path("web/src/front/replay-results.json")
WITH_SCRIPT = DEFAULT_SCRIPT.with_name("replay-with-firstcall.yaml")
WITH_RESULTS = RESULTS.with_name("replay-with-firstcall.json")


def happened(event: LeadEvent) -> datetime:
    return datetime.fromtimestamp((event.id.int >> 80) / 1000, UTC)


def clock_minutes(start: datetime, end: datetime, zone: str) -> float:
    local = ZoneInfo(zone)
    day = start.astimezone(local).date()
    final = end.astimezone(local).date()
    seconds = 0.0
    while day <= final:
        opening = datetime.combine(day, local_time(0), local).astimezone(UTC)
        closing = datetime.combine(day, local_time(23, 59), local).astimezone(UTC)
        seconds += max(0.0, (min(end, closing) - max(start, opening)).total_seconds())
        day += timedelta(days=1)
    return round(seconds / 60, 2)


def summary(samples: list[float]) -> dict[str, float]:
    ordered = sorted(samples)
    size = len(ordered)
    return {
        "median": (ordered[(size - 1) // 2] + ordered[size // 2]) / 2,
        "p90": ordered[(9 * size + 9) // 10 - 1],
    }


def conversion(leads: Counter[str], wins: Counter[str], names: dict[str, str]) -> list[dict]:
    return [
        {
            "key": key,
            "name": names.get(key, key),
            "leads": leads[key],
            "won": wins[key],
            "rate": wins[key] / leads[key],
        }
        for key in sorted(leads)
    ]


def from_events(db: Session, company: uuid.UUID) -> dict[str, Any]:
    histories = defaultdict(list)
    for event in db.scalars(select(LeadEvent).where(LeadEvent.org_id == company)):
        histories[event.lead_id].append(event)
    sources = {source.id: source.slug for source in db.scalars(select(Source))}
    messages = {str(msg.id): msg for msg in db.scalars(select(Message))}
    teams = {team.slug: team for team in db.scalars(select(Team).where(Team.org_id == company))}
    due_dates = {str(task.id): task.due_on for task in db.scalars(select(Followup))}
    source_leads: Counter[str] = Counter()
    source_wins: Counter[str] = Counter()
    team_leads: Counter[str] = Counter()
    team_wins: Counter[str] = Counter()
    losses: Counter[str] = Counter()
    claim_wall, claim_business, contact_wall, contact_business = [], [], [], []
    waiting = attached = possible = escalations = followups = timely = contacts = voice = 0

    for changes in histories.values():
        history = sorted(changes, key=lambda event: event.seq)
        created = history[0]
        assert created.type == "lead.created"
        assert [event.seq for event in history] == list(range(1, len(history) + 1))
        first_message = messages[created.payload["message_id"]]
        source = sources[first_message.source_id]
        team = created.payload["team"] or ""
        zone = teams[team].timezone if team else "UTC"
        source_leads[source] += 1
        team_leads[team] += 1
        possible += bool(created.payload["possible_duplicates"])

        state, reason = "pool", None
        first_claim = None
        calls: list[datetime] = []
        memos: set[str] = set()
        for event in history:
            match event.type:
                case "lead.claimed":
                    state = "owned"
                    first_claim = first_claim or happened(event)
                case "lead.activity":
                    attached += 1
                    state = event.payload.get("to", state)
                case "lead.outcome":
                    state, reason = event.payload["outcome"], event.payload["reason"]
                case "lead.reopened":
                    state = event.payload["to"]
                case "lead.escalated":
                    escalations += 1
                case "followup.created":
                    followups += 1
                case "followup.cancelled":
                    followups -= 1
                case "followup.done":
                    closed_date = happened(event).astimezone(ZoneInfo(zone)).date()
                    timely += closed_date <= due_dates[event.payload["followup_id"]]
                case "note.added":
                    if event.payload["source"] == "voice":
                        memos.add(event.payload["note_id"])
                case "contact.logged":
                    contacts += 1
                    voice += event.payload["note_id"] in memos
                    calls.append(happened(event))

        if not team:
            assert state == "pool"
        waiting += state == "pool"
        if state == "won":
            source_wins[source] += 1
            team_wins[team] += 1
        if state == "lost":
            assert reason
            losses[reason] += 1
        start = first_message.received_at
        if first_claim:
            claim_wall.append(round((first_claim - start).total_seconds() / 60, 2))
            claim_business.append(clock_minutes(start, first_claim, zone))
        if calls:
            first_contact = min(calls)
            contact_wall.append(round((first_contact - start).total_seconds() / 60, 2))
            contact_business.append(clock_minutes(start, first_contact, zone))

    return {
        "leads": len(histories),
        "duplicates_merged": attached,
        "possible_duplicates": possible,
        "unclaimed": waiting,
        "escalations": escalations,
        "speed": {
            "claim": {"business": summary(claim_business), "wall": summary(claim_wall)},
            "contact": {"business": summary(contact_business), "wall": summary(contact_wall)},
        },
        "followups": {"on_time": timely, "total": followups, "rate": timely / followups},
        "voice": {"count": voice, "total": contacts, "rate": voice / contacts},
        "sources": conversion(source_leads, source_wins, {}),
        "teams": conversion(
            team_leads,
            team_wins,
            {"": "Unassigned", **{slug: team.name for slug, team in teams.items()}},
        ),
        "lost_reasons": dict(losses),
    }


@pytest.fixture(
    scope="module",
    params=[(DEFAULT_SCRIPT, RESULTS), (WITH_SCRIPT, WITH_RESULTS)],
    ids=["without-queue", "with-firstcall"],
)
def replayed(
    request: pytest.FixtureRequest,
) -> Iterator[tuple[sessionmaker[Session], uuid.UUID, Path]]:
    name = "custom-replay-company"
    script, saved_report = request.param
    with throwaway_database(server_url()) as sessions:
        with pytest.MonkeyPatch.context() as env:
            env.setenv(
                "FIRSTCALL_DATABASE_URL",
                sessions.kw["bind"].url.render_as_string(hide_password=False),
            )
            runner = CliRunner()
            company = seed(sessions, demo_timing=True)
            with sessions.begin() as db:
                db.get_one(Org, company).slug = name
            first = runner.invoke(
                app, ["demo", "replay", "--company", name, "--script", str(script)]
            )
            assert first.exit_code == 0, first.output or first.exception
            args = [] if script == DEFAULT_SCRIPT else ["--script", str(script)]
            second = runner.invoke(app, ["demo", "replay", *args])
            assert second.exit_code == 0, second.output or second.exception
        assert first.stdout == second.stdout == saved_report.read_text()
        yield sessions, company, saved_report


def test_f41_all_dashboard_figures_match_the_event_history(
    replayed: tuple[sessionmaker[Session], uuid.UUID, Path],
) -> None:
    sessions, company, saved_report = replayed
    from firstcall.board.dashboard import report

    with sessions() as db:
        numbers = from_events(db, company)
        assert numbers == report(db, company)
        assert numbers == json.loads(saved_report.read_text())["metrics"]
        assert not db.scalar(select(Alert.id).where(Alert.org_id == company).limit(1))
        assert all(numbers[key] > 0 for key in ("duplicates_merged", "unclaimed", "escalations"))
        assert 0 < numbers["voice"]["count"] < numbers["voice"]["total"]
        if saved_report == RESULTS:
            assert 0 < numbers["followups"]["on_time"] < numbers["followups"]["total"]
        else:
            assert numbers["followups"]["on_time"] == 0 < numbers["followups"]["total"]

        unassigned = next(team["leads"] for team in numbers["teams"] if team["key"] == "")
        unassigned_alerts = list(
            db.scalars(
                select(LeadEvent.lead_id).where(
                    LeadEvent.org_id == company,
                    LeadEvent.type == "lead.escalated",
                    LeadEvent.payload["level"].as_string() == UNASSIGNED,
                )
            )
        )
        assert len(unassigned_alerts) == len(set(unassigned_alerts)) == unassigned


def test_public_scripts_keep_inputs_fixed_and_improve_team_follow_through() -> None:
    before = load_script(DEFAULT_SCRIPT)
    after = load_script(WITH_SCRIPT)
    assert before.model_dump(exclude={"salespeople"}) == after.model_dump(exclude={"salespeople"})
    behavior = {"claim_minutes", "claim_rate", "contact_minutes", "contact_rate"}
    assert [p.model_dump(exclude=behavior) for p in before.salespeople] == [
        p.model_dump(exclude=behavior) for p in after.salespeople
    ]

    slow = json.loads(RESULTS.read_text())["metrics"]
    fast = json.loads(WITH_RESULTS.read_text())["metrics"]
    assert slow["leads"] == fast["leads"] == 385
    for group in ("sources", "teams"):
        assert {row["key"]: row["leads"] for row in slow[group]} == {
            row["key"]: row["leads"] for row in fast[group]
        }
    unassigned = next(row["leads"] for row in slow["teams"] if row["key"] == "")
    assert slow["unclaimed"] - unassigned >= 25
    assert 0 <= fast["unclaimed"] - unassigned <= 3
    assert fast["speed"]["claim"]["wall"]["p90"] <= 3
    assert fast["speed"]["contact"]["wall"]["median"] <= 15
    assert (
        fast["speed"]["contact"]["wall"]["median"] * 10 < slow["speed"]["contact"]["wall"]["median"]
    )
    assert fast["escalations"] - unassigned < (slow["escalations"] - unassigned) / 10


def start_local(app: FastAPI) -> tuple[uvicorn.Server, threading.Thread, str]:
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "the page server did not start"
        time.sleep(0.05)
    return server, thread, f"http://127.0.0.1:{port}"


def test_f42_the_results_and_signed_in_dashboard_show_the_demo_banner(
    replayed: tuple[sessionmaker[Session], uuid.UUID, Path],
    browser: Browser,
) -> None:
    sessions, company, saved_report = replayed
    with sessions.begin() as db:
        accounts.create_user(
            db, company, "leader@firstcall.example", "Demo leader", ["admin"], PASSWORD
        )
    server, thread, base = start_local(create_app(sessions=sessions))
    try:
        context = browser.new_context(base_url=base, viewport={"width": 390, "height": 844})
        page = context.new_page()
        page.goto("/")
        expect(page.locator("h1")).to_have_text("Inbound leads go cold while teams wait.")
        expect(page.locator(".intro h2")).to_have_text("The AI reads. People decide.")
        page.get_by_role("link", name="Compare two scripted sales days").click()
        expect(page).to_have_url(f"{base}/results")
        expect(page.get_by_text(BANNER, exact=True)).to_be_visible()
        comparison = page.get_by_role("table", name="Scripted sales day comparison")
        expect(comparison.get_by_role("columnheader")).to_have_text(
            ["Measure", "Without a shared queue", "With Firstcall"]
        )
        for label, before, after in (
            ("Leads without an owner", "56 of 255", "1 of 255"),
            ("Median time to claim", "25 min", "1.5 min"),
            ("Median time to first contact", "7 hr 50 min", "8.5 min"),
            ("Escalations", "723", "165"),
        ):
            row = comparison.get_by_role("row").filter(has_text=label)
            expect(row.get_by_role("cell")).to_have_text([before, after])
        expect(page.get_by_text("130 leads in each day", exact=False)).to_be_visible()
        expect(page.get_by_text("No real teams were measured.", exact=False)).to_be_visible()
        for day in ("Without a shared queue", "With Firstcall"):
            details = page.locator("details.results-details").filter(
                has_text=f"Full results · {day}"
            )
            details.locator("summary").first.click()
            expect(details.get_by_role("table", name="By source")).to_be_visible()
            details.locator("summary").first.click()
        assert page.evaluate("document.documentElement.scrollWidth") <= 390

        page.goto("/dashboard")
        page.get_by_label("Email").fill("leader@firstcall.example")
        page.get_by_label("Password", exact=True).fill(PASSWORD)
        page.get_by_role("button", name="Sign in").click()
        expect(page).to_have_url(f"{base}/dashboard")
        expect(page.get_by_text("Demo timing", exact=True)).to_be_visible()
        expect(page.get_by_text(BANNER, exact=True)).to_be_visible()
        expect(page.get_by_role("table", name="Scripted sales day comparison")).to_have_count(0)
        expect(page.get_by_role("table", name="By source")).to_be_visible()
        pool = json.loads(saved_report.read_text())["metrics"]["unclaimed"]
        waiting = page.get_by_text("Waiting for an owner", exact=True)
        expect(waiting.locator("xpath=following-sibling::dd")).to_have_text(str(pool))
        page.get_by_text("Wall-clock minutes", exact=True).click()
        expect(page.get_by_role("table", name="Wall-clock minutes")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        assert page.locator(".dashboard-paper").evaluate_all(
            "(panels) => panels.every((panel) => panel.scrollWidth <= panel.clientWidth)"
        )
        context.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)
