"""Demo mode endpoints (enabled with DEMO_MODE=true): play scripted scenarios
for an online presentation and reset the data."""
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, sessionmaker

from app.auth import require_operator
from app.clock import get_clock
from app.config import get_settings
from app.db import get_session_factory
from app.demo import scenarios
from app.demo.scenarios import DemoContext, runner

router = APIRouter(prefix="/demo", tags=["demo"])


def _require_demo() -> None:
    if not get_settings().demo_mode:
        raise HTTPException(status_code=404, detail="demo mode is disabled")


def _ctx(pace: float, factory: sessionmaker[Session], clock: Callable[[], int]) -> DemoContext:
    return DemoContext(session_factory=factory, clock=clock, pace=pace)


@router.get("")
def demo_state() -> dict:
    return {"enabled": get_settings().demo_mode, "running": runner.current}


@router.post("/story", dependencies=[Depends(require_operator), Depends(_require_demo)])
async def play_story(
    pace: float = Query(1.0, ge=0, le=5, description="1 = presentation speed, 0 = instant"),
    wait: bool = Query(False, description="respond only when the scenario has finished"),
    factory: sessionmaker[Session] = Depends(get_session_factory),
    clock: Callable[[], int] = Depends(get_clock),
) -> dict:
    """Asha -> Ravi -> Meera -> control room -> ACK back, narrated step by step."""
    await runner.start("story", scenarios.story(_ctx(pace, factory, clock)), wait)
    return {"started": "story"}


@router.post("/flood", dependencies=[Depends(require_operator), Depends(_require_demo)])
async def play_flood(
    count: int = Query(40, ge=1, le=500),
    duration_s: float = Query(60, ge=0, le=1800),
    pace: float = Query(1.0, ge=0, le=5),
    wait: bool = False,
    factory: sessionmaker[Session] = Depends(get_session_factory),
    clock: Callable[[], int] = Depends(get_clock),
) -> dict:
    """Many SOS from several gateways: duplicates, incidents, status updates, one tampered message."""
    await runner.start("flood", scenarios.flood(_ctx(pace, factory, clock), count=count, duration_s=duration_s), wait)
    return {"started": "flood"}


@router.post("/stop", dependencies=[Depends(require_operator), Depends(_require_demo)])
async def stop() -> dict:
    await runner.stop()
    return {"stopped": True}


@router.post("/reset", dependencies=[Depends(require_operator), Depends(_require_demo)])
async def reset(factory: sessionmaker[Session] = Depends(get_session_factory)) -> dict:
    """Stop any scenario and delete ALL data."""
    await runner.stop()
    with factory() as db:
        scenarios.reset(db)
    return {"reset": True}
