from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth import CurrentOperator, require_dispatcher
from app.clock import now_ms
from app.db import get_db
from app.schemas import AckCreate, AckOut, AssignIn, MsgType, SosDetailOut, SosOut, SosPage, Status, StatusUpdate
from app.services import ack_service, sos_service, team_service
from app.services.ack_service import SosNotFound
from app.services.events import publish_ack_created, publish_sos_changed
from app.services.sos_service import InvalidTransition
from app.services.team_service import TeamConflict, TeamNotFound

router = APIRouter(prefix="/sos", tags=["sos"])


def _not_found(sos_id: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"SOS {sos_id} not found")


@router.get("", response_model=SosPage)
def list_sos(
    status: Optional[Status] = None,
    urgency: Optional[int] = Query(None, ge=0, le=2),
    since: Optional[int] = Query(None, ge=0, description="first_received_at >= since (epoch ms)"),
    type: Literal["SOS", "STATUS", "ALL"] = "SOS",
    sort: Literal["urgency", "triage"] = "urgency",
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    now: int = Depends(now_ms),
) -> SosPage:
    items, total = sos_service.list_sos(
        db, now, type=None if type == "ALL" else MsgType(type), status=status, urgency=urgency,
        since=since, sort=sort, limit=limit, offset=offset,
    )
    return SosPage(items=items, total=total, limit=limit, offset=offset)


@router.get("/{sos_id}", response_model=SosDetailOut)
def get_sos(sos_id: str, db: Session = Depends(get_db), now: int = Depends(now_ms)) -> SosDetailOut:
    try:
        return sos_service.get_sos_detail(db, sos_id, now)
    except SosNotFound:
        raise _not_found(sos_id)


@router.post("/{sos_id}/ack", response_model=AckOut, status_code=201)
def ack_sos(sos_id: str, body: AckCreate, op: CurrentOperator = Depends(require_dispatcher),
            db: Session = Depends(get_db), now: int = Depends(now_ms)) -> AckOut:
    try:
        ack = ack_service.create_ack(db, sos_id.lower(), body.responder, body.message, now, actor=op)
    except SosNotFound:
        raise _not_found(sos_id)
    publish_ack_created(db, [ack], now)
    return AckOut.model_validate(ack)


@router.patch("/{sos_id}/status", response_model=SosOut)
def update_status(sos_id: str, body: StatusUpdate, op: CurrentOperator = Depends(require_dispatcher),
                  db: Session = Depends(get_db), now: int = Depends(now_ms)) -> SosOut:
    try:
        sos = sos_service.change_status(db, sos_id, body.status, now, actor=op)
    except SosNotFound:
        raise _not_found(sos_id)
    except InvalidTransition as e:
        raise HTTPException(status_code=409, detail=str(e))
    publish_sos_changed(db, [sos.id], now)
    return sos_service.to_out(db, [sos], now)[0]


@router.post("/{sos_id}/assign", response_model=SosOut)
def assign_team(sos_id: str, body: AssignIn, op: CurrentOperator = Depends(require_dispatcher),
                db: Session = Depends(get_db), now: int = Depends(now_ms)) -> SosOut:
    """Send a rescue team (moves the report to dispatched; `message` also goes to the person as a
    signed ACK from the team). `team_id: null` takes the team off. 409: off duty, already that
    team, or the report is resolved."""
    try:
        sos, acks = team_service.assign_sos(db, op, sos_id, body.team_id, body.message, now)
    except SosNotFound:
        raise _not_found(sos_id)
    except TeamNotFound:
        raise HTTPException(status_code=404, detail=f"team {body.team_id} not found")
    except (TeamConflict, InvalidTransition) as e:
        raise HTTPException(status_code=409, detail=str(e))
    publish_ack_created(db, acks, now)
    publish_sos_changed(db, [sos.id], now)
    return sos_service.to_out(db, [sos], now)[0]
