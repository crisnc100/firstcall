from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from firstcall.board.escalate import escalate
from firstcall.db import Escalation, Lead, Org, Team
from firstcall.seed import seed
from tests.board_helpers import Board
from tests.conftest import FakeClock


def test_dashboard_is_limited_to_the_company_and_teams_led(
    sessions: sessionmaker[Session],
    clock: FakeClock,
) -> None:
    board = Board(sessions, clock)
    board.user("admin@larkspur.example", ["admin"])
    board.user("lead@larkspur.example", ["monitor"], {"north": "team_lead", "south": "salesperson"})
    board.user("monitor@larkspur.example", ["monitor"])
    board.user("seller@larkspur.example", teams={"north": "salesperson"})
    north = board.lead("north")
    board.lead("south")
    board.lead(None)
    other = board.lead("east")
    with sessions.begin() as db:
        other_org = Org(slug="other", name="Other")
        db.add(other_org)
        db.flush()
        db.get_one(Lead, other).org_id = other_org.id

    assert board.client().get("/api/dashboard").status_code == 401
    for role in ("seller", "monitor"):
        assert board.signed_in(f"{role}@larkspur.example").get("/api/dashboard").status_code == 403
    team = board.signed_in("lead@larkspur.example").get("/api/dashboard")
    assert team.headers["cache-control"] == "no-store"
    assert team.json()["metrics"]["leads"] == 1
    assert [row["key"] for row in team.json()["metrics"]["teams"]] == ["north"]
    assert team.json()["metrics"]["followups"] == {"on_time": 0, "total": 0, "rate": None}
    admin = board.signed_in("admin@larkspur.example").get("/api/dashboard").json()
    assert admin["metrics"]["leads"] == 3
    assert admin["banner"] is None

    with sessions.begin() as db:
        db.get_one(Lead, north).deleted_at = clock.now()
    assert (
        board.signed_in("lead@larkspur.example").get("/api/dashboard").json()["metrics"]["leads"]
        == 0
    )


def test_demo_timing_runs_at_night_on_sunday(
    sessions: sessionmaker[Session],
    clock: FakeClock,
) -> None:
    board = Board(sessions, clock)
    demo = seed(sessions, demo_timing=True)
    seed(sessions)
    with sessions() as db:
        team = db.get_one(Team, board.teams["north"])
        assert team.business_hours["open"] == "00:00"
        assert team.business_hours["close"] == "23:59:59.999999"
        assert len(team.business_hours["days"]) == 7
        assert db.get_one(Org, demo).demo_timing
    board.user("lead@larkspur.example", ["admin"], {"north": "team_lead"})
    assigned = board.lead("north")
    unassigned = board.lead(None)
    start = datetime(2026, 3, 2, 2, 0, tzinfo=UTC)
    for lead in (assigned, unassigned):
        board.set_lead(lead, arrival_at=start, pool_since=start)
    clock.current = start
    client = board.signed_in("lead@larkspur.example")
    assert client.get("/api/session").json()["demo_timing"]
    for seconds, fired in [(89, 0), (90, 2), (240, 1)]:
        clock.current = start + timedelta(seconds=seconds)
        assert escalate(sessions, clock) == fired
        for lead in (assigned, unassigned):
            result = client.get(f"/api/leads/{lead}").json()
            assert result["thresholds"] == {"late": 1.5, "very_late": 4}
            assert result["wait_business_minutes"] == (1.4 if seconds == 89 else seconds / 60)
    with sessions() as db:
        assert set(db.scalars(select(Escalation.level))) == {
            "team_unclaimed",
            "team_still_unclaimed",
            "unassigned_still",
        }


def test_completed_followup_keeps_the_original_teams_due_date_after_a_move(
    sessions: sessionmaker[Session],
    clock: FakeClock,
) -> None:
    from firstcall.board.followups import run_nightly

    board = Board(sessions, clock)
    board.user("admin@larkspur.example", ["admin"])
    board.user("seller@larkspur.example", teams={"north": "salesperson"})
    admin = board.signed_in("admin@larkspur.example")
    seller = board.signed_in("seller@larkspur.example")
    lead = board.lead("north")
    board.set_lead(lead, arrival_at=clock.now(), pool_since=clock.now())
    assert seller.post(f"/api/leads/{lead}/claim").status_code == 200
    assert run_nightly(sessions, clock)["opened"] == 1

    # Tuesday in New York, Monday in Denver.
    clock.current = datetime(2026, 3, 3, 5, 30, tzinfo=UTC)
    assert (
        seller.post(
            f"/api/leads/{lead}/notes", json={"text": "Called the buyer.", "action": "call"}
        ).status_code
        == 201
    )
    assert (
        admin.post(
            f"/api/leads/{lead}/move", json={"team_id": str(board.teams["west"])}
        ).status_code
        == 200
    )
    result = admin.get("/api/dashboard").json()["metrics"]
    assert result["followups"] == {"on_time": 0, "total": 1, "rate": 0.0}
    assert [row["key"] for row in result["teams"]] == ["west"]
