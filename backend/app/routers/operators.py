"""Admin only: operator accounts and the activity log."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth import CurrentOperator, require_admin
from app.clock import now_ms
from app.db import get_db
from app.schemas import AuditOut, AuditPage, OperatorCreate, OperatorOut, OperatorUpdate
from app.services import audit_service, operator_service
from app.services.operator_service import OperatorConflict, OperatorNotFound

router = APIRouter(tags=["operators"], dependencies=[Depends(require_admin)])


@router.get("/operators", response_model=list[OperatorOut])
def list_operators(db: Session = Depends(get_db)) -> list[OperatorOut]:
    return [OperatorOut.model_validate(o) for o in operator_service.list_operators(db)]


@router.post("/operators", response_model=OperatorOut, status_code=201)
def create_operator(body: OperatorCreate, admin: CurrentOperator = Depends(require_admin),
                    db: Session = Depends(get_db), now: int = Depends(now_ms)) -> OperatorOut:
    try:
        op = operator_service.create(db, admin, body.username, body.name, body.role, body.password, now)
    except OperatorConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    return OperatorOut.model_validate(op)


@router.patch("/operators/{username}", response_model=OperatorOut)
def update_operator(username: str, body: OperatorUpdate, admin: CurrentOperator = Depends(require_admin),
                    db: Session = Depends(get_db), now: int = Depends(now_ms)) -> OperatorOut:
    """Change name, role, password or active. A new password or disabling signs the account out."""
    try:
        op = operator_service.update(db, admin, username, now, name=body.name, role=body.role,
                                     active=body.active, password=body.password)
    except OperatorNotFound:
        raise HTTPException(status_code=404, detail=f"operator {username} not found")
    except OperatorConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    return OperatorOut.model_validate(op)


@router.get("/audit", response_model=AuditPage)
def audit_log(
    actor: Optional[str] = None,
    action: Optional[str] = Query(None, description="prefix, e.g. 'sos.' or 'operator.'"),
    target_type: Optional[str] = None,
    target_id: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> AuditPage:
    """Everything operators did, newest first."""
    rows, total = audit_service.list_entries(db, actor=actor, action=action, target_type=target_type,
                                             target_id=target_id, limit=limit, offset=offset)
    return AuditPage(items=[AuditOut.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)
