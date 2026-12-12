"""Gateway batch upload: validate, dedupe, record sightings, return ACKs."""
import hashlib
import logging
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.config import get_settings
from app.models import Ack, Device, Sighting, SosMessage
from app.schemas import MeshMessageIn, RejectedItem, SyncRequest
from app.services.ack_service import acks_since
from app.services.incident_service import assign_incident

log = logging.getLogger(__name__)


class BatchTooLarge(Exception):
    pass


@dataclass
class SyncResult:
    accepted: list[str] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    rejected: list[RejectedItem] = field(default_factory=list)
    acks: list[Ack] = field(default_factory=list)
    server_time: int = 0
    # For Phase 2 live feed: ids whose row changed (new SOS or new sighting).
    changed_ids: list[str] = field(default_factory=list)


def path_key(relay_path: list[str]) -> str:
    """Stable fingerprint of a relay path, used to dedupe sightings."""
    return hashlib.sha1(">".join(relay_path).encode()).hexdigest()


def _raw_id(raw: Any) -> str | None:
    if isinstance(raw, dict) and isinstance(raw.get("id"), str):
        return raw["id"]
    return None


def _format_errors(e: ValidationError) -> str:
    parts = []
    for err in e.errors()[:3]:
        loc = ".".join(str(p) for p in err["loc"])
        parts.append(f"{loc}: {err['msg']}" if loc else err["msg"])
    return "; ".join(parts)


def _unsealed(raw: Any) -> Any:
    """Phones may encrypt lat/lng/note to the server (`sealed`), so relays can't read them.
    Decrypt here, before validation and the signature check (which covers the plaintext)."""
    if isinstance(raw, dict) and raw.get("sealed") and isinstance(raw.get("id"), str):
        return {**raw, **security.unseal(raw["sealed"], raw["id"])}
    return raw


def _signature_status(db: Session, msg: MeshMessageIn, now: int) -> str:
    """Check the sender's signature, then pin the first key seen for each device:
    a valid signature from a *different* key for a known device is suspicious."""
    status = security.message_signature_status(msg.model_dump(mode="json"))
    if status != "verified":
        return status
    known = db.get(Device, msg.origin_device_id)
    if known is None:
        db.add(Device(device_id=msg.origin_device_id, public_key=msg.public_key, first_seen_at=now))
        return "verified"
    return "verified" if known.public_key == msg.public_key else "key_mismatch"


def _new_sos(msg: MeshMessageIn, gateway: str, now: int) -> SosMessage:
    return SosMessage(
        id=str(msg.id),
        type=msg.type.value,
        ref_id=str(msg.ref_id) if msg.ref_id else None,
        origin_device_id=msg.origin_device_id,
        lat=msg.lat,
        lng=msg.lng,
        accuracy_m=msg.accuracy_m,
        urgency=msg.urgency,
        needs=[n.value for n in msg.needs],
        people_count=msg.people_count,
        note=msg.note,
        created_at=msg.created_at,
        expires_at=msg.expires_at,
        hop_count=msg.hop_count,
        max_hops=msg.max_hops,
        relay_path=list(msg.relay_path),
        signature=msg.signature,
        public_key=msg.public_key,
        status="open",
        first_received_at=now,
        first_gateway_device_id=gateway,
        sighting_count=1,
        updated_at=now,
    )


def _sighting(msg: MeshMessageIn, gateway: str, now: int) -> Sighting:
    return Sighting(
        sos_id=str(msg.id),
        gateway_device_id=gateway,
        hop_count=msg.hop_count,
        relay_path=list(msg.relay_path),
        path_key=path_key(msg.relay_path),
        received_at=now,
    )


def _record_duplicate(db: Session, msg: MeshMessageIn, gateway: str, now: int) -> bool:
    """Add a sighting for an existing message if this route is new. Never overwrites
    message fields. Returns True if a new sighting was recorded."""
    sos_id = str(msg.id)
    key = path_key(msg.relay_path)
    seen = db.scalar(select(exists().where(
        Sighting.sos_id == sos_id,
        Sighting.gateway_device_id == gateway,
        Sighting.path_key == key,
    )))
    if seen:
        return False
    with db.begin_nested():
        db.add(_sighting(msg, gateway, now))
        sos = db.get(SosMessage, sos_id)
        assert sos is not None
        sos.sighting_count += 1
        sos.updated_at = now
    return True


def _insert_new(db: Session, msg: MeshMessageIn, gateway: str, now: int) -> bool:
    """Insert a new message (+ first sighting, signature check, incident).
    Returns False if another gateway inserted the same id concurrently."""
    for _attempt in range(2):
        try:
            with db.begin_nested():
                sos = _new_sos(msg, gateway, now)
                sos.signature_status = _signature_status(db, msg, now)
                db.add(sos)
                db.flush()
                db.add(_sighting(msg, gateway, now))
                if sos.type == "SOS":
                    assign_incident(db, sos, now)
            return True
        except IntegrityError:
            db.expire_all()
            if db.get(SosMessage, str(msg.id)) is not None:
                return False  # lost the race for this id -> caller records a duplicate
            # lost a race on the device row instead: retry once, the device now exists
    return False


def process_batch(db: Session, req: SyncRequest, now: int) -> SyncResult:
    """Process one gateway upload.

    Each message is validated and stored independently (one bad message never
    fails the batch). New ids are inserted with a first sighting; known ids are
    never overwritten — only a new sighting is added if (gateway, relay_path) is
    new. Re-posting the same batch therefore leaves the DB unchanged.
    Returns per-message outcomes plus the ACKs the gateway should carry back.
    """
    settings = get_settings()
    if len(req.messages) > settings.max_batch:
        raise BatchTooLarge(f"max {settings.max_batch} messages per batch")

    result = SyncResult(server_time=now)
    gateway = req.gateway_device_id

    for raw in req.messages:
        try:
            raw = _unsealed(raw)
        except security.SealError as e:
            result.rejected.append(RejectedItem(id=_raw_id(raw), reason="invalid", detail=str(e)))
            continue
        try:
            msg = MeshMessageIn.model_validate(raw)
        except ValidationError as e:
            result.rejected.append(RejectedItem(id=_raw_id(raw), reason="invalid", detail=_format_errors(e)))
            continue

        sos_id = str(msg.id)
        if msg.expires_at <= now:
            result.rejected.append(RejectedItem(id=sos_id, reason="expired", detail=f"expires_at {msg.expires_at} <= server_time {now}"))
            continue
        if msg.created_at > now + settings.future_skew_ms:
            result.rejected.append(RejectedItem(id=sos_id, reason="future_dated", detail=f"created_at {msg.created_at} is more than {settings.future_skew_ms} ms ahead of server_time"))
            continue
        if msg.relay_path and msg.relay_path[0] != msg.origin_device_id:
            log.warning("message %s: relay_path[0] != origin_device_id (accepted anyway)", sos_id)

        if db.get(SosMessage, sos_id) is None and _insert_new(db, msg, gateway, now):
            result.accepted.append(sos_id)
            result.changed_ids.append(sos_id)
            continue

        if _record_duplicate(db, msg, gateway, now):
            result.changed_ids.append(sos_id)
        result.duplicates.append(sos_id)

    db.commit()
    result.acks = acks_since(db, req.last_ack_sync, now)
    return result
