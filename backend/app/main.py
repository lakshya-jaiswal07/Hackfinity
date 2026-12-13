"""FastAPI application entrypoint."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app import models  # noqa: F401  (register tables)
from app.config import get_settings
from app.db import Base, SessionLocal, engine
from app.auth import bootstrap_admin, require_operator
from app.clock import now_ms
from app.services.team_service import seed_demo_teams
from app.routers import auth, demo, health, incidents, live, operators, sms, sos, stats, sync, teams

API_PREFIX = "/api/v1"
DEFAULT_DASHBOARD_DIR = Path(__file__).resolve().parents[2] / "dashboard"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        bootstrap_admin(db, now_ms())  # first start: creates the `admin` account
        if get_settings().demo_mode:
            seed_demo_teams(db, now_ms())  # sample rescue teams, only if there are none
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="CrisisNet API", version="1.0.0", lifespan=lifespan)

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])

    # Public: phones (sync, server keys, SMS webhook with its own secret), login, health, the live
    # feed (checks its own token) and demo (its actions check the operator themselves).
    for r in (health.router, sync.router, sms.router, auth.router, live.router, demo.router):
        app.include_router(r, prefix=API_PREFIX)
    # Admin only (checks its own role).
    app.include_router(operators.router, prefix=API_PREFIX)
    # Control room only: victims' locations and every action on them (actions also need dispatcher).
    for r in (sos.router, incidents.router, stats.router, teams.router):
        app.include_router(r, prefix=API_PREFIX, dependencies=[Depends(require_operator)])

    dashboard = Path(settings.dashboard_dir) if settings.dashboard_dir else DEFAULT_DASHBOARD_DIR
    if dashboard.is_dir():
        app.mount("/dashboard", StaticFiles(directory=dashboard, html=True), name="dashboard")

        @app.middleware("http")
        async def revalidate_dashboard(request: Request, call_next):  # type: ignore[no-untyped-def]
            """Browsers must re-check dashboard files, so a redeploy is picked up immediately."""
            response = await call_next(request)
            if request.url.path.startswith("/dashboard"):
                response.headers["Cache-Control"] = "no-cache"
            return response

        @app.get("/", include_in_schema=False)
        def root() -> RedirectResponse:
            return RedirectResponse("/dashboard/story/")

    return app


app = create_app()
