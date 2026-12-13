"""Operator accounts: create, change role / name / password, disable.

Accounts are never deleted (the activity log keeps pointing at them); they are disabled.
There must always be at least one active admin, so nobody can lock the control room out.
"""
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import CurrentOperator, hash_password, verify_password
from app.models import Operator
from app.services import audit_service


class OperatorNotFound(Exception):
    pass


class OperatorConflict(Exception):
    """Username taken, or the change would leave no active admin."""


def list_operators(db: Session) -> list[Operator]:
    return list(db.scalars(select(Operator).order_by(Operator.active.desc(), Operator.username)))


def get(db: Session, username: str) -> Operator:
    op = db.scalar(select(Operator).where(Operator.username == username.strip().lower()))
    if op is None:
        raise OperatorNotFound(username)
    return op


def create(db: Session, actor: CurrentOperator, username: str, name: str, role: str, password: str,
           now: int) -> Operator:
    username = username.strip().lower()
    if db.scalar(select(Operator).where(Operator.username == username)) is not None:
        raise OperatorConflict(f"username '{username}' is already taken")
    op = Operator(username=username, display_name=name.strip(), role=role, password_hash=hash_password(password),
                  active=True, token_version=0, created_at=now, updated_at=now)
    db.add(op)
    audit_service.record(db, actor, "operator.create", now, target_type="operator", target_id=username,
                         detail={"name": op.display_name, "role": role})
    db.commit()
    return op


def _active_admins(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Operator)
                     .where(Operator.role == "admin", Operator.active.is_(True))) or 0


def update(db: Session, actor: CurrentOperator, username: str, now: int, *, name: Optional[str] = None,
           role: Optional[str] = None, active: Optional[bool] = None, password: Optional[str] = None) -> Operator:
    """Admin edit. A new password or disabling the account signs it out everywhere."""
    op = get(db, username)
    changes: dict = {}
    if name is not None and name.strip() != op.display_name:
        changes["name"] = [op.display_name, name.strip()]
        op.display_name = name.strip()
    losing_admin = (op.role == "admin" and op.active) and (
        (role is not None and role != "admin") or active is False)
    if losing_admin and _active_admins(db) <= 1:
        raise OperatorConflict("at least one active admin must remain")
    if role is not None and role != op.role:
        changes["role"] = [op.role, role]
        op.role = role
    if active is not None and active != op.active:
        changes["active"] = [op.active, active]
        op.active = active
        if not active:
            op.token_version += 1
    if password:
        changes["password"] = "reset"
        op.password_hash = hash_password(password)
        op.token_version += 1
    if changes:
        op.updated_at = now
        audit_service.record(db, actor, "operator.update", now, target_type="operator", target_id=op.username,
                             detail=changes)
        db.commit()
    return op


def change_own_password(db: Session, actor: CurrentOperator, current: str, new: str, now: int) -> Operator:
    """Raises ValueError if the current password is wrong. Signs out the account's other sessions."""
    op = get(db, actor.username)
    if not verify_password(current, op.password_hash):
        raise ValueError("current password is wrong")
    op.password_hash = hash_password(new)
    op.token_version += 1
    op.updated_at = now
    audit_service.record(db, actor, "operator.password", now, target_type="operator", target_id=op.username)
    db.commit()
    return op
