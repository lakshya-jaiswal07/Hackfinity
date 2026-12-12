"""Triage score: transparent 0-100 priority with reasons."""
from app.models import SosMessage
from app.services.triage_service import triage
from tests.conftest import T0, make_msg, sync


def _row(**kw) -> SosMessage:
    base = dict(type="SOS", urgency=2, needs=["OTHER"], people_count=1, status="open", created_at=T0)
    base.update(kw)
    return SosMessage(**base)


def test_score_breakdown():
    score, reasons = triage(_row(urgency=0, needs=["TRAPPED", "MEDICAL"], people_count=4,
                                 created_at=T0 - 45 * 60_000), incident_size=3, now=T0)
    # 50 critical + 25 needs (15+10 capped) + 9 people + 4 waiting + 8 reports
    assert score == 96
    assert reasons == ["Critical +50", "Trapped +15", "Medical +10", "4 people +9",
                       "Waiting 45 min, no response +4", "3 reports from this spot +8"]


def test_caps_and_status():
    s, _ = triage(_row(urgency=0, needs=["TRAPPED", "MEDICAL", "EVACUATION"], people_count=50,
                       created_at=T0 - 10 * 3_600_000), incident_size=10, now=T0)
    assert s == 100
    s_ack, reasons = triage(_row(urgency=1, status="acknowledged", created_at=T0 - 3_600_000), 1, T0)
    assert s_ack == 32 and not any("Waiting" in r for r in reasons)  # no waiting points once answered
    assert triage(_row(type="STATUS", urgency=None), 1, T0) == (0, [])


def test_api_exposes_score_and_triage_sort(client):
    low = make_msg(urgency=2, needs=["SHELTER"], lat=12.90)
    high = make_msg(urgency=1, needs=["TRAPPED", "MEDICAL"], people_count=6, lat=12.99)
    crit = make_msg(urgency=0, needs=["OTHER"], lat=13.05)
    sync(client, [low, high, crit])
    by_urgency = client.get("/api/v1/sos").json()["items"]
    assert [i["id"] for i in by_urgency][0] == crit["id"]
    by_triage = client.get("/api/v1/sos", params={"sort": "triage"}).json()["items"]
    scores = [i["triage_score"] for i in by_triage]
    assert scores == sorted(scores, reverse=True)
    # triage looks beyond urgency: a HIGH report with trapped + medical + 6 people (71)
    # outranks a CRITICAL one that only says "other" (59)
    assert [i["id"] for i in by_triage] == [high["id"], crit["id"], low["id"]]
    assert by_triage[1]["triage_reasons"][0] == "Critical +50"
