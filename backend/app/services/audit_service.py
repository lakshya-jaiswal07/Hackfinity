"""Activity log: one row per operator action (who, what, when, on which report).

Rows are added in the same transaction as the change they describe, so a change is never
saved without its log entry. Nothing in the app edits or deletes them (not even demo reset).
"""
from typing import Any, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.auth import CurrentOperator
from app.models import AuditEntry


def record(db: Session, actor: Optional[CurrentOperator], action: str, now: int, *,
           target_type: Optional[str] = None, target_id: Optional[str | int] = None,
           detail: Optional[dict[str, Any]] = None, username: str = "") -> AuditEntry:
    """Add (without committing) one entry. `actor=None` is for failed logins (`username` = what was typed)."""
    entry = AuditEntry(
        at=now,
        actor=actor.username if actor else username[:64],
        actor_name=actor.name if actor else "",
        actor_role=actor.role if actor else "",
        action=action,
        target_type=target_type,
        target_id=None if target_id is None else str(target_id),
        detail=detail or {},
    )
    db.add(entry)
    return entry


def list_entries(db: Session, *, actor: Optional[str] = None, action: Optional[str] = None,
                 target_type: Optional[str] = None, target_id: Optional[str] = None,
                 limit: int = 100, offset: int = 0) -> tuple[list[AuditEntry], int]:
    """Newest first, with optional filters (action matches a prefix, e.g. "sos." or "operator.")."""
    stmt = select(AuditEntry)
    if actor:
        stmt = stmt.where(AuditEntry.actor == actor.lower())
    if action:
        stmt = stmt.where(AuditEntry.action.startswith(action))
    if target_type:
        stmt = stmt.where(AuditEntry.target_type == target_type)
    if target_id:
        stmt = stmt.where(AuditEntry.target_id == target_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(AuditEntry.at.desc(), AuditEntry.id.desc()).limit(limit).offset(offset))
    return list(rows), total


def for_sos(db: Session, sos_id: str, incident_id: Optional[int], limit: int = 50) -> list[AuditEntry]:
    """Actions on one report: on the report itself, plus "all reports at this site" actions on its incident."""
    cond = (AuditEntry.target_type == "sos") & (AuditEntry.target_id == sos_id)
    if incident_id is not None:
        cond = or_(cond, (AuditEntry.target_type == "incident") & (AuditEntry.target_id == str(incident_id)))
    rows = db.scalars(select(AuditEntry).where(cond).order_by(AuditEntry.at.desc(), AuditEntry.id.desc()).limit(limit))
    return list(rows)
