"""Operator login for the control room.

Phones never log in (they only call /sync and /server-key). Everything an operator
does — reading SOS data, ACKs, status changes, demo controls, the live feed — needs
a bearer token from POST /auth/login. A token is `<name_b64>.<expires_ms>.<hmac>`,
signed with a server secret, so no session table is needed.
"""
import base64
import hashlib
import hmac
import logging
import secrets
import time
from collections import defaultdict, deque
from functools import lru_cache

from fastapi import Depends, Header, HTTPException, Query, WebSocket

from app import security
from app.clock import now_ms
from app.config import get_settings

log = logging.getLogger(__name__)

MAX_FAILURES, FAILURE_WINDOW_S = 10, 300
_failures: dict[str, deque[float]] = defaultdict(deque)


@lru_cache
def operator_password() -> str:
    p = get_settings().operator_password
    if not p:
        p = secrets.token_urlsafe(9)
        log.warning("OPERATOR_PASSWORD is not set. Dashboard password for this run: %s", p)
    return p


@lru_cache
def _secret() -> bytes:
    s = get_settings().auth_secret
    if s:
        return s.encode()
    d = security.server_key().private_numbers().private_value.to_bytes(32, "big")
    return hashlib.sha256(b"crisisnet-auth-v1|" + d).digest()


def _mac(payload: str) -> str:
    return hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()


def issue_token(name: str, now: int) -> tuple[str, int]:
    expires = now + get_settings().token_ttl_hours * 3_600_000
    payload = f"{base64.urlsafe_b64encode(name.encode()).decode()}.{expires}"
    return f"{payload}.{_mac(payload)}", expires


def verify_token(token: str | None, now: int) -> str | None:
    """Operator name for a valid, unexpired token, else None."""
    try:
        name_b64, expires, mac = (token or "").split(".")
        if not hmac.compare_digest(mac, _mac(f"{name_b64}.{expires}")) or int(expires) <= now:
            return None
        return base64.urlsafe_b64decode(name_b64).decode()
    except (ValueError, UnicodeDecodeError):
        return None


def check_password(password: str, client: str) -> bool:
    """Constant-time check, with a lockout after repeated failures from one client."""
    q, t = _failures[client], time.monotonic()
    while q and q[0] < t - FAILURE_WINDOW_S:
        q.popleft()
    if len(q) >= MAX_FAILURES:
        raise HTTPException(status_code=429, detail="too many failed logins, try again in a few minutes")
    if hmac.compare_digest(password.encode(), operator_password().encode()):
        q.clear()
        return True
    q.append(t)
    return False


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def require_operator(authorization: str | None = Header(None), now: int = Depends(now_ms)) -> str:
    name = verify_token(_bearer(authorization), now)
    if name is None:
        raise HTTPException(status_code=401, detail="login required", headers={"WWW-Authenticate": "Bearer"})
    return name


def ws_operator(ws: WebSocket, token: str | None = Query(None), now: int = Depends(now_ms)) -> str | None:
    """WebSocket variant: browsers can't set headers on a WebSocket, so the token may come as ?token=."""
    return verify_token(token or _bearer(ws.headers.get("authorization")), now)
