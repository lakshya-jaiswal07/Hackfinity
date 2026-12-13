import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import auth
from tests.conftest import HOUR, TEST_PASSWORD, add_operator, bearer, make_msg, sync


def test_control_room_endpoints_need_login(anon: TestClient) -> None:
    sid = sync(anon, [make_msg()])["accepted"][0]  # phones upload without logging in
    for method, path, body in [
        ("GET", "/api/v1/sos", None),
        ("GET", f"/api/v1/sos/{sid}", None),
        ("POST", f"/api/v1/sos/{sid}/ack", {"responder": "x", "message": "fake help"}),
        ("PATCH", f"/api/v1/sos/{sid}/status", {"status": "resolved"}),
        ("GET", "/api/v1/incidents", None),
        ("GET", "/api/v1/stats", None),
        ("POST", "/api/v1/demo/reset", None),
        ("POST", "/api/v1/demo/story", None),
        ("GET", "/api/v1/operators", None),
        ("GET", "/api/v1/audit", None),
        ("POST", "/api/v1/auth/password", {"current_password": "a", "new_password": "bbbbbbbb"}),
    ]:
        assert anon.request(method, path, json=body).status_code == 401, path
    assert anon.get("/api/v1/server-key").status_code == 200
    assert anon.get("/api/v1/health").status_code == 200


def test_login_then_use_token(anon: TestClient, session_factory) -> None:
    add_operator(session_factory, "priya", "dispatcher", "Priya Sharma")
    assert anon.post("/api/v1/auth/login", json={"username": "priya", "password": "nope"}).status_code == 401
    assert anon.post("/api/v1/auth/login", json={"username": "nobody", "password": TEST_PASSWORD}).status_code == 401
    r = anon.post("/api/v1/auth/login", json={"username": " Priya ", "password": TEST_PASSWORD})  # case/space-insensitive
    assert r.status_code == 200
    body = r.json()
    assert (body["username"], body["name"], body["role"]) == ("priya", "Priya Sharma", "dispatcher")
    h = {"Authorization": f"Bearer {body['token']}"}
    assert anon.get("/api/v1/auth/me", headers=h).json() == {"username": "priya", "name": "Priya Sharma", "role": "dispatcher"}
    assert anon.get("/api/v1/stats", headers=h).status_code == 200


def test_bad_and_expired_tokens(anon: TestClient, session_factory, clock) -> None:
    op = add_operator(session_factory, "op", "viewer")
    token = bearer(op, clock)["Authorization"]
    tampered = token[:-1] + ("0" if token[-1] != "0" else "1")
    assert anon.get("/api/v1/stats", headers={"Authorization": tampered}).status_code == 401
    clock.advance(13 * HOUR)
    assert anon.get("/api/v1/stats", headers={"Authorization": token}).status_code == 401


def test_live_feed_needs_token(anon: TestClient, session_factory, clock) -> None:
    with pytest.raises(WebSocketDisconnect):
        with anon.websocket_connect("/api/v1/ws"):
            pass
    token = bearer(add_operator(session_factory, "watcher", "viewer"), clock)["Authorization"][7:]
    with anon.websocket_connect(f"/api/v1/ws?token={token}") as ws:  # viewers may watch the live feed
        assert ws.receive_json()["type"] == "hello"


def test_login_lockout(anon: TestClient, session_factory) -> None:
    add_operator(session_factory, "x", "viewer")
    auth._failures.clear()
    for _ in range(auth.MAX_FAILURES):
        anon.post("/api/v1/auth/login", json={"username": "x", "password": "wrong"})
    assert anon.post("/api/v1/auth/login", json={"username": "x", "password": TEST_PASSWORD}).status_code == 429
    auth._failures.clear()


def test_first_start_creates_admin(session_factory, monkeypatch) -> None:
    from app.config import get_settings
    from app.models import Operator
    monkeypatch.setattr(get_settings(), "operator_password", "first-pass")
    with session_factory() as db:
        auth.bootstrap_admin(db, 1)
        auth.bootstrap_admin(db, 2)  # second start: nothing new
        ops = db.query(Operator).all()
        assert [(o.username, o.role) for o in ops] == [("admin", "admin")]
        assert auth.authenticate(db, "admin", "first-pass") is not None


def test_password_hashes_are_salted() -> None:
    a, b = auth.hash_password("same"), auth.hash_password("same")
    assert a != b and auth.verify_password("same", a) and not auth.verify_password("other", a)
    assert not auth.verify_password("same", "garbage")
