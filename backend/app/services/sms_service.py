"""SMS fallback: a phone with a weak signal but no data sends its SOS as one compact text.

Format (fields separated by '|', the note is last so it may contain '|'):

    CN1|<id>|<origin_device_id>|<lat_e6>|<lng_e6>|<accuracy_m>|<urgency>|<needs>|<people>|<created_at>|<expires_at>|<signature>|<note>

needs = letters M T F E S O (MEDICAL TRAPPED FOOD_WATER EVACUATION SHELTER OTHER); lat/lng are
integer micro-degrees, exactly what the signature covers. The SMS has no room for the public key,
so the signature is checked against the key this device used before (pinned on first use);
from an unknown device it counts as unsigned. Must match android/.../sync/SmsFallback.kt.
"""
from typing import Any

from sqlalchemy.orm import Session

from app.models import Device
from app.schemas import SyncRequest
from app.services.sync_service import SyncResult, process_batch

PREFIX = "CN1"
GATEWAY = "sms-gateway"
NEED_CODES = {"M": "MEDICAL", "T": "TRAPPED", "F": "FOOD_WATER", "E": "EVACUATION", "S": "SHELTER", "O": "OTHER"}


class SmsFormatError(ValueError):
    pass


def parse(body: str) -> dict[str, Any]:
    """Turn an SMS body into a contract mesh-message dict (validated later by /sync rules)."""
    parts = body.strip().split("|", 12)
    if len(parts) != 13 or parts[0] != PREFIX:
        raise SmsFormatError("not a CrisisNet SOS text")
    _, mid, origin, lat, lng, acc, urg, needs, people, created, expires, sig, note = parts
    try:
        msg: dict[str, Any] = {
            "id": mid, "type": "SOS", "origin_device_id": origin,
            "lat": int(lat) / 1_000_000, "lng": int(lng) / 1_000_000, "accuracy_m": float(acc),
            "urgency": int(urg), "needs": [NEED_CODES[c] for c in needs],
            "people_count": int(people), "note": note or None,
            "created_at": int(created), "expires_at": int(expires),
            "hop_count": 1, "max_hops": 10, "relay_path": [origin, GATEWAY],
        }
    except (ValueError, KeyError) as e:
        raise SmsFormatError(f"bad field: {e}") from e
    if sig:
        msg["signature"] = sig
    return msg


def ingest(db: Session, body: str, now: int) -> SyncResult:
    """Parse one SMS and store it exactly like a gateway upload (dedupe, sightings, triage...)."""
    msg = parse(body)
    known = db.get(Device, msg["origin_device_id"])
    if msg.get("signature"):
        if known is None:
            msg.pop("signature")  # can't check it without the key: treat as unsigned
        else:
            msg["public_key"] = known.public_key
    return process_batch(db, SyncRequest(gateway_device_id=GATEWAY, messages=[msg]), now)
