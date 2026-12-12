import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import auth
from tests.conftest import HOUR, make_msg, sync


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
    ]:
        assert anon.request(method, path, json=body).status_code == 401, path
    assert anon.get("/api/v1/server-key").status_code == 200
    assert anon.get("/api/v1/health").status_code == 200


def test_login_then_use_token(anon: TestClient) -> None:
    assert anon.post("/api/v1/auth/login", json={"name": "Priya", "password": "nope"}).status_code == 401
    r = anon.post("/api/v1/auth/login", json={"name": "Priya", "password": "test-pass"})
    assert r.status_code == 200
    token = r.json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    assert anon.get("/api/v1/auth/me", headers=h).json() == {"name": "Priya"}
    assert anon.get("/api/v1/stats", headers=h).status_code == 200


def test_bad_and_expired_tokens(anon: TestClient, clock) -> None:
    token, _ = auth.issue_token("op", clock.t)
    tampered = token[:-1] + ("0" if token[-1] != "0" else "1")
    assert anon.get("/api/v1/stats", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401
    clock.advance(13 * HOUR)
    assert anon.get("/api/v1/stats", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_live_feed_needs_token(anon: TestClient, clock) -> None:
    with pytest.raises(WebSocketDisconnect):
        with anon.websocket_connect("/api/v1/ws"):
            pass
    token, _ = auth.issue_token("op", clock.t)
    with anon.websocket_connect(f"/api/v1/ws?token={token}") as ws:
        assert ws.receive_json()["type"] == "hello"


def test_login_lockout(anon: TestClient) -> None:
    auth._failures.clear()
    for _ in range(auth.MAX_FAILURES):
        anon.post("/api/v1/auth/login", json={"name": "x", "password": "wrong"})
    assert anon.post("/api/v1/auth/login", json={"name": "x", "password": "test-pass"}).status_code == 429
    auth._failures.clear()
