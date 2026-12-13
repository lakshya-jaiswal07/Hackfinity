"""Operator accounts and access control for the control room.

Phones never log in (they only call /sync, /server-key and the SMS webhook). Everything an
operator does needs a bearer token from POST /auth/login.

Roles, each including everything below it:
    viewer      read reports, incidents, stats and the live feed
    dispatcher  + reply (ACK), change status, run demo scenarios
    admin       + manage operator accounts, read the activity log, reset demo data

A token is `<username_b64>.<token_version>.<expires_ms>.<hmac>`, signed with a server secret,
so no session table is needed. Every request re-reads the account, so a role change takes
effect at once, and a disabled account or a changed password ends its old sessions
(token_version is bumped).
"""
import base64
import hashlib
import hmac
import logging
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache

from fastapi import Depends, Header, HTTPException, Query, WebSocket
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app import security
from app.clock import now_ms
from app.config import get_settings
from app.db import get_db, get_session_factory
from app.models import Operator

log = logging.getLogger(__name__)

ROLES = ("viewer", "dispatcher", "admin")
RANK = {r: i for i, r in enumerate(ROLES)}
ROLE_LABEL = {"viewer": "Viewer", "dispatcher": "Dispatcher", "admin": "Admin"}

MAX_FAILURES, FAILURE_WINDOW_S = 10, 300
_failures: dict[str, deque[float]] = defaultdict(deque)


@dataclass(frozen=True)
class CurrentOperator:
    username: str
    name: str
    role: str

    def can(self, role: str) -> bool:
        return RANK[self.role] >= RANK[role]


# ------------------------------------------------------------------ passwords

_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def hash_password(password: str) -> str:
    """scrypt with a random salt: `scrypt$<salt_b64>$<hash_b64>`."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return f"scrypt${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, salt_b64, digest_b64 = stored.split("$")
        if kind != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), dklen=32, **_SCRYPT)
        return hmac.compare_digest(digest, base64.b64decode(digest_b64))
    except (ValueError, TypeError):
        return False


# Checked when the username doesn't exist, so a wrong username takes as long as a wrong password.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(12))


def check_lockout(client: str) -> None:
    """429 after MAX_FAILURES failed logins from one client within FAILURE_WINDOW_S."""
    q, t = _failures[client], time.monotonic()
    while q and q[0] < t - FAILURE_WINDOW_S:
        q.popleft()
    if len(q) >= MAX_FAILURES:
        raise HTTPException(status_code=429, detail="too many failed logins, try again in a few minutes")


def record_failure(client: str) -> None:
    _failures[client].append(time.monotonic())


def clear_failures(client: str) -> None:
    _failures[client].clear()


def authenticate(db: Session, username: str, password: str) -> Operator | None:
    """The active account for these credentials, else None (constant work either way)."""
    op = db.scalar(select(Operator).where(Operator.username == username.strip().lower()))
    ok = verify_password(password, op.password_hash if op else _DUMMY_HASH)
    return op if ok and op is not None and op.active else None


# --------------------------------------------------------------------- tokens

@lru_cache
def _secret() -> bytes:
    s = get_settings().auth_secret
    if s:
        return s.encode()
    d = security.server_key().private_numbers().private_value.to_bytes(32, "big")
    return hashlib.sha256(b"crisisnet-auth-v1|" + d).digest()


def _mac(payload: str) -> str:
    return hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()


def issue_token(op: Operator, now: int) -> tuple[str, int]:
    expires = now + get_settings().token_ttl_hours * 3_600_000
    user = base64.urlsafe_b64encode(op.username.encode()).decode()
    payload = f"{user}.{op.token_version}.{expires}"
    return f"{payload}.{_mac(payload)}", expires


def _parse_token(token: str | None, now: int) -> tuple[str, int] | None:
    """(username, token_version) for a correctly signed, unexpired token, else None."""
    try:
        user_b64, version, expires, mac = (token or "").split(".")
        if not hmac.compare_digest(mac, _mac(f"{user_b64}.{version}.{expires}")) or int(expires) <= now:
            return None
        return base64.urlsafe_b64decode(user_b64).decode(), int(version)
    except (ValueError, UnicodeDecodeError):
        return None


def operator_for_token(db: Session, token: str | None, now: int) -> CurrentOperator | None:
    parsed = _parse_token(token, now)
    if parsed is None:
        return None
    op = db.scalar(select(Operator).where(Operator.username == parsed[0]))
    if op is None or not op.active or op.token_version != parsed[1]:
        return None
    return CurrentOperator(op.username, op.display_name, op.role)


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


# --------------------------------------------------------------- dependencies

def require_operator(authorization: str | None = Header(None), db: Session = Depends(get_db),
                     now: int = Depends(now_ms)) -> CurrentOperator:
    op = operator_for_token(db, _bearer(authorization), now)
    if op is None:
        raise HTTPException(status_code=401, detail="login required", headers={"WWW-Authenticate": "Bearer"})
    return op


def require_role(role: str):
    """Dependency: the logged-in operator, if their role is at least `role` (else 403)."""
    def dep(op: CurrentOperator = Depends(require_operator)) -> CurrentOperator:
        if not op.can(role):
            raise HTTPException(status_code=403, detail=f"needs {ROLE_LABEL[role].lower()} access")
        return op
    return dep


require_dispatcher = require_role("dispatcher")
require_admin = require_role("admin")


def ws_operator(ws: WebSocket, token: str | None = Query(None),
                factory: sessionmaker[Session] = Depends(get_session_factory),
                now: int = Depends(now_ms)) -> CurrentOperator | None:
    """WebSocket variant: browsers can't set headers on a WebSocket, so the token may come as ?token=.
    Uses its own short session: a get_db session would stay open for the socket's whole life."""
    with factory() as db:
        return operator_for_token(db, token or _bearer(ws.headers.get("authorization")), now)


# ------------------------------------------------------------------ bootstrap

def bootstrap_admin(db: Session, now: int) -> None:
    """First start with no accounts: create `admin` with OPERATOR_PASSWORD (or a random one, logged)."""
    if db.scalar(select(func.count()).select_from(Operator)):
        return
    password = get_settings().operator_password
    if not password:
        password = secrets.token_urlsafe(9)
        log.warning("Created the first account. Username: admin  Password: %s  "
                    "(change it from the dashboard, or set OPERATOR_PASSWORD before the first start)", password)
    db.add(Operator(username="admin", display_name="Administrator", role="admin",
                    password_hash=hash_password(password), active=True, token_version=0,
                    created_at=now, updated_at=now))
    db.commit()
