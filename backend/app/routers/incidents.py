from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.clock import now_ms
from app.db import get_db
from app.schemas import AckCreate, AckOut, IncidentOut, StatusUpdate
from app.services import incident_service
from app.services.events import publish_ack_created, publish_sos_changed
from app.services.incident_service import IncidentNotFound
from app.services.sos_service import InvalidTransition

router = APIRouter(prefix="/incidents", tags=["incidents"])


def _not_found(incident_id: int) -> HTTPException:
    return HTTPException(status_code=404, detail=f"incident {incident_id} not found")


@router.get("", response_model=list[IncidentOut])
def list_incidents(
    min_reports: int = Query(2, ge=1),
    include_resolved: bool = False,
    db: Session = Depends(get_db),
    now: int = Depends(now_ms),
) -> list[IncidentOut]:
    return incident_service.list_incidents(db, now, min_reports=min_reports, include_resolved=include_resolved)


@router.get("/{incident_id}", response_model=IncidentOut)
def get_incident(incident_id: int, db: Session = Depends(get_db), now: int = Depends(now_ms)) -> IncidentOut:
    try:
        return incident_service.get_incident(db, incident_id, now)
    except IncidentNotFound:
        raise _not_found(incident_id)


@router.post("/{incident_id}/ack", response_model=list[AckOut], status_code=201)
def ack_incident(incident_id: int, body: AckCreate, db: Session = Depends(get_db),
                 now: int = Depends(now_ms)) -> list[AckOut]:
    """One ACK to every unresolved report in the incident."""
    try:
        acks = incident_service.ack_incident(db, incident_id, body.responder, body.message, now)
    except IncidentNotFound:
        raise _not_found(incident_id)
    publish_ack_created(db, acks, now)
    return [AckOut.model_validate(a) for a in acks]


@router.patch("/{incident_id}/status", response_model=IncidentOut)
def set_status(incident_id: int, body: StatusUpdate, db: Session = Depends(get_db),
               now: int = Depends(now_ms)) -> IncidentOut:
    """Move every report forward to the given status (never backwards)."""
    try:
        changed = incident_service.set_incident_status(db, incident_id, body.status, now)
    except IncidentNotFound:
        raise _not_found(incident_id)
    except InvalidTransition as e:
        raise HTTPException(status_code=409, detail=str(e))
    publish_sos_changed(db, [m.id for m in changed], now)
    return incident_service.get_incident(db, incident_id, now)
