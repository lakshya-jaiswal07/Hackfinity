from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app import security
from tests.conftest import T0, HOUR, make_msg, sync

URL = "/api/v1/sms/inbound?key=test-sms-key"


def sms_text(m: dict) -> str:
    codes = {v: k for k, v in {"M": "MEDICAL", "T": "TRAPPED", "F": "FOOD_WATER", "E": "EVACUATION",
                               "S": "SHELTER", "O": "OTHER"}.items()}
    return "|".join(["CN1", m["id"], m["origin_device_id"], security._e6(m["lat"]), security._e6(m["lng"]),
                     str(int(m["accuracy_m"])), str(m["urgency"]), "".join(codes[n] for n in m["needs"]),
                     str(m["people_count"]), str(m["created_at"]), str(m["expires_at"]),
                     m.get("signature") or "", m.get("note") or ""])


def _signed(key, **kw) -> dict:
    m = make_msg(**kw)
    m["public_key"] = security.public_key_b64(key)
    m["signature"] = security.sign(key, security.canonical(security.message_fields(m)))
    return m


def test_twilio_style_sms_creates_sos(client: TestClient) -> None:
    m = make_msg(note="Water | rising fast", needs=["TRAPPED", "MEDICAL"])
    r = client.post(URL, data={"From": "+911234567890", "Body": sms_text(m)})
    assert r.status_code == 200 and "received" in r.text and r.text.startswith("<Response>")
    d = client.get(f"/api/v1/sos/{m['id']}").json()
    assert d["note"] == "Water | rising fast" and d["first_gateway_device_id"] == "sms-gateway"
    assert d["signature_status"] == "unsigned"


def test_sms_signature_checked_against_pinned_key(client: TestClient) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    sync(client, [_signed(key)])  # device seen once over the mesh -> key pinned
    good = _signed(key)
    r = client.post(URL, json={"from": "+91", "body": sms_text(good)})
    assert r.json()["ok"]
    assert client.get(f"/api/v1/sos/{good['id']}").json()["signature_status"] == "verified"
    forged = {**_signed(key), "note": "changed"}
    client.post(URL, json={"body": sms_text(forged)})
    assert client.get(f"/api/v1/sos/{forged['id']}").json()["signature_status"] == "invalid"


def test_same_sos_by_sms_and_mesh_is_stored_once(client: TestClient) -> None:
    m = make_msg()
    client.post(URL, data={"Body": sms_text(m)})
    assert sync(client, [m])["duplicates"] == [m["id"]]


def test_bad_key_bad_text_expired(anon: TestClient) -> None:
    assert anon.post("/api/v1/sms/inbound?key=wrong", data={"Body": "x"}).status_code == 403
    r = anon.post(URL, json={"body": "hello"})
    assert r.status_code == 200 and not r.json()["ok"]
    old = make_msg(created_at=T0 - 30 * HOUR, expires_at=T0 - 6 * HOUR)
    assert "rejected" in anon.post(URL, json={"body": sms_text(old)}).json()["reply"]


def test_gateway_app_json_formats(client: TestClient) -> None:
    """Free Android forwarding apps name the text field differently; all of them must work."""
    for wrap in (lambda t: {"from": "+91", "text": t, "sentStamp": 1, "sim": "sim1"},     # SMS to URL Forwarder
                 lambda t: {"event": "sms:received", "payload": {"message": t, "phoneNumber": "+91"}},  # SMS Gateway for Android
                 lambda t: {"from": "+91", "message": t}):
        m = make_msg()
        r = client.post(URL, json=wrap(sms_text(m)))
        assert r.status_code == 200 and r.json()["ok"] is True, r.text
        assert client.get(f"/api/v1/sos/{m['id']}").status_code == 200
    r = client.post(URL, json={"from": "+91", "text": "Your OTP is 123456"})  # ordinary texts are ignored
    assert r.status_code == 200 and r.json()["ok"] is False
