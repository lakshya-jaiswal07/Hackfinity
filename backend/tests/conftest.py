"""Shared fixtures: isolated in-memory DB and a controllable clock per test."""
import os
import uuid
from collections.abc import Iterator
from typing import Any

os.environ["SERVER_KEY_SEED"] = "test-server-key"  # deterministic ACK-signing key, no file written
os.environ["DEMO_MODE"] = "true"
os.environ["OPERATOR_PASSWORD"] = "test-pass"
os.environ["SMS_WEBHOOK_KEY"] = "test-sms-key"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.auth import hash_password, issue_token
from app.clock import get_clock, now_ms
from app.db import Base, get_db, get_session_factory, make_engine
from app.main import app
from app.models import Operator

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


# TEST_DATABASE_URL=postgresql://... runs the whole suite against a real Postgres (tables are
# dropped and recreated for every test, so never point it at a database with real data).
TEST_DB = os.environ.get("TEST_DATABASE_URL", "")


@pytest.fixture
def session_factory() -> Iterator[sessionmaker[Session]]:
    from app.config import Settings
    engine = (make_engine(Settings(database_url=TEST_DB).database_url) if TEST_DB
              else make_engine("sqlite://", poolclass=StaticPool))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    if TEST_DB:
        Base.metadata.drop_all(engine)
    engine.dispose()


TEST_PASSWORD = "test-pass"
_TEST_HASH = hash_password(TEST_PASSWORD)  # scrypt is slow on purpose: hash once for the whole run


def add_operator(factory: sessionmaker[Session], username: str, role: str = "admin",
                 name: str | None = None) -> Operator:
    """Create an account (password TEST_PASSWORD)."""
    with factory() as db:
        op = Operator(username=username, display_name=name or username.title(), role=role,
                      password_hash=_TEST_HASH, active=True, token_version=0, created_at=T0, updated_at=T0)
        db.add(op)
        db.commit()
        return op


def bearer(op: Operator, clock: FakeClock) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(op, clock.t)[0]}"}


@pytest.fixture
def client(anon: TestClient, session_factory: sessionmaker[Session], clock: FakeClock) -> TestClient:
    """A client logged in as an admin (most tests act as the control room)."""
    anon.headers.update(bearer(add_operator(session_factory, "tester", "admin", "Test Admin"), clock))
    return anon


@pytest.fixture
def anon(session_factory: sessionmaker[Session], clock: FakeClock) -> Iterator[TestClient]:
    """A client with no login: a phone, or an attacker."""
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
