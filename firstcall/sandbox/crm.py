"""What a CRM would receive for a lead, built from the lead's events. The demo only shows it;
nothing here sends anything.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from firstcall.db import Lead, LeadEvent, Team, User

# A CRM tracks a deal through stages; these are the board's lead states in those words.
STAGES = {
    "pool": "New",
    "owned": "Working",
    "nurture": "Nurture",
    "won": "Won",
    "lost": "Lost",
    "not_real": "Not a real lead",
}
# The payload keys that name the person who acted, most specific first.
ACTOR_KEYS = ("by", "logged_by", "owner_id")
DETAIL_KEYS = ("kind", "outcome", "reason", "level")


def crm_record(db: Session, lead: Lead) -> dict[str, Any]:
    history = list(
        db.scalars(select(LeadEvent).where(LeadEvent.lead_id == lead.id).order_by(LeadEvent.seq))
    )
    names = {
        str(user_id): name
        for user_id, name in db.execute(
            select(User.id, User.name).where(User.org_id == lead.org_id)
        )
    }
    team = db.get(Team, lead.team_id) if lead.team_id else None
    activities = []
    for event in history:
        activity: dict[str, Any] = {"type": event.type, "at": event.created_at.isoformat()}
        actor = next((str(event.payload[k]) for k in ACTOR_KEYS if event.payload.get(k)), None)
        if actor in names:
            activity["by"] = names[actor]
        for key in DETAIL_KEYS:
            if event.payload.get(key) is not None:
                activity[key] = event.payload[key]
        activities.append(activity)
    return {
        "lead_id": str(lead.id),
        "contact": {"name": lead.name, "email": lead.email, "phone": lead.phone},
        "deal": {
            "stage": STAGES.get(lead.state, lead.state),
            "listing": lead.item,
            "team": team.name if team else None,
            "owner": names.get(str(lead.owner_id)) if lead.owner_id else None,
            "created_at": lead.arrival_at.isoformat(),
        },
        "activities": activities,
    }
