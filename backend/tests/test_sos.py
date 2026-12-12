from tests.conftest import HOUR, T0, make_msg, sync


def test_list_sorted_urgency_then_oldest(client):
    a = make_msg(urgency=2, created_at=T0 - 5 * HOUR)
    b = make_msg(urgency=0, created_at=T0 - 1 * HOUR)
    c = make_msg(urgency=0, created_at=T0 - 3 * HOUR)
    d = make_msg(urgency=1, created_at=T0 - 9 * HOUR)
    sync(client, [a, b, c, d])
    body = client.get("/api/v1/sos").json()
    assert body["total"] == 4
    assert [i["id"] for i in body["items"]] == [c["id"], b["id"], d["id"], a["id"]]


def test_list_filters_and_pagination(client, clock):
    early = make_msg(urgency=1)
    sync(client, [early])
    clock.advance(60_000)
    late = [make_msg(urgency=0), make_msg(urgency=1), make_msg(urgency=1)]
    sync(client, late)
    status_msg = make_msg(type="STATUS", urgency=None, needs=[])
    sync(client, [status_msg])

    assert client.get("/api/v1/sos", params={"urgency": 1}).json()["total"] == 3
    since = client.get("/api/v1/sos", params={"since": T0 + 1}).json()
    assert since["total"] == 3 and early["id"] not in [i["id"] for i in since["items"]]
    page = client.get("/api/v1/sos", params={"limit": 2, "offset": 1}).json()
    assert page["total"] == 4 and len(page["items"]) == 2
    assert client.get("/api/v1/sos", params={"type": "STATUS"}).json()["total"] == 1
    assert client.get("/api/v1/sos", params={"type": "ALL"}).json()["total"] == 5

    client.patch(f"/api/v1/sos/{late[0]['id']}/status", json={"status": "dispatched"})
    disp = client.get("/api/v1/sos", params={"status": "dispatched"}).json()
    assert [i["id"] for i in disp["items"]] == [late[0]["id"]]


def test_list_rejects_bad_params(client):
    assert client.get("/api/v1/sos", params={"urgency": 7}).status_code == 422
    assert client.get("/api/v1/sos", params={"status": "nope"}).status_code == 422


def test_detail_includes_sightings(client):
    m = make_msg()
    sync(client, [m], gateway="gw-1")
    sync(client, [{**m, "relay_path": ["phone-origin", "q"], "hop_count": 1}], gateway="gw-2")
    r = client.get(f"/api/v1/sos/{m['id']}")
    assert r.status_code == 200
    body = r.json()
    assert body["sighting_count"] == 2
    assert [s["gateway_device_id"] for s in body["sightings"]] == ["gw-1", "gw-2"]
    assert body["acks"] == []


def test_detail_404(client):
    assert client.get("/api/v1/sos/does-not-exist").status_code == 404


def test_status_forward_ok_backward_rejected(client, clock):
    m = make_msg()
    sync(client, [m])
    url = f"/api/v1/sos/{m['id']}/status"
    clock.advance(1000)
    r = client.patch(url, json={"status": "dispatched"})  # forward skip allowed
    assert r.status_code == 200
    assert r.json()["status"] == "dispatched"
    assert r.json()["updated_at"] == T0 + 1000
    assert client.patch(url, json={"status": "acknowledged"}).status_code == 409  # backwards
    assert client.patch(url, json={"status": "dispatched"}).status_code == 409  # same
    assert client.patch(url, json={"status": "resolved"}).status_code == 200
    assert client.patch(url, json={"status": "open"}).status_code == 409


def test_status_invalid_value_and_missing(client):
    m = make_msg()
    sync(client, [m])
    assert client.patch(f"/api/v1/sos/{m['id']}/status", json={"status": "flying"}).status_code == 422
    assert client.patch("/api/v1/sos/nope/status", json={"status": "resolved"}).status_code == 404
