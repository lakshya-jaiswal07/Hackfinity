"""Location + note encrypted to the server: relays can't read them, the server can."""
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app import security
from tests.conftest import make_msg, sync

FIXTURE = Path(__file__).parent / "fixtures" / "android_sealed_message.json"


def _signed(key: ec.EllipticCurvePrivateKey, **kw) -> dict:
    m = make_msg(**kw)
    m["public_key"] = security.public_key_b64(key)
    m["signature"] = security.sign(key, security.canonical(security.message_fields(m)))
    return m


def _sealed(m: dict) -> dict:
    blob = security.seal(security.encryption_key().public_key(), m["id"], {k: m.get(k) for k in security.SEALED_FIELDS})
    return {**m, "lat": 0.0, "lng": 0.0, "note": None, "sealed": blob}


def test_sealed_message_is_decrypted_and_signature_still_verifies(client: TestClient) -> None:
    m = _signed(ec.generate_private_key(ec.SECP256R1()), lat=19.076, lng=72.8777, note="Roof, 3 kids")
    sid = sync(client, [_sealed(m)])["accepted"][0]
    d = client.get(f"/api/v1/sos/{sid}").json()
    assert (d["lat"], d["lng"], d["note"], d["signature_status"]) == (19.076, 72.8777, "Roof, 3 kids", "verified")


def test_tampered_or_moved_blob_is_rejected(client: TestClient) -> None:
    s = _sealed(make_msg())
    broken = {**s, "sealed": s["sealed"][:-6] + "AAAAAA"}
    moved = {**make_msg(), "lat": 0.0, "lng": 0.0, "sealed": s["sealed"]}  # blob bound to another id
    res = sync(client, [broken, moved])
    assert [r["reason"] for r in res["rejected"]] == ["invalid", "invalid"]
    assert res["accepted"] == []


def test_server_key_exposes_encryption_key(anon: TestClient) -> None:
    k = anon.get("/api/v1/server-key").json()
    assert k["encryption_key"] and k["encryption_key"] != k["public_key"]


def test_blob_sealed_on_android_decrypts() -> None:
    """Cross-language check: SealerTest (Kotlin) sealed this for the test server key."""
    f = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert security.unseal(f["sealed"], f["id"]) == f["expected"]
