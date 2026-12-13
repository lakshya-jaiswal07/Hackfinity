"""SMS webhook. Works with Twilio (form fields From/Body, replies with TwiML) or any
SMS-gateway app that POSTs JSON (see _json_text for the field names accepted)."""
import hmac
import json
from urllib.parse import parse_qs
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.clock import now_ms
from app.config import get_settings
from app.db import get_db
from app.services import sms_service
from app.services.events import publish_sos_changed

router = APIRouter(prefix="/sms", tags=["sms"])


def _json_text(data: object) -> str:
    """The SMS text from a gateway app's JSON. Field names differ by app: ours/Twilio-like use
    "body", "SMS to URL Forwarder" uses "text", "SMS Gateway for Android" sends
    {"event": "sms:received", "payload": {"message": ...}}."""
    if not isinstance(data, dict):
        return ""
    if isinstance(data.get("payload"), dict):
        data = data["payload"]
    for k in ("body", "Body", "text", "message", "msg"):
        if isinstance(data.get(k), str):
            return data[k]
    return ""


async def _body_text(request: Request) -> str:
    raw = (await request.body()).decode("utf-8", "replace")
    if "json" in request.headers.get("content-type", ""):
        try:
            data = json.loads(raw)
        except ValueError:
            raise HTTPException(status_code=400, detail="bad JSON")
        return _json_text(data)
    form = parse_qs(raw)
    return (form.get("Body") or form.get("body") or [""])[0]


@router.post("/inbound")
async def inbound(request: Request, key: str = Query(""), db: Session = Depends(get_db),
                  now: int = Depends(now_ms)) -> Response:
    secret = get_settings().sms_webhook_key
    if not secret:
        raise HTTPException(status_code=404, detail="SMS fallback is disabled")
    if not hmac.compare_digest(key, secret):
        raise HTTPException(status_code=403, detail="bad key")
    try:
        res = sms_service.ingest(db, await _body_text(request), now)
    except sms_service.SmsFormatError as e:
        reply, ok = f"CrisisNet: could not read this SOS ({e}).", False
    else:
        publish_sos_changed(db, res.changed_ids, now)
        ok = bool(res.accepted or res.duplicates)
        reply = ("CrisisNet: SOS received by the control room. Stay where you are if it is safe."
                 if ok else f"CrisisNet: SOS rejected ({res.rejected[0].reason}).")
    if "json" in request.headers.get("content-type", ""):
        return Response(json.dumps({"ok": ok, "reply": reply}), media_type="application/json")
    return Response(f"<Response><Message>{escape(reply)}</Message></Response>", media_type="application/xml")
