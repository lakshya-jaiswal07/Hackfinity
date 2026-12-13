"""Querying SOS messages and moving them through the status lifecycle."""
from collections.abc import Sequence
from typing import Literal, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.auth import CurrentOperator
from app.models import Incident, SosMessage
from app.schemas import STATUS_ORDER, AckOut, AuditOut, MsgType, SightingOut, SosDetailOut, SosOut, Status
from app.services.ack_service import SosNotFound
from app.services.triage_service import triage
from app.services import audit_service


class InvalidTransition(Exception):
    pass


def to_out(db: Session, rows: Sequence[SosMessage], now: int) -> list[SosOut]:
    """Serialize rows, adding incident size, the live triage score and the assigned team."""
    inc_ids = {r.incident_id for r in rows if r.incident_id is not None}
    sizes: dict[int, int] = {}
    if inc_ids:
        sizes = dict(db.execute(select(Incident.id, Incident.report_count).where(Incident.id.in_(inc_ids))).tuples().all())
    from app.services.team_service import refs_for  # team_service imports this module
    teams = refs_for(db, [r.id for r in rows])
    out = []
    for r in rows:
        size = sizes.get(r.incident_id, 1) if r.incident_id is not None else 1
        score, reasons = triage(r, size, now)
        team, assigned_at = teams.get(r.id, (None, None))
        out.append(SosOut.model_validate(r).model_copy(update={
            "incident_size": size, "triage_score": score, "triage_reasons": reasons,
            "team": team, "assigned_at": assigned_at}))
    return out


def list_sos(
    db: Session,
    now: int,
    *,
    type: MsgType | None = MsgType.SOS,
    status: Status | None = None,
    urgency: int | None = None,
    since: int | None = None,
    sort: Literal["urgency", "triage"] = "urgency",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[SosOut], int]:
    """Filtered page of messages and the total number matching.

    sort="urgency": most urgent first, then oldest (done in SQL).
    sort="triage":  highest triage score first (computed per row, then paged).
    `since` filters on server receive time (first_received_at >= since).
    """
    stmt = select(SosMessage)
    if type is not None:
        stmt = stmt.where(SosMessage.type == type.value)
    if status is not None:
        stmt = stmt.where(SosMessage.status == status.value)
    if urgency is not None:
        stmt = stmt.where(SosMessage.urgency == urgency)
    if since is not None:
        stmt = stmt.where(SosMessage.first_received_at >= since)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order = (SosMessage.urgency.is_(None), SosMessage.urgency, SosMessage.created_at, SosMessage.id)
    if sort == "triage":
        items = to_out(db, db.scalars(stmt.order_by(*order)).all(), now)
        items.sort(key=lambda o: (-o.triage_score, o.created_at))
        return items[offset:offset + limit], total
    return to_out(db, db.scalars(stmt.order_by(*order).limit(limit).offset(offset)).all(), now), total


def get_sos_detail(db: Session, sos_id: str, now: int) -> SosDetailOut:
    """One message with its sightings and ACKs. Raises SosNotFound."""
    sos = db.scalar(
        select(SosMessage)
        .where(SosMessage.id == sos_id.lower())
        .options(selectinload(SosMessage.sightings), selectinload(SosMessage.acks))
    )
    if sos is None:
        raise SosNotFound(sos_id)
    base = to_out(db, [sos], now)[0]
    return SosDetailOut(
        **base.model_dump(),
        sightings=[SightingOut.model_validate(s) for s in sos.sightings],
        acks=[AckOut.model_validate(a) for a in sos.acks],
        history=[AuditOut.model_validate(e) for e in audit_service.for_sos(db, sos.id, sos.incident_id)],
    )


def change_status(db: Session, sos_id: str, new: Status, now: int, actor: Optional[CurrentOperator] = None) -> SosMessage:
    """Move an SOS forward in open -> acknowledged -> dispatched -> resolved.

    Forward skips are allowed; moving backwards or staying put raises
    InvalidTransition.
    """
    sos = db.get(SosMessage, sos_id.lower())
    if sos is None:
        raise SosNotFound(sos_id)
    current = Status(sos.status)
    if STATUS_ORDER[new] <= STATUS_ORDER[current]:
        raise InvalidTransition(f"cannot change status from {current.value} to {new.value}")
    sos.status = new.value
    sos.updated_at = now
    if actor is not None:
        audit_service.record(db, actor, "sos.status", now, target_type="sos", target_id=sos.id,
                             detail={"from": current.value, "to": new.value})
    db.commit()
    return sos
