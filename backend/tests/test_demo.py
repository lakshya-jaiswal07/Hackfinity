"""Demo mode: scripted scenarios run through the real code path."""
import pytest

from app.config import get_settings
from tests.conftest import FakeClock, T0


@pytest.fixture
def ticking(clock: FakeClock) -> FakeClock:
    clock.tick_ms = 1000  # every clock read moves time forward, like a real scenario
    return clock


def test_story_round_trip(client, ticking):
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.receive_json()
        assert client.post("/api/v1/demo/story", params={"pace": 0, "wait": True}).status_code == 200
        steps, done = [], None
        while done is None:
            ev = ws.receive_json()
            if ev["type"] == "demo.step":
                steps.append(ev)
            elif ev["type"] == "demo.done":
                done = ev
    assert [s["step"] for s in steps][0] == 1 and steps[-1]["step"] == 9
    assert steps[-1]["phone"]["verified"] is True  # Asha's phone could verify the ACK

    sos = client.get(f"/api/v1/sos/{done['sos_id']}").json()
    assert sos["relay_path"] == ["phone-asha", "phone-ravi", "phone-meera"]
    assert sos["signature_status"] == "verified"
    assert sos["sighting_count"] == 2  # also arrived via phone-kiran
    assert sos["incident_size"] == 3  # merged with the two neighbours
    assert sos["status"] == "acknowledged" and len(sos["acks"]) == 1


def test_story_twice_keeps_device_keys(client, ticking):
    client.post("/api/v1/demo/story", params={"pace": 0, "wait": True})
    client.post("/api/v1/demo/story", params={"pace": 0, "wait": True})
    items = client.get("/api/v1/sos", params={"limit": 500}).json()["items"]
    assert {i["signature_status"] for i in items} == {"verified"}


def test_flood_and_reset(client, ticking):
    r = client.post("/api/v1/demo/flood", params={"count": 20, "pace": 0, "wait": True})
    assert r.status_code == 200
    stats = client.get("/api/v1/stats").json()
    assert stats["total"] == 20
    statuses = {i["signature_status"] for i in client.get("/api/v1/sos", params={"limit": 500}).json()["items"]}
    assert "invalid" in statuses  # the deliberately tampered message
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.receive_json()
        assert client.post("/api/v1/demo/reset").status_code == 200
        assert ws.receive_json() == {"type": "reset"}
    assert client.get("/api/v1/stats").json()["total"] == 0


def test_demo_state_and_disabled(client, monkeypatch):
    assert client.get("/api/v1/demo").json() == {"enabled": True, "running": None}
    monkeypatch.setattr(get_settings(), "demo_mode", False)
    assert client.post("/api/v1/demo/reset").status_code == 404
    assert client.post("/api/v1/demo/story").status_code == 404
