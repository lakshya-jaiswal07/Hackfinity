"""Shared fixtures: isolated in-memory DB and a controllable clock per test."""
import os
import uuid
from collections.abc import Iterator
from typing import Any

os.environ["SERVER_KEY_SEED"] = "test-server-key"  # deterministic ACK-signing key, no file written
os.environ["DEMO_MODE"] = "true"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.clock import get_clock, now_ms
from app.db import Base, get_db, get_session_factory, make_engine
from app.main import app

T0 = 1_750_000_000_000  # fixed "now" for tests (epoch ms)
HOUR = 3_600_000


class FakeClock:
    """Frozen clock; with tick_ms > 0 it advances on every read (for multi-step demo scenarios)."""

    def __init__(self, t: int = T0, tick_ms: int = 0) -> None:
        self.t = t
        self.tick_ms = tick_ms

    def __call__(self) -> int:
        t = self.t
        self.t += self.tick_ms
        return t

    def advance(self, ms: int) -> None:
        self.t += ms


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def session_factory() -> Iterator[sessionmaker[Session]]:
    engine = make_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def client(session_factory: sessionmaker[Session], clock: FakeClock) -> Iterator[TestClient]:
    def _db() -> Iterator[Session]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[now_ms] = clock
    app.dependency_overrides[get_clock] = lambda: clock
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    # no `with`: skip lifespan so the real DB file is never touched
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def db(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    s = session_factory()
    yield s
    s.close()


def make_msg(**overrides: Any) -> dict[str, Any]:
    """A valid SOS message dict relative to T0."""
    msg: dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "type": "SOS",
        "origin_device_id": "phone-origin",
        "lat": 12.97,
        "lng": 77.59,
        "accuracy_m": 15.0,
        "urgency": 0,
        "needs": ["MEDICAL"],
        "people_count": 3,
        "note": "Water rising, elderly person",
        "created_at": T0 - 10 * 60_000,
        "expires_at": T0 + 24 * HOUR,
        "hop_count": 2,
        "max_hops": 10,
        "relay_path": ["phone-origin", "relay-1", "relay-2"],
    }
    msg.update(overrides)
    return msg


def sync(client: TestClient, messages: list[dict], gateway: str = "gw-1",
         last_ack_sync: int | None = None) -> dict:
    r = client.post("/api/v1/sync", json={
        "gateway_device_id": gateway, "last_ack_sync": last_ack_sync, "messages": messages,
    })
    assert r.status_code == 200, r.text
    return r.json()
