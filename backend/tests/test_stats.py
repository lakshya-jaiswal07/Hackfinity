from tests.conftest import make_msg, sync


def test_stats_empty(client):
    s = client.get("/api/v1/stats").json()
    assert s["total"] == 0 and s["avg_hop_count"] == 0
    assert s["by_status"] == {"open": 0, "acknowledged": 0, "dispatched": 0, "resolved": 0}


def test_stats_counts(client):
    a = make_msg(urgency=0, people_count=4, hop_count=0, relay_path=["phone-origin"])
    b = make_msg(urgency=0, people_count=2, hop_count=3, relay_path=["phone-origin", "r1", "r2", "r3"])
    c = make_msg(urgency=2, people_count=1, hop_count=2)
    status_msg = make_msg(type="STATUS", urgency=None, needs=[], people_count=50)
    sync(client, [a, b, c, status_msg])
    sync(client, [{**a, "relay_path": ["phone-origin", "z"], "hop_count": 1}], gateway="gw-2")
    client.post(f"/api/v1/sos/{a['id']}/ack", json={"responder": "r", "message": "m"})
    client.patch(f"/api/v1/sos/{c['id']}/status", json={"status": "resolved"})

    s = client.get("/api/v1/stats").json()
    assert s["total"] == 3  # STATUS excluded
    assert s["by_status"] == {"open": 1, "acknowledged": 1, "dispatched": 0, "resolved": 1}
    assert s["by_urgency"] == {"0": 2, "1": 0, "2": 1}
    assert s["total_people_affected"] == 7
    assert s["avg_hop_count"] == round((0 + 3 + 2) / 3, 2)
    assert s["total_sightings"] == 5
    assert s["total_acks"] == 1
