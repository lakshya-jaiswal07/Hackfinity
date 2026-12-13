"""Rescue teams: everyone signed in can see them and their workload; admins add and edit them.
Sending a team is on the report (`POST /sos/{id}/assign`) or site (`POST /incidents/{id}/assign`)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import CurrentOperator, require_admin
from app.clock import now_ms
from app.db import get_db
from app.schemas import TeamCreate, TeamOut, TeamUpdate
from app.services import team_service
from app.services.events import publish_teams
from app.services.team_service import TeamConflict, TeamNotFound

router = APIRouter(prefix="/teams", tags=["teams"])


@router.get("", response_model=list[TeamOut])
def list_teams(db: Session = Depends(get_db)) -> list[TeamOut]:
    """Every team, on-duty first, with the unresolved reports it is on."""
    return team_service.list_teams(db)


@router.post("", response_model=TeamOut, status_code=201)
def create_team(body: TeamCreate, admin: CurrentOperator = Depends(require_admin),
                db: Session = Depends(get_db), now: int = Depends(now_ms)) -> TeamOut:
    try:
        team = team_service.create(db, admin, body.name, body.kind, body.contact, now)
    except TeamConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    publish_teams(db)
    return team_service.get_team_out(db, team.id)


@router.patch("/{team_id}", response_model=TeamOut)
def update_team(team_id: int, body: TeamUpdate, admin: CurrentOperator = Depends(require_admin),
                db: Session = Depends(get_db), now: int = Depends(now_ms)) -> TeamOut:
    """Rename, change kind or contact (`""` clears it), or set on/off duty (`active`)."""
    try:
        team_service.update(db, admin, team_id, now, name=body.name, kind=body.kind,
                            contact=body.contact, active=body.active)
    except TeamNotFound:
        raise HTTPException(status_code=404, detail=f"team {team_id} not found")
    except TeamConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    publish_teams(db)
    return team_service.get_team_out(db, team_id)
