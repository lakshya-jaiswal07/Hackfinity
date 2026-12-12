from sqlalchemy import func, select

from app.models import Sighting, SosMessage
from tests.conftest import HOUR, T0, make_msg, sync


def _count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def test_new_messages_accepted(client, db):
    m1, m2 = make_msg(), make_msg(urgency=2, needs=["FOOD_WATER", "SHELTER"])
    res = sync(client, [m1, m2])
    assert res["accepted"] == [m1["id"], m2["id"]]
    assert res["duplicates"] == [] and res["rejected"] == []
    assert res["server_time"] == T0
    sos = db.get(SosMessage, m1["id"])
    assert sos.status == "open"
    assert sos.first_gateway_device_id == "gw-1"
    assert sos.first_received_at == T0
    assert sos.sighting_count == 1
    assert _count(db, Sighting) == 2


def test_same_batch_twice_is_idempotent(client, db):
    batch = [make_msg(), make_msg(), make_msg()]
    sync(client, batch)
    res = sync(client, batch)
    assert res["accepted"] == []
    assert res["duplicates"] == [m["id"] for m in batch]
    assert _count(db, SosMessage) == 3
    # identical retry (same gateway + same path) does not add sightings
    assert _count(db, Sighting) == 3
    assert all(s.sighting_count == 1 for s in db.scalars(select(SosMessage)))


def test_same_message_via_second_gateway_adds_sighting(client, db):
    m = make_msg()
    sync(client, [m], gateway="gw-1")
    alt = {**m, "hop_count": 4, "relay_path": ["phone-origin", "r-9", "r-8", "r-7", "gw-2"],
           "note": "TAMPERED"}
    res = sync(client, [alt], gateway="gw-2")
    assert res["duplicates"] == [m["id"]]
    sos = db.get(SosMessage, m["id"])
    assert sos.sighting_count == 2
    assert sos.note == m["note"]  # never overwritten
    assert sos.hop_count == 2  # first-arrival value kept
    sightings = db.scalars(select(Sighting).where(Sighting.sos_id == m["id"])).all()
    assert {s.gateway_device_id for s in sightings} == {"gw-1", "gw-2"}


def test_same_gateway_different_path_adds_sighting(client, db):
    m = make_msg()
    sync(client, [m])
    sync(client, [{**m, "hop_count": 1, "relay_path": ["phone-origin", "x"]}])
    assert db.get(SosMessage, m["id"]).sighting_count == 2


def test_duplicate_within_one_batch(client, db):
    m = make_msg()
    other_path = {**m, "relay_path": ["phone-origin", "zzz"], "hop_count": 1}
    res = sync(client, [m, m, other_path])
    assert res["accepted"] == [m["id"]]
    assert res["duplicates"] == [m["id"], m["id"]]
    assert db.get(SosMessage, m["id"]).sighting_count == 2


def test_mixed_batch_partial_accept(client, db):
    good = make_msg()
    bad_lat = make_msg(lat=123.0)
    bad_need = make_msg(needs=["PIZZA"])
    no_id = make_msg()
    del no_id["id"]
    long_note = make_msg(note="x" * 201)
    zero_people = make_msg(people_count=0)
    too_many_hops = make_msg(hop_count=11, max_hops=10)
    not_an_object = "garbage"
    res = sync(client, [bad_lat, good, bad_need, no_id, long_note, zero_people,
                        too_many_hops, not_an_object])
    assert res["accepted"] == [good["id"]]
    rejected = res["rejected"]
    assert len(rejected) == 7
    assert all(r["reason"] == "invalid" and r["detail"] for r in rejected)
    ids = [r["id"] for r in rejected]
    assert bad_lat["id"] in ids and bad_need["id"] in ids and zero_people["id"] in ids
    assert ids.count(None) == 2  # missing id + non-object
    assert _count(db, SosMessage) == 1


def test_expired_rejected(client, db):
    m = make_msg(created_at=T0 - 48 * HOUR, expires_at=T0 - 1)
    res = sync(client, [m])
    assert res["rejected"] == [{"id": m["id"], "reason": "expired", "detail": res["rejected"][0]["detail"]}]
    assert _count(db, SosMessage) == 0


def test_future_dated_rejected_but_small_skew_ok(client, db):
    far = make_msg(created_at=T0 + 5 * 60_000 + 1)
    near = make_msg(created_at=T0 + 4 * 60_000)
    res = sync(client, [far, near])
    assert res["accepted"] == [near["id"]]
    assert res["rejected"][0]["id"] == far["id"]
    assert res["rejected"][0]["reason"] == "future_dated"


def test_sos_requires_urgency_and_needs_but_status_does_not(client, db):
    sos_no_urgency = make_msg(urgency=None)
    status_msg = make_msg(type="STATUS", urgency=None, needs=[], note="We are safe now")
    res = sync(client, [sos_no_urgency, status_msg])
    assert res["accepted"] == [status_msg["id"]]
    assert res["rejected"][0]["id"] == sos_no_urgency["id"]
    assert db.get(SosMessage, status_msg["id"]).type == "STATUS"


def test_ack_type_not_accepted_from_mesh(client):
    res = sync(client, [make_msg(type="ACK")])
    assert res["rejected"][0]["reason"] == "invalid"


def test_batch_too_large(client):
    r = client.post("/api/v1/sync", json={"gateway_device_id": "gw", "messages": [make_msg() for _ in range(501)]})
    assert r.status_code == 413


def test_uppercase_uuid_normalised(client, db):
    m = make_msg()
    sync(client, [m])
    res = sync(client, [{**m, "id": m["id"].upper()}])
    assert res["duplicates"] == [m["id"]]
    assert _count(db, SosMessage) == 1
