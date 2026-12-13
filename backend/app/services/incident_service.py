"""Incidents: merge SOS reports from the same place and time into one incident.

When several people report the same collapsed building, the control room should
see ONE incident with 3 reports, not 3 unrelated pins. A new SOS joins the nearest
active incident within INCIDENT_RADIUS_M (default 150 m) whose reports are within
INCIDENT_WINDOW_MS (default 2 h); otherwise it starts a new incident.
"""
import math
from typing import Optional

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.auth import CurrentOperator
from app.config import get_settings
from app.models import Ack, Incident, SosMessage
from app.schemas import STATUS_ORDER, IncidentOut, Status
from app.services.ack_service import build_ack
from app.services.sos_service import InvalidTransition
from app.services.triage_service import triage
from app.services import audit_service

EARTH_RADIUS_M = 6_371_000.0


class IncidentNotFound(Exception):
    pass


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def assign_incident(db: Session, sos: SosMessage, now: int) -> Incident:
    """Attach a newly inserted SOS to an incident (creating one if needed)."""
    s = get_settings()
    radius, window = s.incident_radius_m, s.incident_window_ms
    dlat = radius / 111_320
    dlng = radius / (111_320 * max(math.cos(math.radians(sos.lat)), 0.01))
    has_unresolved = exists().where(SosMessage.incident_id == Incident.id, SosMessage.status != "resolved")
    candidates = db.scalars(
        select(Incident).where(
            Incident.lat.between(sos.lat - dlat, sos.lat + dlat),
            Incident.lng.between(sos.lng - dlng, sos.lng + dlng),
            Incident.last_report_at >= sos.created_at - window,
            Incident.first_report_at <= sos.created_at + window,
            has_unresolved,
        )
    ).all()
    best, best_d = None, radius
    for inc in candidates:
        d = haversine_m(sos.lat, sos.lng, inc.lat, inc.lng)
        if d <= best_d:
            best, best_d = inc, d

    if best is None:
        best = Incident(lat=sos.lat, lng=sos.lng, report_count=1, first_report_at=sos.created_at,
                        last_report_at=sos.created_at, created_at=now)
        db.add(best)
        db.flush()
    else:
        n = best.report_count
        best.lat = (best.lat * n + sos.lat) / (n + 1)
        best.lng = (best.lng * n + sos.lng) / (n + 1)
        best.report_count = n + 1
        best.first_report_at = min(best.first_report_at, sos.created_at)
        best.last_report_at = max(best.last_report_at, sos.created_at)
    sos.incident_id = best.id
    return best


def _members(db: Session, incident_ids: list[int]) -> dict[int, list[SosMessage]]:
    out: dict[int, list[SosMessage]] = {i: [] for i in incident_ids}
    if incident_ids:
        for s in db.scalars(select(SosMessage).where(SosMessage.incident_id.in_(incident_ids))
                            .order_by(SosMessage.created_at)):
            out[s.incident_id].append(s)
    return out


def _to_out(inc: Incident, members: list[SosMessage], now: int) -> IncidentOut:
    counts = {st.value: 0 for st in Status}
    for m in members:
        counts[m.status] += 1
    least = min((Status(m.status) for m in members), key=STATUS_ORDER.__getitem__)
    needs = sorted({n for m in members for n in (m.needs or [])})
    return IncidentOut(
        id=inc.id, lat=inc.lat, lng=inc.lng, report_count=len(members),
        people_reported=sum(m.people_count for m in members),
        max_urgency=min(m.urgency if m.urgency is not None else 2 for m in members),
        needs=needs, status=least, status_counts=counts,
        first_report_at=inc.first_report_at, last_report_at=inc.last_report_at,
        triage_score=max(triage(m, len(members), now)[0] for m in members),
        sos_ids=[m.id for m in members],
    )


def list_incidents(db: Session, now: int, min_reports: int = 2, include_resolved: bool = False,
                   limit: int = 200) -> list[IncidentOut]:
    """Incidents (most recent first) with aggregates over their reports."""
    incs = db.scalars(select(Incident).where(Incident.report_count >= min_reports)
                      .order_by(Incident.last_report_at.desc()).limit(limit)).all()
    members = _members(db, [i.id for i in incs])
    out = [_to_out(i, members[i.id], now) for i in incs if members[i.id]]
    return out if include_resolved else [o for o in out if o.status != Status.RESOLVED]


def get_incident(db: Session, incident_id: int, now: int) -> IncidentOut:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise IncidentNotFound(incident_id)
    return _to_out(inc, _members(db, [inc.id])[inc.id], now)


def ack_incident(db: Session, incident_id: int, responder: str, message: str, now: int,
                 actor: Optional[CurrentOperator] = None) -> list[Ack]:
    """Send the same ACK to every unresolved report of the incident (one click for everyone)."""
    if db.get(Incident, incident_id) is None:
        raise IncidentNotFound(incident_id)
    targets = [m for m in _members(db, [incident_id])[incident_id] if m.status != "resolved"]
    acks = [build_ack(db, m, responder, message, now) for m in targets]
    if actor is not None:
        audit_service.record(db, actor, "incident.ack", now, target_type="incident", target_id=incident_id,
                             detail={"responder": responder, "message": message, "reports": len(acks)})
    db.commit()
    return acks


def set_incident_status(db: Session, incident_id: int, new: Status, now: int,
                        actor: Optional[CurrentOperator] = None) -> list[SosMessage]:
    """Move every report forward to `new` (reports already at/after it are left alone)."""
    if db.get(Incident, incident_id) is None:
        raise IncidentNotFound(incident_id)
    changed = []
    for m in _members(db, [incident_id])[incident_id]:
        if STATUS_ORDER[new] > STATUS_ORDER[Status(m.status)]:
            m.status = new.value
            m.updated_at = now
            changed.append(m)
    if not changed:
        raise InvalidTransition(f"all reports are already {new.value} or further")
    if actor is not None:
        audit_service.record(db, actor, "incident.status", now, target_type="incident", target_id=incident_id,
                             detail={"to": new.value, "reports": len(changed)})
    db.commit()
    return changed
