"""Rescue teams and sending them to reports.

A team is a unit the control room can send (boat crew, medics, a search team...).
Sending a team to a report:
  * records it as the report's current assignment (one team per report; reassigning replaces it),
  * moves the report forward to "dispatched" (never backwards),
  * optionally sends the person a signed ACK from the team, e.g. "Boat Alpha is on the way",
    which travels back through the mesh like any other ACK,
  * is written to the activity log in the same transaction.
A team's workload is the number of its reports that are not resolved yet.
"""
from collections.abc import Iterable, Sequence
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import CurrentOperator
from app.models import Ack, Assignment, Incident, SosMessage, Team
from app.schemas import STATUS_ORDER, Status, TeamOut, TeamRef
from app.services import audit_service
from app.services.ack_service import SosNotFound, build_ack
from app.services.incident_service import IncidentNotFound
from app.services.sos_service import InvalidTransition


class TeamNotFound(Exception):
    pass


class TeamConflict(Exception):
    """Duplicate name, an off-duty team, or an assignment that changes nothing (409)."""


# Sample units created in demo mode when there are none, so the demo has someone to send.
DEMO_TEAMS = [
    ("Boat Alpha", "BOAT", "VHF ch. 16"),
    ("Boat Bravo", "BOAT", "VHF ch. 18"),
    ("Medic 1", "MEDICAL", "+91 98450 00101"),
    ("NDRF Search 2", "SEARCH", "VHF ch. 22"),
    ("Relief Van 3", "SUPPLIES", "+91 98450 00303"),
]


# ---------------------------------------------------------------- queries ----

def refs_for(db: Session, sos_ids: Sequence[str]) -> dict[str, tuple[TeamRef, int]]:
    """{sos_id: (team, assigned_at)} for the given reports that have a team."""
    if not sos_ids:
        return {}
    stmt = select(Assignment.sos_id, Assignment.assigned_at, Team.id, Team.name, Team.kind).join(
        Team, Team.id == Assignment.team_id)
    if len(sos_ids) <= 500:  # big pages (sort=triage loads everything): one scan beats a huge IN list
        stmt = stmt.where(Assignment.sos_id.in_(list(sos_ids)))
    return {sid: (TeamRef(id=tid, name=name, kind=kind), at)
            for sid, at, tid, name, kind in db.execute(stmt).tuples()}


def list_teams(db: Session) -> list[TeamOut]:
    """Every team with its current workload: on-duty first, then by name."""
    teams = db.scalars(select(Team).order_by(Team.active.desc(), func.lower(Team.name))).all()
    load: dict[int, list[tuple[str, int]]] = {t.id: [] for t in teams}
    rows = db.execute(
        select(Assignment.team_id, SosMessage.id, SosMessage.people_count)
        .join(SosMessage, SosMessage.id == Assignment.sos_id)
        .where(SosMessage.status != Status.RESOLVED.value)
        .order_by(Assignment.assigned_at)
    ).tuples()
    for team_id, sid, n in rows:
        load.setdefault(team_id, []).append((sid, n))
    return [TeamOut.model_validate(t).model_copy(update={
        "assigned": len(load[t.id]), "people": sum(n for _, n in load[t.id]),
        "sos_ids": [sid for sid, _ in load[t.id]],
    }) for t in teams]


def get_team_out(db: Session, team_id: int) -> TeamOut:
    for t in list_teams(db):
        if t.id == team_id:
            return t
    raise TeamNotFound(team_id)


def _name_taken(db: Session, name: str, except_id: Optional[int] = None) -> bool:
    stmt = select(Team.id).where(func.lower(Team.name) == name.lower())
    if except_id is not None:
        stmt = stmt.where(Team.id != except_id)
    return db.scalar(stmt) is not None


# ------------------------------------------------------------- management ----

def create(db: Session, actor: CurrentOperator, name: str, kind: str, contact: Optional[str], now: int) -> Team:
    """Add a team (admin). Names are unique, ignoring case."""
    if _name_taken(db, name):
        raise TeamConflict(f"a team called {name!r} already exists")
    team = Team(name=name, kind=kind, contact=contact, active=True, created_at=now, updated_at=now)
    db.add(team)
    db.flush()
    audit_service.record(db, actor, "team.create", now, target_type="team", target_id=team.id,
                         detail={"name": name, "kind": kind})
    db.commit()
    return team


def update(db: Session, actor: CurrentOperator, team_id: int, now: int, *, name: Optional[str] = None,
           kind: Optional[str] = None, contact: Optional[str] = None, active: Optional[bool] = None) -> Team:
    """Rename, change kind or contact, or put a team on/off duty (admin).

    An off-duty team keeps the reports it already has (shown as such) but cannot be sent anew.
    `contact=""` clears the contact.
    """
    team = db.get(Team, team_id)
    if team is None:
        raise TeamNotFound(team_id)
    changes: dict[str, list] = {}
    if name is not None and name != team.name:
        if _name_taken(db, name, except_id=team.id):
            raise TeamConflict(f"a team called {name!r} already exists")
        changes["name"] = [team.name, name]
        team.name = name
    if kind is not None and kind != team.kind:
        changes["kind"] = [team.kind, kind]
        team.kind = kind
    if contact is not None:
        new_contact = " ".join(contact.split()) or None
        if new_contact != team.contact:
            changes["contact"] = [team.contact, new_contact]
            team.contact = new_contact
    if active is not None and active != team.active:
        changes["active"] = [team.active, active]
        team.active = active
    if changes:
        team.updated_at = now
        audit_service.record(db, actor, "team.update", now, target_type="team", target_id=team.id,
                             detail={"team": team.name, **changes})
        db.commit()
    return team


def seed_demo_teams(db: Session, now: int) -> int:
    """Create the sample teams if there are none yet (demo mode). Returns how many were made."""
    if db.scalar(select(func.count()).select_from(Team)):
        return 0
    for name, kind, contact in DEMO_TEAMS:
        db.add(Team(name=name, kind=kind, contact=contact, active=True, created_at=now, updated_at=now))
    db.commit()
    return len(DEMO_TEAMS)


# ------------------------------------------------------------- assignment ----

def _apply(db: Session, targets: Iterable[SosMessage], team: Optional[Team], message: Optional[str],
           actor: CurrentOperator, now: int) -> tuple[list[SosMessage], list[Ack], list[str]]:
    """Assign `team` (or remove the team when None) on each target. No commit.

    Returns (changed reports, new ACKs, names of the teams they had before).
    """
    changed: list[SosMessage] = []
    acks: list[Ack] = []
    before: list[str] = []
    for sos in targets:
        current = db.get(Assignment, sos.id)
        prev = db.get(Team, current.team_id) if current else None
        if team is None:
            if current is None:
                continue
            db.delete(current)
        else:
            same = current is not None and current.team_id == team.id
            if same and not message:
                continue
            if not same:
                if current is None:
                    db.add(Assignment(sos_id=sos.id, team_id=team.id, assigned_at=now, assigned_by=actor.username))
                else:
                    current.team_id, current.assigned_at, current.assigned_by = team.id, now, actor.username
            if message:
                acks.append(build_ack(db, sos, team.name, message, now))  # may move open -> acknowledged
            if STATUS_ORDER[Status(sos.status)] < STATUS_ORDER[Status.DISPATCHED]:
                sos.status = Status.DISPATCHED.value
        sos.updated_at = now
        changed.append(sos)
        if prev is not None:
            before.append(prev.name)
    return changed, acks, before


def _team_for(db: Session, team_id: Optional[int]) -> Optional[Team]:
    if team_id is None:
        return None
    team = db.get(Team, team_id)
    if team is None:
        raise TeamNotFound(team_id)
    if not team.active:
        raise TeamConflict(f"{team.name} is off duty")
    return team


def assign_sos(db: Session, actor: CurrentOperator, sos_id: str, team_id: Optional[int],
               message: Optional[str], now: int) -> tuple[SosMessage, list[Ack]]:
    """Send a team to one report (or take its team off when team_id is None).

    Raises SosNotFound, TeamNotFound, TeamConflict (off duty / already that team) or
    InvalidTransition (the report is resolved, or is a STATUS update).
    """
    sos = db.get(SosMessage, sos_id.lower())
    if sos is None:
        raise SosNotFound(sos_id)
    if sos.type != "SOS":
        raise InvalidTransition("teams are sent to SOS reports, not to field updates")
    team = _team_for(db, team_id)
    if team is not None and sos.status == Status.RESOLVED.value:
        raise InvalidTransition("this report is already resolved")
    changed, acks, before = _apply(db, [sos], team, message, actor, now)
    if not changed:
        raise TeamConflict("no team is assigned" if team is None else f"{team.name} is already on this report")
    if team is None:
        audit_service.record(db, actor, "sos.unassign", now, target_type="sos", target_id=sos.id,
                             detail={"team": before[0] if before else None})
    else:
        audit_service.record(db, actor, "sos.assign", now, target_type="sos", target_id=sos.id,
                             detail={"team": team.name, "team_id": team.id,
                                     "from": before[0] if before and before[0] != team.name else None,
                                     "message": message})
    db.commit()
    return sos, acks


def assign_incident(db: Session, actor: CurrentOperator, incident_id: int, team_id: Optional[int],
                    message: Optional[str], now: int) -> tuple[list[SosMessage], list[Ack]]:
    """Send one team to every unresolved report at a site (or take the team off all of them)."""
    if db.get(Incident, incident_id) is None:
        raise IncidentNotFound(incident_id)
    team = _team_for(db, team_id)
    members = db.scalars(select(SosMessage).where(SosMessage.incident_id == incident_id,
                                                  SosMessage.status != Status.RESOLVED.value)
                         .order_by(SosMessage.created_at)).all()
    changed, acks, _ = _apply(db, members, team, message, actor, now)
    if not changed:
        raise TeamConflict("no report here has a team" if team is None
                           else f"{team.name} is already on every open report here")
    detail = {"reports": len(changed)}
    if team is not None:
        detail |= {"team": team.name, "team_id": team.id, "message": message}
    audit_service.record(db, actor, "incident.assign" if team else "incident.unassign", now,
                         target_type="incident", target_id=incident_id, detail=detail)
    db.commit()
    return changed, acks
