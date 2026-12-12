"""FastAPI application entrypoint."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app import models  # noqa: F401  (register tables)
from app.config import get_settings
from app.db import Base, engine
from app.routers import demo, health, incidents, live, sos, stats, sync

API_PREFIX = "/api/v1"
DEFAULT_DASHBOARD_DIR = Path(__file__).resolve().parents[2] / "dashboard"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    Base.metadata.create_all(engine)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="CrisisNet API", version="1.0.0", lifespan=lifespan)

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])

    for r in (health.router, sync.router, sos.router, incidents.router, stats.router, live.router, demo.router):
        app.include_router(r, prefix=API_PREFIX)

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
            return RedirectResponse("/dashboard/")

    return app


app = create_app()
