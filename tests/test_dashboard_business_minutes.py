"""The dashboard's business-minute speeds count only a team's open hours. A lead that waits
overnight under ordinary hours shows a short business time beside a long wall time, so a
report that read the wall columns for both would be caught here. Demo timing cannot show
this: it is open all day, so its two figures are always equal."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from firstcall.board.dashboard import report
from tests.board_helpers import Board
from tests.conftest import FakeClock

# Monday 2 March 2026, 17:50 in New York: North closes at 18:00 and opens at 09:00.
MONDAY_5_50PM = datetime(2026, 3, 2, 22, 50, tzinfo=UTC)


def test_business_minutes_skip_the_night_a_lead_waited_through(
    sessions: sessionmaker[Session], clock: FakeClock
) -> None:
    clock.current = MONDAY_5_50PM
    board = Board(sessions, clock)
    seller = board.user("seller@larkspur.example", teams={"north": "salesperson"})
    board.user("admin@larkspur.example", ["admin"])
    lead = board.lead("north")
    board.set_lead(lead, arrival_at=MONDAY_5_50PM, pool_since=MONDAY_5_50PM)

    # Claimed at 09:10 on Tuesday: 920 wall minutes, of which 10 + 10 were open.
    clock.current = MONDAY_5_50PM + timedelta(hours=15, minutes=20)
    client = board.signed_in(seller.email)
    assert client.post(f"/api/leads/{lead}/claim").status_code == 200
    # First contact 30 minutes later: 950 wall minutes, 50 open.
    clock.advance(minutes=30)
    called = client.post(
        f"/api/leads/{lead}/notes", json={"text": "Called about the loft.", "action": "call"}
    )
    assert called.status_code == 201, called.text

    org_id = board.org_id
    assert org_id is not None
    with sessions() as db:
        speed = report(db, org_id)["speed"]
    assert speed["claim"]["wall"]["median"] == 920
    assert speed["claim"]["business"]["median"] == 20
    assert speed["contact"]["wall"]["median"] == 950
    assert speed["contact"]["business"]["median"] == 50
    # The page reads the same report.
    shown = board.signed_in("admin@larkspur.example").get("/api/dashboard").json()["metrics"]
    assert shown["speed"] == speed
