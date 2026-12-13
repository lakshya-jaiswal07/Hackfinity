"""Roles (viewer / dispatcher / admin), account management and the activity log."""
from fastapi.testclient import TestClient

from tests.conftest import TEST_PASSWORD, add_operator, bearer, make_msg, sync


def _as(client: TestClient, session_factory, clock, username: str, role: str) -> dict[str, str]:
    return bearer(add_operator(session_factory, username, role), clock)


def test_viewer_can_read_but_not_act(client: TestClient, session_factory, clock) -> None:
    sid = sync(client, [make_msg()])["accepted"][0]
    v = _as(client, session_factory, clock, "vic", "viewer")
    assert client.get("/api/v1/sos", headers=v).status_code == 200
    assert client.get(f"/api/v1/sos/{sid}", headers=v).status_code == 200
    assert client.get("/api/v1/incidents", headers=v).status_code == 200
    r = client.post(f"/api/v1/sos/{sid}/ack", json={"responder": "x", "message": "hi"}, headers=v)
    assert r.status_code == 403 and r.json()["detail"] == "needs dispatcher access"
    assert client.patch(f"/api/v1/sos/{sid}/status", json={"status": "resolved"}, headers=v).status_code == 403
    assert client.post("/api/v1/demo/story", headers=v).status_code == 403
    assert client.get("/api/v1/operators", headers=v).status_code == 403


def test_dispatcher_acts_but_cannot_manage(client: TestClient, session_factory, clock) -> None:
    sid = sync(client, [make_msg()])["accepted"][0]
    d = _as(client, session_factory, clock, "dan", "dispatcher")
    assert client.post(f"/api/v1/sos/{sid}/ack", json={"responder": "Team 4", "message": "On the way"}, headers=d).status_code == 201
    assert client.patch(f"/api/v1/sos/{sid}/status", json={"status": "dispatched"}, headers=d).status_code == 200
    assert client.get("/api/v1/operators", headers=d).status_code == 403
    assert client.get("/api/v1/audit", headers=d).status_code == 403
    assert client.post("/api/v1/demo/reset", headers=d).status_code == 403  # wiping data is admin-only


def test_admin_creates_and_edits_accounts(client: TestClient) -> None:
    r = client.post("/api/v1/operators", json={"username": "Meera.K", "name": "Meera K", "role": "viewer",
                                               "password": "long-enough"})
    assert r.status_code == 201
    assert r.json()["username"] == "meera.k" and r.json()["name"] == "Meera K" and r.json()["active"]
    assert client.post("/api/v1/operators", json={"username": "meera.k", "name": "Again", "role": "viewer",
                                                  "password": "long-enough"}).status_code == 409
    assert client.post("/api/v1/operators", json={"username": "a b", "name": "x", "role": "viewer",
                                                  "password": "long-enough"}).status_code == 422
    assert client.post("/api/v1/operators", json={"username": "short", "name": "x", "role": "viewer",
                                                  "password": "1234"}).status_code == 422
    login = client.post("/api/v1/auth/login", json={"username": "meera.k", "password": "long-enough"})
    assert login.status_code == 200 and login.json()["role"] == "viewer"

    r = client.patch("/api/v1/operators/meera.k", json={"role": "dispatcher", "name": "Meera Kumar"})
    assert r.status_code == 200 and r.json()["role"] == "dispatcher"
    # the role change applies to her existing session immediately
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {login.json()['token']}"}).json()
    assert me["role"] == "dispatcher" and me["name"] == "Meera Kumar"
    names = [o["username"] for o in client.get("/api/v1/operators").json()]
    assert names == ["meera.k", "tester"]
    assert client.patch("/api/v1/operators/ghost", json={"role": "viewer"}).status_code == 404


def test_disable_and_password_reset_sign_out(client: TestClient, session_factory, clock) -> None:
    h = _as(client, session_factory, clock, "ravi", "dispatcher")
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200
    client.patch("/api/v1/operators/ravi", json={"password": "brand-new-pass"})
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "ravi", "password": TEST_PASSWORD}).status_code == 401
    tok = client.post("/api/v1/auth/login", json={"username": "ravi", "password": "brand-new-pass"}).json()["token"]
    client.patch("/api/v1/operators/ravi", json={"active": False})
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "ravi", "password": "brand-new-pass"}).status_code == 401
    client.patch("/api/v1/operators/ravi", json={"active": True})
    assert client.post("/api/v1/auth/login", json={"username": "ravi", "password": "brand-new-pass"}).status_code == 200


def test_last_admin_cannot_be_removed(client: TestClient, session_factory) -> None:
    r = client.patch("/api/v1/operators/tester", json={"role": "viewer"})
    assert r.status_code == 409 and "admin" in r.json()["detail"]
    assert client.patch("/api/v1/operators/tester", json={"active": False}).status_code == 409
    add_operator(session_factory, "second", "admin")
    assert client.patch("/api/v1/operators/tester", json={"role": "dispatcher"}).status_code == 200


def test_change_own_password(client: TestClient, session_factory, clock) -> None:
    h = _as(client, session_factory, clock, "asha", "viewer")
    bad = client.post("/api/v1/auth/password", headers=h, json={"current_password": "wrong", "new_password": "another-one"})
    assert bad.status_code == 400
    r = client.post("/api/v1/auth/password", headers=h,
                    json={"current_password": TEST_PASSWORD, "new_password": "another-one"})
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401  # old session ended
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200


def test_actions_are_logged_with_who_did_them(client: TestClient, session_factory, clock) -> None:
    a = sync(client, [make_msg(lat=12.97, lng=77.59)])["accepted"][0]
    b = sync(client, [make_msg(lat=12.9701, lng=77.5901)])["accepted"][0]  # same site -> one incident
    d = bearer(add_operator(session_factory, "priya", "dispatcher", "Priya Sharma"), clock)
    client.post(f"/api/v1/sos/{a}/ack", json={"responder": "NDRF Team 4", "message": "Boat coming"}, headers=d)
    inc = client.get(f"/api/v1/sos/{a}").json()["incident_id"]
    client.patch(f"/api/v1/incidents/{inc}/status", json={"status": "dispatched"}, headers=d)
    client.patch(f"/api/v1/sos/{b}/status", json={"status": "resolved"}, headers=d)
    client.patch(f"/api/v1/sos/{b}/status", json={"status": "open"}, headers=d)  # refused: not logged

    hist = client.get(f"/api/v1/sos/{a}").json()["history"]
    assert [h["action"] for h in hist] == ["incident.status", "sos.ack"]  # newest first
    assert hist[1]["actor"] == "priya" and hist[1]["actor_name"] == "Priya Sharma"
    assert hist[1]["actor_role"] == "dispatcher" and hist[1]["detail"]["message"] == "Boat coming"
    assert [h["action"] for h in client.get(f"/api/v1/sos/{b}").json()["history"]] == ["sos.status", "incident.status"]

    log = client.get("/api/v1/audit", params={"action": "sos."}).json()
    assert log["total"] == 2 and {e["action"] for e in log["items"]} == {"sos.ack", "sos.status"}
    assert client.get("/api/v1/audit", params={"actor": "priya"}).json()["total"] == 3


def test_logins_and_account_changes_are_logged(client: TestClient) -> None:
    client.post("/api/v1/auth/login", json={"username": "tester", "password": "wrong"})
    client.post("/api/v1/auth/login", json={"username": "tester", "password": TEST_PASSWORD})
    client.post("/api/v1/operators", json={"username": "new1", "name": "New", "role": "viewer", "password": "long-enough"})
    actions = [e["action"] for e in client.get("/api/v1/audit").json()["items"]]
    assert actions == ["operator.create", "auth.login", "auth.login_failed"]
    failed = client.get("/api/v1/audit", params={"action": "auth.login_failed"}).json()["items"][0]
    assert failed["actor"] == "tester" and failed["actor_role"] == ""


def test_demo_reset_keeps_accounts_and_log(client: TestClient) -> None:
    sync(client, [make_msg()])
    assert client.post("/api/v1/demo/reset").status_code == 200
    assert client.get("/api/v1/sos").json()["total"] == 0
    assert [o["username"] for o in client.get("/api/v1/operators").json()] == ["tester"]
    assert client.get("/api/v1/audit", params={"action": "demo."}).json()["items"][0]["action"] == "demo.reset"
