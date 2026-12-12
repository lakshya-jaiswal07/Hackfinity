"""Incident merging: several reports about the same place become one incident."""
from tests.conftest import HOUR, T0, make_msg, sync

SPOT = (12.935, 77.624)


def near(dlat_m: float = 0, dlng_m: float = 0, **kw):
    return make_msg(lat=SPOT[0] + dlat_m / 111_320, lng=SPOT[1] + dlng_m / 108_800, **kw)


def _sos(client, sid):
    return client.get(f"/api/v1/sos/{sid}").json()


def test_nearby_reports_merge(client):
    a, b, c = near(), near(40), near(0, 90)
    far = near(2000)
    sync(client, [a, b, c, far])
    ids = {_sos(client, x["id"])["incident_id"] for x in (a, b, c)}
    assert len(ids) == 1
    assert _sos(client, a["id"])["incident_size"] == 3
    assert _sos(client, far["id"])["incident_id"] not in ids
    assert _sos(client, far["id"])["incident_size"] == 1


def test_time_window_separates(client, clock):
    a = near()
    sync(client, [a])
    clock.advance(3 * HOUR)  # same spot, 3 hours later -> a new incident
    later = near(10, created_at=T0 + 3 * HOUR - 60_000, expires_at=T0 + 30 * HOUR)
    sync(client, [later])
    assert _sos(client, a["id"])["incident_id"] != _sos(client, later["id"])["incident_id"]


def test_resolved_incident_not_reused(client):
    a = near()
    sync(client, [a])
    client.patch(f"/api/v1/sos/{a['id']}/status", json={"status": "resolved"})
    b = near(20)
    sync(client, [b])
    assert _sos(client, a["id"])["incident_id"] != _sos(client, b["id"])["incident_id"]


def test_status_messages_not_clustered(client):
    s = near(type="STATUS", urgency=None, needs=[])
    sync(client, [s])
    assert client.get(f"/api/v1/sos/{s['id']}").json()["incident_id"] is None


def test_list_and_get_incidents(client):
    a, b = near(urgency=1, people_count=2, needs=["SHELTER"]), near(30, urgency=0, people_count=4, needs=["TRAPPED"])
    lone = near(5000)
    sync(client, [a, b, lone])
    incs = client.get("/api/v1/incidents").json()
    assert len(incs) == 1  # default min_reports=2
    inc = incs[0]
    assert inc["report_count"] == 2 and inc["people_reported"] == 6 and inc["max_urgency"] == 0
    assert inc["needs"] == ["SHELTER", "TRAPPED"] and inc["status"] == "open"
    assert set(inc["sos_ids"]) == {a["id"], b["id"]}
    assert len(client.get("/api/v1/incidents", params={"min_reports": 1}).json()) == 2
    assert client.get(f"/api/v1/incidents/{inc['id']}").json()["report_count"] == 2
    assert client.get("/api/v1/incidents/999").status_code == 404
    assert client.get("/api/v1/stats").json()["incidents"] == 1


def test_ack_whole_incident(client, clock):
    a, b, c = near(), near(20), near(40)
    sync(client, [a, b, c])
    client.patch(f"/api/v1/sos/{c['id']}/status", json={"status": "resolved"})
    inc_id = _sos(client, a["id"])["incident_id"]
    r = client.post(f"/api/v1/incidents/{inc_id}/ack", json={"responder": "Team 2", "message": "Boat coming"})
    assert r.status_code == 201
    assert {x["ack_for"] for x in r.json()} == {a["id"], b["id"]}  # resolved report skipped
    assert _sos(client, a["id"])["status"] == "acknowledged"
    clock.advance(1)
    assert len(sync(client, [], last_ack_sync=0)["acks"]) == 2  # both travel back to the mesh


def test_incident_status_forward_only(client):
    a, b = near(), near(20)
    sync(client, [a, b])
    client.patch(f"/api/v1/sos/{b['id']}/status", json={"status": "resolved"})
    inc_id = _sos(client, a["id"])["incident_id"]
    r = client.patch(f"/api/v1/incidents/{inc_id}/status", json={"status": "dispatched"})
    assert r.status_code == 200
    assert _sos(client, a["id"])["status"] == "dispatched"
    assert _sos(client, b["id"])["status"] == "resolved"  # never moved backwards
    assert client.patch(f"/api/v1/incidents/{inc_id}/status", json={"status": "acknowledged"}).status_code == 409
