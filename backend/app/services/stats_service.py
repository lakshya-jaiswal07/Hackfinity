"""Aggregate numbers for the control-room dashboard."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Ack, Incident, Sighting, SosMessage
from app.schemas import MsgType, Status, StatsOut


def get_stats(db: Session) -> StatsOut:
    """Counts by status/urgency, people affected and avg hops, over SOS messages only."""
    is_sos = SosMessage.type == MsgType.SOS.value
    by_status = {s.value: 0 for s in Status}
    for status, n in db.execute(select(SosMessage.status, func.count()).where(is_sos).group_by(SosMessage.status)):
        by_status[status] = n
    by_urgency = {"0": 0, "1": 0, "2": 0}
    for urgency, n in db.execute(select(SosMessage.urgency, func.count()).where(is_sos).group_by(SosMessage.urgency)):
        by_urgency[str(urgency)] = n
    total, people, avg_hops = db.execute(
        select(func.count(), func.coalesce(func.sum(SosMessage.people_count), 0), func.avg(SosMessage.hop_count)).where(is_sos)
    ).one()
    return StatsOut(
        total=total,
        by_status=by_status,
        by_urgency=by_urgency,
        total_people_affected=int(people),
        avg_hop_count=round(float(avg_hops or 0), 2),
        total_sightings=db.scalar(select(func.count()).select_from(Sighting)) or 0,
        total_acks=db.scalar(select(func.count()).select_from(Ack)) or 0,
        incidents=db.scalar(
            select(func.count(func.distinct(Incident.id)))
            .join(SosMessage, SosMessage.incident_id == Incident.id)
            .where(Incident.report_count >= 2, SosMessage.status != "resolved")
        ) or 0,
        verified=db.scalar(select(func.count()).where(is_sos, SosMessage.signature_status == "verified")) or 0,
    )
