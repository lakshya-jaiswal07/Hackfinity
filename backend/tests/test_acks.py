from tests.conftest import HOUR, T0, make_msg, sync


def _ack(client, sos_id, msg="Rescue team en route, ETA 20 min"):
    return client.post(f"/api/v1/sos/{sos_id}/ack", json={"responder": "NDRF Team 4", "message": msg})


def test_ack_creates_and_sets_acknowledged(client):
    m = make_msg()
    sync(client, [m])
    r = _ack(client, m["id"])
    assert r.status_code == 201
    ack = r.json()
    assert ack["type"] == "ACK" and ack["ack_for"] == m["id"]
    assert ack["created_at"] == T0 and ack["expires_at"] == T0 + 24 * HOUR
    detail = client.get(f"/api/v1/sos/{m['id']}").json()
    assert detail["status"] == "acknowledged"
    assert [a["id"] for a in detail["acks"]] == [ack["id"]]


def test_ack_returned_when_cursor_older_not_when_newer(client, clock):
    m = make_msg()
    first = sync(client, [m])
    assert first["acks"] == []
    cursor = first["server_time"]  # T0

    clock.advance(1000)
    ack = _ack(client, m["id"]).json()  # created at T0+1000
    clock.advance(1000)

    res = sync(client, [], gateway="gw-2", last_ack_sync=cursor)
    assert [a["id"] for a in res["acks"]] == [ack["id"]]
    # the gateway stores server_time; the next sync must not return it again
    res2 = sync(client, [], gateway="gw-2", last_ack_sync=res["server_time"])
    assert res2["acks"] == []
    # a cursor newer than the ACK excludes it
    assert sync(client, [], last_ack_sync=T0 + 1500)["acks"] == []
    # null cursor -> every live ACK
    assert len(sync(client, [], last_ack_sync=None)["acks"]) == 1


def test_ack_same_millisecond_not_lost(client, clock):
    """An ACK created in the same ms as a sync is delivered by the following sync."""
    m = make_msg()
    sync(client, [m])
    ack = _ack(client, m["id"]).json()  # created_at == T0
    res = sync(client, [], last_ack_sync=None)  # server_time == T0; window [.., T0) excludes it
    assert res["acks"] == []
    clock.advance(1)
    res2 = sync(client, [], last_ack_sync=res["server_time"])  # window [T0, T0+1)
    assert [a["id"] for a in res2["acks"]] == [ack["id"]]


def test_expired_acks_not_returned(client, clock):
    m = make_msg(expires_at=T0 + 100 * HOUR)
    sync(client, [m])
    _ack(client, m["id"])
    clock.advance(25 * HOUR)
    assert sync(client, [], last_ack_sync=None)["acks"] == []


def test_ack_does_not_move_status_backwards(client):
    m = make_msg()
    sync(client, [m])
    client.patch(f"/api/v1/sos/{m['id']}/status", json={"status": "resolved"})
    assert _ack(client, m["id"], "Closing the case").status_code == 201
    assert client.get(f"/api/v1/sos/{m['id']}").json()["status"] == "resolved"


def test_ack_validation_and_404(client):
    m = make_msg()
    sync(client, [m])
    assert _ack(client, m["id"], "x" * 141).status_code == 422
    assert _ack(client, "missing").status_code == 404
