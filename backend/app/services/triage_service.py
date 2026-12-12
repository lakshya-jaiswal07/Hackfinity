"""Triage score: a transparent 0-100 priority for each SOS.

Every point comes with a human-readable reason, so an operator (or a judge) can
see exactly why one SOS ranks above another. The waiting-time part grows while an
SOS stays open, so scores are computed when read, not stored.
"""
from app.models import SosMessage

URGENCY_POINTS = {0: ("Critical", 50), 1: ("High urgency", 30), 2: ("Medium urgency", 15)}
NEED_POINTS = {"TRAPPED": 15, "MEDICAL": 15, "EVACUATION": 8, "FOOD_WATER": 5, "SHELTER": 4, "OTHER": 2}
NEED_LABEL = {"TRAPPED": "Trapped", "MEDICAL": "Medical", "EVACUATION": "Evacuation",
              "FOOD_WATER": "Food/water", "SHELTER": "Shelter", "OTHER": "Other"}
NEEDS_CAP = 25
PER_EXTRA_PERSON, PEOPLE_CAP = 3, 15
MINUTES_PER_POINT, WAITING_CAP = 10, 10
PER_EXTRA_REPORT, REPORTS_CAP = 4, 10


def triage(sos: SosMessage, incident_size: int, now: int) -> tuple[int, list[str]]:
    """Return (score 0-100, reasons). STATUS messages are not triaged."""
    if sos.type != "SOS" or sos.urgency is None:
        return 0, []
    reasons: list[str] = []
    label, score = URGENCY_POINTS[sos.urgency]
    reasons.append(f"{label} +{score}")

    need_pts = 0
    for n in sorted(sos.needs or [], key=lambda n: -NEED_POINTS.get(n, 0)):
        pts = min(NEED_POINTS.get(n, 0), NEEDS_CAP - need_pts)
        if pts > 0:
            need_pts += pts
            reasons.append(f"{NEED_LABEL.get(n, n)} +{pts}")
    score += need_pts

    people = min(PER_EXTRA_PERSON * (sos.people_count - 1), PEOPLE_CAP)
    if people > 0:
        score += people
        reasons.append(f"{sos.people_count} people +{people}")

    if sos.status == "open":
        minutes = max(0, (now - sos.created_at) // 60_000)
        waiting = min(minutes // MINUTES_PER_POINT, WAITING_CAP)
        if waiting > 0:
            score += waiting
            reasons.append(f"Waiting {minutes} min, no response +{waiting}")

    reports = min(PER_EXTRA_REPORT * (incident_size - 1), REPORTS_CAP)
    if reports > 0:
        score += reports
        reasons.append(f"{incident_size} reports from this spot +{reports}")

    return min(score, 100), reasons
