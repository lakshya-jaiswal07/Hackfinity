from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app import auth
from app.auth import CurrentOperator, require_operator
from app.clock import now_ms
from app.db import get_db
from app.schemas import LoginIn, LoginOut, MeOut, PasswordChange
from app.services import audit_service, operator_service

router = APIRouter(prefix="/auth", tags=["auth"])


def _login_out(op, now: int) -> LoginOut:
    token, expires = auth.issue_token(op, now)
    return LoginOut(token=token, username=op.username, name=op.display_name, role=op.role, expires_at=expires)


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db), now: int = Depends(now_ms)) -> LoginOut:
    """Username + password in, bearer token out (valid TOKEN_TTL_HOURS)."""
    client = request.client.host if request.client else "?"
    auth.check_lockout(client)
    op = auth.authenticate(db, body.username, body.password)
    if op is None:
        auth.record_failure(client)
        audit_service.record(db, None, "auth.login_failed", now, username=body.username.strip().lower())
        db.commit()
        raise HTTPException(status_code=401, detail="wrong username or password")
    auth.clear_failures(client)
    op.last_login_at = now
    audit_service.record(db, auth.CurrentOperator(op.username, op.display_name, op.role), "auth.login", now)
    db.commit()
    return _login_out(op, now)


@router.get("/me", response_model=MeOut)
def me(op: CurrentOperator = Depends(require_operator)) -> MeOut:
    return MeOut(username=op.username, name=op.name, role=op.role)


@router.post("/password", response_model=LoginOut)
def change_password(body: PasswordChange, op: CurrentOperator = Depends(require_operator),
                    db: Session = Depends(get_db), now: int = Depends(now_ms)) -> LoginOut:
    """Change your own password. Other sessions are signed out; this one gets a fresh token."""
    try:
        updated = operator_service.change_own_password(db, op, body.current_password, body.new_password, now)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _login_out(updated, now)
