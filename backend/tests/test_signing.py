"""Message signing: phones sign SOS, the server signs ACKs (Phase 4)."""
import base64

from cryptography.hazmat.primitives.asymmetric import ec

from app import security
from app.demo.generator import DemoPhones
from app.models import SosMessage
from tests.conftest import make_msg, sync

# Shared test vector: the Android app's unit test asserts the very same string.
VECTOR_MSG = {
    "id": "3f1c2a9e-8d4b-4c1e-9a7f-2b6d5e8c1a0f", "type": "SOS", "ref_id": None, "origin_device_id": "phone-a1",
    "lat": 12.9716, "lng": 77.5946, "urgency": 0, "needs": ["TRAPPED", "MEDICAL"], "people_count": 3,
    "note": "Help | ünïcode 🌊", "created_at": 1765526400000, "expires_at": 1765612800000,
}
VECTOR_CANONICAL = ("16:crisisnet-sos-v1,36:3f1c2a9e-8d4b-4c1e-9a7f-2b6d5e8c1a0f,3:SOS,0:,8:phone-a1,8:12971600,"
                    "8:77594600,1:0,15:MEDICAL,TRAPPED,1:3,21:Help | ünïcode 🌊,13:1765526400000,13:1765612800000,")


def _signed(**overrides):
    return DemoPhones().sign(make_msg(**overrides))


def test_canonical_vector():
    assert security.canonical(security.message_fields(VECTOR_MSG)).decode() == VECTOR_CANONICAL


def test_canonical_is_unambiguous():
    a = security.canonical(["a|1", "2"])
    b = security.canonical(["a", "1|2"])
    assert a != b


def test_signed_message_verified(client, db):
    m = _signed()
    sync(client, [m])
    assert db.get(SosMessage, m["id"]).signature_status == "verified"
    assert client.get(f"/api/v1/sos/{m['id']}").json()["signature_status"] == "verified"


def test_relay_changes_do_not_break_signature(client, db):
    m = _signed()
    relayed = {**m, "hop_count": 5, "relay_path": ["phone-origin", "a", "b", "c", "d", "e"]}
    sync(client, [relayed])
    assert db.get(SosMessage, m["id"]).signature_status == "verified"


def test_tampered_message_flagged_not_dropped(client, db):
    m = {**_signed(), "note": "changed by a relay"}
    res = sync(client, [m])
    assert res["accepted"] == [m["id"]]  # never drop a possible SOS...
    assert db.get(SosMessage, m["id"]).signature_status == "invalid"  # ...but flag it


def test_unsigned_and_broken_inputs(client, db):
    unsigned = make_msg()
    no_key = {**_signed(), "public_key": None}
    garbage = {**_signed(), "public_key": "not base64!!", "signature": "%%%"}
    sync(client, [unsigned, no_key, garbage])
    assert db.get(SosMessage, unsigned["id"]).signature_status == "unsigned"
    assert db.get(SosMessage, no_key["id"]).signature_status == "invalid"
    assert db.get(SosMessage, garbage["id"]).signature_status == "invalid"


def test_device_key_pinning(client, db):
    first = _signed(origin_device_id="phone-x")
    sync(client, [first])
    # someone else signs a message claiming to be phone-x with a different key
    imposter_key = ec.generate_private_key(ec.SECP256R1())
    fake = make_msg(origin_device_id="phone-x")
    fake.update(public_key=security.public_key_b64(imposter_key),
                signature=security.sign(imposter_key, security.canonical(security.message_fields(fake))))
    second = _signed(origin_device_id="phone-x")  # same real phone again
    sync(client, [fake, second])
    assert db.get(SosMessage, first["id"]).signature_status == "verified"
    assert db.get(SosMessage, fake["id"]).signature_status == "key_mismatch"
    assert db.get(SosMessage, second["id"]).signature_status == "verified"


def test_acks_are_signed_by_server(client, clock):
    m = make_msg()
    sync(client, [m])
    ack = client.post(f"/api/v1/sos/{m['id']}/ack", json={"responder": "Team", "message": "Coming"}).json()
    key = client.get("/api/v1/server-key").json()
    assert key["algorithm"] == "ECDSA_P256_SHA256"
    data = security.canonical(security.ack_fields(ack))
    assert security.verify(key["public_key"], ack["signature"], data)
    assert not security.verify(key["public_key"], ack["signature"], data.replace(b"Coming", b"Not coming"))
    # the copy delivered to gateways carries the same signature
    clock.advance(1)
    synced = sync(client, [], last_ack_sync=0)["acks"][0]
    assert synced["signature"] == ack["signature"]


def test_server_key_from_seed_is_stable():
    k1, k2 = security.key_from_seed("abc"), security.key_from_seed("abc")
    assert security.public_key_b64(k1) == security.public_key_b64(k2)
    assert base64.b64decode(security.public_key_b64(k1))[:2] == b"\x30\x59"  # DER SubjectPublicKeyInfo


def test_message_signed_by_android_app_verifies():
    """Cross-language check: this fixture was signed by the Kotlin code (android SigningTest)."""
    import json
    from pathlib import Path

    msg = json.loads((Path(__file__).parent / "fixtures" / "android_signed_message.json").read_text("utf-8"))
    assert security.message_signature_status(msg) == "verified"
    msg["note"] = "tampered"
    assert security.message_signature_status(msg) == "invalid"
