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
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from firstcall.api import create_app
from firstcall.board import accounts
from firstcall.cli import app
from firstcall.core.escalation import UNASSIGNED
from firstcall.db import Alert, Followup, Lead, LeadEvent, Message, Org, Source, Team
from firstcall.demo.replay import DEFAULT_SCRIPT, Salesperson, Script, load_script, replay
from firstcall.evaluation.run import throwaway_database
from firstcall.pipeline.process import process
from firstcall.seed import seed
from tests.board_helpers import PASSWORD, Board
from tests.conftest import FakeClock, server_url
from tests.test_front_page import _free_port
from tests.test_front_page import browser as browser

BANNER = "Demo data: scripted salespeople, not real work"
RESULTS = Path("web/src/front/replay-results.json")
WITH_SCRIPT = DEFAULT_SCRIPT.with_name("replay-with-firstcall.yaml")
WITH_RESULTS = RESULTS.with_name("replay-with-firstcall.json")


def test_replay_history_api_uses_the_scripted_action_times(
    sessions: sessionmaker[Session],
    clock: FakeClock,
) -> None:
    company = seed(sessions, demo_timing=True)
    start = datetime(2026, 3, 2, 12, tzinfo=UTC)
    script = Script(
        start=start,
        arrival_seconds=54,
        followup_minutes=[22],
        salespeople=[
            Salesperson(
                name="Avery",
                claim_minutes=20,
                contact_minutes=5,
                contact_rate=1,
                outcome_mix={"won": 1},
            )
        ],
    )
    rows = [
        {
            "id": f"history-{name}",
            "source": "site-form",
            "body": json.dumps({"name": name, "listing": listing, "message": "Is it available?"}),
            "content_type": "application/json",
            "headers": {},
        }
        for name, listing in (("Jamie Reed", "Cedar Point Lofts"), ("Morgan West", ""))
    ]
    replay(sessions, "larkspur", script, rows, seed=11)

    board = Board(sessions, clock)
    admin = board.user("history@firstcall.example", roles=["admin"])
    client = board.signed_in(admin.email)
    with sessions() as db:
        lead_ids = {
            lead.name: lead.id for lead in db.scalars(select(Lead).where(Lead.org_id == company))
        }
    expected = {
        "Jamie Reed": [
            ("lead.created", 0),
            ("lead.escalated", 900),
            ("lead.escalated", 900),
            ("lead.claimed", 1200),
            ("followup.created", 1320),
            ("note.added", 1500),
            ("contact.logged", 1500),
            ("followup.done", 1500),
            ("lead.outcome", 2700),
        ],
        "Morgan West": [("lead.created", 54), ("lead.escalated", 900)],
    }
    for name, actions in expected.items():
        detail = client.get(f"/api/leads/{lead_ids[name]}")
        assert detail.status_code == 200, detail.text
        assert [
            (event["type"], datetime.fromisoformat(event["at"]))
            for event in detail.json()["events"]
        ] == [(kind, start + timedelta(seconds=offset)) for kind, offset in actions]

    message_id = board.pipe.form(
        "site-form",
        {"name": "Taylor Brooks", "listing": "Cedar Point Lofts"},
    )
    with sessions.begin() as db:
        database_time = db.scalar(select(func.now()))
        assert process(db, message_id, clock) == "lead_created"
        lead_id = db.get_one(Message, message_id).lead_id
        assert database_time is not None
        assert database_time != clock.now()
    detail = client.get(f"/api/leads/{lead_id}")
    assert detail.status_code == 200, detail.text
    assert datetime.fromisoformat(detail.json()["events"][0]["at"]) == database_time


def clock_minutes(start: datetime, end: datetime, zone: str) -> float:
    local = ZoneInfo(zone)
    day = start.astimezone(local).date()
    final = end.astimezone(local).date()
    seconds = 0.0
    while day <= final:
        opening = datetime.combine(day, local_time(0), local).astimezone(UTC)
        closing = datetime.combine(day, local_time(23, 59, 59, 999999), local).astimezone(UTC)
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
    listing_teams = {listing: team.slug for team in teams.values() for listing in team.items}
    leads = {lead.id: lead for lead in db.scalars(select(Lead).where(Lead.org_id == company))}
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
        assert first_message.extracted is not None
        item = first_message.extracted["item"]
        assert item in listing_teams or first_message.extracted["team_hint"] is None
        assert team == listing_teams.get(item, "")
        assert leads[created.lead_id].team_id == (teams[team].id if team else None)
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
                    first_claim = first_claim or event.created_at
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
                    closed_date = event.created_at.astimezone(ZoneInfo(zone)).date()
                    timely += closed_date <= due_dates[event.payload["followup_id"]]
                case "note.added":
                    if event.payload["source"] == "voice":
                        memos.add(event.payload["note_id"])
                case "contact.logged":
                    contacts += 1
                    voice += event.payload["note_id"] in memos
                    calls.append(event.created_at)

        if not team:
            assert state == "pool"
            assert not any(event.type in {"lead.placed", "lead.moved_team"} for event in history)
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
            assert numbers["followups"]["total"] == 51
            assert Counter(
                db.scalars(
                    select(Followup.state).where(
                        Followup.org_id == company, Followup.state != "cancelled"
                    )
                )
            ) == {"open": 51}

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
        unassigned_leads = set(
            db.scalars(select(Lead.id).where(Lead.org_id == company, Lead.team_id.is_(None)))
        )
        assert set(unassigned_alerts) == unassigned_leads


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
        expect(comparison).to_be_visible()
        assert comparison.evaluate("(table) => Number(getComputedStyle(table).opacity)") > 0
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
        source_counts = {
            "Without a shared queue": [
                ["47", "6", "12.8%"],
                ["274", "19", "6.9%"],
                ["18", "2", "11.1%"],
                ["46", "4", "8.7%"],
            ],
            "With Firstcall": [
                ["47", "9", "19.1%"],
                ["274", "30", "10.9%"],
                ["18", "3", "16.7%"],
                ["46", "8", "17.4%"],
            ],
        }
        for day, figures in source_counts.items():
            details = page.locator("details.results-details").filter(
                has_text=f"Full results · {day}"
            )
            details.locator("summary").first.click()
            sources = details.get_by_role("table", name="By source")
            expect(sources).to_be_visible()
            names = ["Phone call", "Email", "Partner form", "Web form"]
            expect(sources.get_by_role("rowheader")).to_have_text(names)
            for name, counts in zip(names, figures, strict=True):
                row = sources.get_by_role("row").filter(
                    has=page.get_by_role("rowheader", name=name, exact=True)
                )
                expect(row.get_by_role("cell")).to_have_text(counts)
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        assert page.locator(".results-details[open] .dashboard-paper").evaluate_all(
            "(panels) => panels.every((panel) => panel.scrollWidth <= panel.clientWidth)"
        )
        for summary in page.locator("details.results-details > summary").all():
            summary.click()
        assert page.evaluate("document.documentElement.scrollWidth") <= 390

        page.goto("/dashboard")
        page.get_by_label("Email").fill("leader@firstcall.example")
        page.get_by_label("Password", exact=True).fill(PASSWORD)
        page.get_by_role("button", name="Sign in").click()
        expect(page).to_have_url(f"{base}/dashboard")
        expect(page.get_by_text("Demo timing", exact=True)).to_be_visible()
        expect(page.get_by_text(BANNER, exact=True)).to_be_visible()
        for day in source_counts:
            expect(page.get_by_text(day, exact=True)).to_have_count(0)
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
