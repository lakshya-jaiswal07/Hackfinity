"""Rescue teams: managing them, sending them to reports and sites, workload, and the log."""
from fastapi.testclient import TestClient

from tests.conftest import add_operator, bearer, make_msg, sync

API = "/api/v1"


def _team(client: TestClient, name: str = "Boat Alpha", kind: str = "BOAT", contact: str | None = "VHF 16") -> dict:
    r = client.post(f"{API}/teams", json={"name": name, "kind": kind, "contact": contact})
    assert r.status_code == 201, r.text
    return r.json()


def _sos(client: TestClient, sid: str) -> dict:
    return client.get(f"{API}/sos/{sid}").json()


def test_admin_manages_teams_and_others_only_read(client: TestClient, session_factory, clock) -> None:
    t = _team(client, "  Boat   Alpha ")
    assert t["name"] == "Boat Alpha" and t["kind"] == "BOAT" and t["active"] and t["assigned"] == 0
    assert client.post(f"{API}/teams", json={"name": "boat alpha", "kind": "BOAT"}).status_code == 409
    r = client.patch(f"{API}/teams/{t['id']}", json={"name": "Boat A", "contact": "", "active": False})
    assert r.status_code == 200
    assert r.json()["name"] == "Boat A" and r.json()["contact"] is None and not r.json()["active"]
    assert client.patch(f"{API}/teams/999", json={"active": True}).status_code == 404

    d = bearer(add_operator(session_factory, "dan", "dispatcher"), clock)
    v = bearer(add_operator(session_factory, "vic", "viewer"), clock)
    assert client.get(f"{API}/teams", headers=v).status_code == 200
    assert client.post(f"{API}/teams", json={"name": "X"}, headers=d).status_code == 403
    assert client.patch(f"{API}/teams/{t['id']}", json={"active": True}, headers=d).status_code == 403


def test_sending_a_team_dispatches_and_tells_the_person(client: TestClient, session_factory, clock) -> None:
    sid = sync(client, [make_msg()])["accepted"][0]
    team = _team(client)
    d = bearer(add_operator(session_factory, "dan", "dispatcher", "Dan Rao"), clock)
    r = client.post(f"{API}/sos/{sid}/assign", headers=d,
                    json={"team_id": team["id"], "message": "Boat Alpha is on the way to you."})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "dispatched"
    assert out["team"] == {"id": team["id"], "name": "Boat Alpha", "kind": "BOAT"}
    assert out["assigned_at"] == clock()

    detail = _sos(client, sid)
    assert [a["responder"] for a in detail["acks"]] == ["Boat Alpha"]       # the ACK comes from the team
    assert detail["acks"][0]["signature"]
    assert detail["history"][0]["action"] == "sos.assign" and detail["history"][0]["actor"] == "dan"
    # the ACK reaches the mesh on the next gateway sync
    clock.advance(1000)
    assert [a["ack_for"] for a in sync(client, [], last_ack_sync=0)["acks"]] == [sid]

    t = client.get(f"{API}/teams").json()[0]
    assert t["assigned"] == 1 and t["people"] == 3 and t["sos_ids"] == [sid]


def test_reassign_unassign_and_conflicts(client: TestClient) -> None:
    sid = sync(client, [make_msg()])["accepted"][0]
    a, b = _team(client, "Boat Alpha"), _team(client, "Medic 1", "MEDICAL")
    assert client.post(f"{API}/sos/{sid}/assign", json={"team_id": a["id"]}).status_code == 200
    assert _sos(client, sid)["acks"] == []                                   # no message, no ACK
    r = client.post(f"{API}/sos/{sid}/assign", json={"team_id": a["id"]})
    assert r.status_code == 409 and "already" in r.json()["detail"]
    # same team again WITH a message is a fresh reply from the team, not a conflict
    assert client.post(f"{API}/sos/{sid}/assign", json={"team_id": a["id"], "message": "5 min away"}).status_code == 200

    assert client.post(f"{API}/sos/{sid}/assign", json={"team_id": b["id"]}).json()["team"]["name"] == "Medic 1"
    hist = _sos(client, sid)["history"]
    assert hist[0]["detail"]["from"] == "Boat Alpha" and hist[0]["detail"]["team"] == "Medic 1"

    r = client.post(f"{API}/sos/{sid}/assign", json={"team_id": None})
    assert r.status_code == 200 and r.json()["team"] is None
    assert r.json()["status"] == "dispatched"                                 # status never moves back
    assert _sos(client, sid)["history"][0]["action"] == "sos.unassign"
    assert client.post(f"{API}/sos/{sid}/assign", json={"team_id": None}).status_code == 409

    client.patch(f"{API}/teams/{a['id']}", json={"active": False})
    r = client.post(f"{API}/sos/{sid}/assign", json={"team_id": a["id"]})
    assert r.status_code == 409 and "off duty" in r.json()["detail"]
    assert client.post(f"{API}/sos/{sid}/assign", json={"team_id": 999}).status_code == 404
    assert client.post(f"{API}/sos/nope/assign", json={"team_id": b["id"]}).status_code == 404

    client.patch(f"{API}/sos/{sid}/status", json={"status": "resolved"})
    r = client.post(f"{API}/sos/{sid}/assign", json={"team_id": b["id"]})
    assert r.status_code == 409 and "resolved" in r.json()["detail"]


def test_resolved_reports_free_the_team(client: TestClient) -> None:
    ids = sync(client, [make_msg(lat=12.0), make_msg(lat=13.0)])["accepted"]
    team = _team(client)
    for sid in ids:
        client.post(f"{API}/sos/{sid}/assign", json={"team_id": team["id"]})
    assert client.get(f"{API}/teams").json()[0]["assigned"] == 2
    client.patch(f"{API}/sos/{ids[0]}/status", json={"status": "resolved"})
    t = client.get(f"{API}/teams").json()[0]
    assert t["assigned"] == 1 and t["sos_ids"] == [ids[1]]
    assert _sos(client, ids[0])["team"]["name"] == "Boat Alpha"               # still shows who went


def test_send_a_team_to_a_whole_site(client: TestClient) -> None:
    msgs = [make_msg(lat=12.97 + i * 0.0002) for i in range(3)]
    ids = sync(client, msgs)["accepted"]
    client.patch(f"{API}/sos/{ids[2]}/status", json={"status": "resolved"})
    inc = _sos(client, ids[0])["incident_id"]
    team = _team(client, "NDRF Search 2", "SEARCH")
    r = client.post(f"{API}/incidents/{inc}/assign", json={"team_id": team["id"], "message": "Search team coming"})
    assert r.status_code == 200, r.text
    assert r.json()["status_counts"]["dispatched"] == 2
    assert [_sos(client, i)["team"] for i in ids[:2]] == [{"id": team["id"], "name": "NDRF Search 2", "kind": "SEARCH"}] * 2
    assert _sos(client, ids[2])["team"] is None                               # resolved reports are left alone
    assert len(_sos(client, ids[0])["acks"]) == 1
    assert _sos(client, ids[1])["history"][0]["action"] == "incident.assign"
    assert client.post(f"{API}/incidents/{inc}/assign", json={"team_id": team["id"]}).status_code == 409
    assert client.post(f"{API}/incidents/{inc}/assign", json={"team_id": None}).status_code == 200
    assert client.post(f"{API}/incidents/999/assign", json={"team_id": team["id"]}).status_code == 404


def test_teams_survive_demo_reset_and_seed(client: TestClient, session_factory, clock, monkeypatch) -> None:
    from app.config import get_settings
    from app.services.team_service import DEMO_TEAMS, seed_demo_teams

    monkeypatch.setattr(get_settings(), "demo_mode", True)
    sid = sync(client, [make_msg()])["accepted"][0]
    team = _team(client)
    client.post(f"{API}/sos/{sid}/assign", json={"team_id": team["id"]})
    assert client.post(f"{API}/demo/reset").status_code == 200
    teams = client.get(f"{API}/teams").json()
    assert [t["name"] for t in teams] == ["Boat Alpha"] and teams[0]["assigned"] == 0

    with session_factory() as db:
        assert seed_demo_teams(db, clock()) == 0                              # teams exist: nothing added
    with session_factory() as db:
        from app.models import Team
        db.query(Team).delete()
        db.commit()
        assert seed_demo_teams(db, clock()) == len(DEMO_TEAMS)


def test_field_updates_cannot_get_a_team(client: TestClient) -> None:
    sid = sync(client, [make_msg()])["accepted"][0]
    upd = sync(client, [make_msg(type="STATUS", ref_id=sid, urgency=None, needs=[])])["accepted"][0]
    team = _team(client)
    assert client.post(f"{API}/sos/{upd}/assign", json={"team_id": team["id"]}).status_code == 409
