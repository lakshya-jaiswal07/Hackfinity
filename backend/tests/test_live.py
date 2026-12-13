"""WebSocket live feed: every state change is pushed to connected dashboards."""
import asyncio

from app.live import LiveHub, hub
from tests.conftest import T0, make_msg, sync


def _next(ws, type_: str) -> dict:
    """Read events until one of the given type arrives (skips pings)."""
    for _ in range(10):
        ev = ws.receive_json()
        if ev["type"] == type_:
            return ev
    raise AssertionError(f"no {type_} event")


def test_hello_on_connect(client):
    with client.websocket_connect("/api/v1/ws") as ws:
        assert ws.receive_json() == {"type": "hello", "server_time": T0}
    assert hub.subscriber_count == 0  # cleaned up after disconnect


def test_sync_pushes_upserts_and_stats(client):
    m1, m2 = make_msg(), make_msg(urgency=2, needs=["SHELTER"])
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.receive_json()  # hello
        sync(client, [m1, m2])
        ev = _next(ws, "sos.upsert")
        assert sorted(i["id"] for i in ev["items"]) == sorted([m1["id"], m2["id"]])
        assert ev["items"][0]["status"] == "open"
        stats = _next(ws, "stats")
        assert stats["item"]["total"] == 2

        # re-delivery via another gateway -> sighting_count change is pushed
        sync(client, [{**m1, "relay_path": ["phone-origin", "gw-2"], "hop_count": 1}], gateway="gw-2")
        ev = _next(ws, "sos.upsert")
        by_id = {i["id"]: i for i in ev["items"]}
        assert by_id[m1["id"]]["sighting_count"] == 2
        # m1 and m2 are at the same spot -> same incident -> the sibling is re-sent too
        assert set(by_id) == {m1["id"], m2["id"]}


def test_identical_retry_pushes_nothing(client):
    m = make_msg()
    sync(client, [m])
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.receive_json()
        sync(client, [m])  # no change in DB
        client.patch(f"/api/v1/sos/{m['id']}/status", json={"status": "dispatched"})
        ev = _next(ws, "sos.upsert")  # first event must be from the PATCH, not the retry
        assert ev["items"][0]["status"] == "dispatched"


def test_ack_pushes_ack_and_status(client):
    m = make_msg()
    sync(client, [m])
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.receive_json()
        client.post(f"/api/v1/sos/{m['id']}/ack", json={"responder": "Team 1", "message": "On our way"})
        ack = _next(ws, "ack.created")
        assert ack["item"]["ack_for"] == m["id"] and ack["item"]["message"] == "On our way"
        up = _next(ws, "sos.upsert")
        assert up["items"][0]["status"] == "acknowledged"


def test_failed_actions_push_nothing(client):
    m = make_msg()
    sync(client, [m])
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.receive_json()
        assert client.patch(f"/api/v1/sos/{m['id']}/status", json={"status": "open"}).status_code == 409
        assert client.post("/api/v1/sos/nope/ack", json={"responder": "a", "message": "b"}).status_code == 404
        client.patch(f"/api/v1/sos/{m['id']}/status", json={"status": "resolved"})
        assert _next(ws, "sos.upsert")["items"][0]["status"] == "resolved"


def test_hub_overflow_sends_resync():
    async def run() -> list[dict]:
        h = LiveHub()
        sub = h.subscribe()
        for i in range(1005):
            h.publish({"type": "x", "i": i})
        await asyncio.sleep(0)  # let call_soon_threadsafe callbacks run
        out = []
        while not sub.queue.empty():
            out.append(sub.queue.get_nowait())
        return out

    events = asyncio.run(run())
    assert {"type": "resync"} in events
    assert len(events) < 1005


def test_dashboard_served(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/dashboard/story/"
    page = client.get("/dashboard/")
    assert page.status_code == 200 and "CrisisNet" in page.text
    welcome = client.get("/dashboard/story/")
    assert welcome.status_code == 200 and 'href="/dashboard/"' in welcome.text
