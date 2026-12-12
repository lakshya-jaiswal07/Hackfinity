from fastapi import APIRouter, Depends, HTTPException, Request

from app import auth
from app.clock import now_ms
from app.schemas import LoginIn, LoginOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, request: Request, now: int = Depends(now_ms)) -> LoginOut:
    """Operator login: password in, bearer token out (valid TOKEN_TTL_HOURS)."""
    if not auth.check_password(body.password, request.client.host if request.client else "?"):
        raise HTTPException(status_code=401, detail="wrong password")
    token, expires = auth.issue_token(body.name.strip(), now)
    return LoginOut(token=token, name=body.name.strip(), expires_at=expires)


@router.get("/me")
def me(name: str = Depends(auth.require_operator)) -> dict:
    return {"name": name}
