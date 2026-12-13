"""Builds live-feed events after state changes and publishes them to the hub.

Event shapes (see docs/API_CONTRACT.md, "Live feed"):
    {"type": "sos.upsert",  "items": [SosOut, ...]}
    {"type": "ack.created", "item": AckOut}
    {"type": "stats",       "item": StatsOut}
    {"type": "teams",       "items": [TeamOut, ...]}   (a team was added or edited)
    {"type": "demo.step" | "demo.done" | "reset", ...}   (demo mode)
"""
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.live import LiveHub, hub as default_hub
from app.models import Ack, SosMessage
from app.schemas import AckOut
from app.services.sos_service import to_out
from app.services.stats_service import get_stats


def publish_sos_changed(db: Session, ids: Iterable[str], now: int, hub: LiveHub = default_hub) -> None:
    """Publish the current state of the given messages, followed by fresh stats.

    All other reports of the same incidents are included too: their incident size
    and triage score change when a new report joins.
    """
    unique = list(dict.fromkeys(ids))
    if not unique or hub.subscriber_count == 0:
        return
    rows = list(db.scalars(select(SosMessage).where(SosMessage.id.in_(unique))))
    inc_ids = {r.incident_id for r in rows if r.incident_id is not None}
    if inc_ids:
        seen = {r.id for r in rows}
        rows += [s for s in db.scalars(select(SosMessage).where(SosMessage.incident_id.in_(inc_ids)))
                 if s.id not in seen]
    hub.publish({"type": "sos.upsert", "items": [o.model_dump(mode="json") for o in to_out(db, rows, now)]})
    publish_stats(db, hub)


def publish_ack_created(db: Session, acks: Iterable[Ack], now: int, hub: LiveHub = default_hub) -> None:
    """Publish new ACKs plus the (possibly status-changed) SOS they belong to."""
    acks = list(acks)
    if not acks or hub.subscriber_count == 0:
        return
    for ack in acks:
        hub.publish({"type": "ack.created", "item": AckOut.model_validate(ack).model_dump(mode="json")})
    publish_sos_changed(db, [a.ack_for for a in acks], now, hub)


def publish_stats(db: Session, hub: LiveHub = default_hub) -> None:
    hub.publish({"type": "stats", "item": get_stats(db).model_dump(mode="json")})


def publish_teams(db: Session, hub: LiveHub = default_hub) -> None:
    """Publish the full team list (names, duty, workload) after a team is added or edited."""
    if hub.subscriber_count == 0:
        return
    from app.services.team_service import list_teams  # team_service -> sos_service -> (this module's imports)
    hub.publish({"type": "teams", "items": [t.model_dump(mode="json") for t in list_teams(db)]})
