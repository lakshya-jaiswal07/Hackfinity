"""Acknowledgements: created by the control room, delivered to the mesh via /sync.
Every ACK is signed by the server so phones can reject forged ones."""
import uuid
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import security
from app.auth import CurrentOperator
from app.config import get_settings
from app.models import Ack, SosMessage
from app.schemas import STATUS_ORDER, Status
from app.services import audit_service

HOUR_MS = 3_600_000


class SosNotFound(Exception):
    pass


def build_ack(db: Session, sos: SosMessage, responder: str, message: str, now: int) -> Ack:
    """Create (without committing) a signed ACK; moves an "open" SOS to "acknowledged".
    Status never moves backwards."""
    ack = Ack(
        id=str(uuid.uuid4()),
        ack_for=sos.id,
        responder=responder,
        message=message,
        created_at=now,
        expires_at=now + get_settings().ack_ttl_hours * HOUR_MS,
    )
    ack.signature = security.sign(security.server_key(), security.canonical(security.ack_fields({
        "id": ack.id, "ack_for": ack.ack_for, "responder": responder, "message": message,
        "created_at": ack.created_at, "expires_at": ack.expires_at,
    })))
    db.add(ack)
    if STATUS_ORDER[Status(sos.status)] < STATUS_ORDER[Status.ACKNOWLEDGED]:
        sos.status = Status.ACKNOWLEDGED.value
    sos.updated_at = now
    return ack


def create_ack(db: Session, sos_id: str, responder: str, message: str, now: int,
               actor: Optional[CurrentOperator] = None) -> Ack:
    """Acknowledge one SOS (logged as `actor`'s action). Raises SosNotFound."""
    sos = db.get(SosMessage, sos_id)
    if sos is None:
        raise SosNotFound(sos_id)
    ack = build_ack(db, sos, responder, message, now)
    if actor is not None:
        audit_service.record(db, actor, "sos.ack", now, target_type="sos", target_id=sos.id,
                             detail={"responder": responder, "message": message})
    db.commit()
    return ack


def acks_since(db: Session, last_ack_sync: int | None, now: int) -> list[Ack]:
    """Live ACKs in the half-open window [last_ack_sync, now), oldest first.

    The gateway stores the returned `server_time` (== now) and sends it back as
    `last_ack_sync` next time, so consecutive windows tile without gaps or overlap.
    """
    stmt = select(Ack).where(Ack.created_at < now, Ack.expires_at > now)
    if last_ack_sync is not None:
        stmt = stmt.where(Ack.created_at >= last_ack_sync)
    return list(db.scalars(stmt.order_by(Ack.created_at, Ack.id)))
