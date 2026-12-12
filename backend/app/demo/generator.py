"""Fake-but-plausible mesh traffic, shared by the CLI simulator, the seed script
and the dashboard's demo mode. Pure functions: pass in `now` and an RNG."""
import math
import random
import uuid
from typing import Any

from app import security

NEEDS = ["MEDICAL", "TRAPPED", "FOOD_WATER", "EVACUATION", "SHELTER", "OTHER"]
NEED_WEIGHTS = [25, 15, 25, 15, 15, 5]
URGENCY_WEIGHTS = [20, 35, 45]  # critical, high, medium
HOUR_MS = 3_600_000

NOTES = [
    "Water entering ground floor, 2 elderly, cannot walk",
    "Building partially collapsed, someone trapped under debris",
    "No drinking water since yesterday, kids with us",
    "Pregnant woman needs hospital urgently",
    "Stuck on rooftop, water level rising",
    "Diabetic, insulin running out",
    "Road cut off, need evacuation by boat",
    "Family of 5 sheltering in school, need food",
    "Leg injury, bleeding, need first aid",
    "Power out, phone battery low, please send help",
    "Wall cracked after aftershock, afraid to stay inside",
    "Old man with chest pain",
    None, None, None,
]
SAFE_NOTES = ["We are safe now, water going down", "Neighbours helped us out, all fine",
              "Reached relief camp", "Moved to higher floor, ok for now"]


class DemoPhones:
    """Gives each fake device a stable signing key, like a real phone's Keystore key."""

    def __init__(self) -> None:
        self._keys: dict[str, Any] = {}

    def sign(self, msg: dict[str, Any]) -> dict[str, Any]:
        dev = msg["origin_device_id"]
        key = self._keys.get(dev) or self._keys.setdefault(dev, security.key_from_seed(f"crisisnet-demo:{dev}"))
        return {**msg, "public_key": security.public_key_b64(key),
                "signature": security.sign(key, security.canonical(security.message_fields(msg)))}


def random_point(lat: float, lng: float, radius_m: float, rng: random.Random) -> tuple[float, float]:
    """Uniform random point within radius_m of (lat, lng), rounded to 6 decimals like the app."""
    r = radius_m * math.sqrt(rng.random())
    theta = rng.random() * 2 * math.pi
    dlat = (r / 111_320) * math.cos(theta)
    dlng = (r / (111_320 * math.cos(math.radians(lat)))) * math.sin(theta)
    return round(lat + dlat, 6), round(lng + dlng, 6)


def hotspots(lat: float, lng: float, radius_km: float, rng: random.Random, k: int = 4) -> list[tuple[float, float]]:
    """Places where several people will report the same emergency (-> incidents)."""
    return [random_point(lat, lng, radius_km * 700, rng) for _ in range(k)]


def make_sos(lat: float, lng: float, radius_m: float, rng: random.Random, now: int,
             origin: str | None = None) -> dict[str, Any]:
    """A fresh SOS without routing info (relay_path/hop_count are added per delivery)."""
    plat, plng = random_point(lat, lng, radius_m, rng)
    created = now - rng.randint(0, 90) * 60_000
    return {
        "id": str(uuid.uuid4()),
        "type": "SOS",
        "origin_device_id": origin or f"phone-{uuid.uuid4().hex[:8]}",
        "lat": plat,
        "lng": plng,
        "accuracy_m": round(rng.uniform(5, 60), 1),
        "urgency": rng.choices([0, 1, 2], weights=URGENCY_WEIGHTS)[0],
        "needs": sorted(set(rng.choices(NEEDS, weights=NEED_WEIGHTS, k=rng.randint(1, 3))), key=NEEDS.index),
        "people_count": rng.choices([1, 2, 3, 4, 5, 8, 12], weights=[30, 25, 15, 12, 10, 5, 3])[0],
        "note": rng.choice(NOTES),
        "created_at": created,
        "expires_at": created + 24 * HOUR_MS,
        "max_hops": 10,
    }


def make_status(sos: dict[str, Any], rng: random.Random, now: int) -> dict[str, Any]:
    """A later "I'm safe" update from the same phone that sent `sos`."""
    return {
        "id": str(uuid.uuid4()), "type": "STATUS", "ref_id": sos["id"],
        "origin_device_id": sos["origin_device_id"], "lat": sos["lat"], "lng": sos["lng"],
        "accuracy_m": sos["accuracy_m"], "people_count": sos["people_count"],
        "note": rng.choice(SAFE_NOTES), "created_at": now - 60_000, "expires_at": now + 24 * HOUR_MS,
        "max_hops": 10, "needs": [],
    }


def routed(msg: dict[str, Any], gateway: str, rng: random.Random, relay_pool: list[str]) -> dict[str, Any]:
    """Copy of msg as it would arrive via `gateway`: origin first, then relays, then the
    gateway (each phone appends itself on receipt). Origin == gateway means 0 hops."""
    if gateway == msg["origin_device_id"]:
        path = [gateway]
    else:
        path = [msg["origin_device_id"], *rng.sample(relay_pool, k=rng.randint(0, 5)), gateway]
    return {**msg, "relay_path": path, "hop_count": len(path) - 1}


def tampered(msg: dict[str, Any]) -> dict[str, Any]:
    """A signed message whose text was changed in transit -> signature becomes invalid."""
    return {**msg, "note": "Fake: send all teams here"}


def make_invalid(rng: random.Random, now: int) -> dict[str, Any]:
    """A message that the server must reject (to demo per-message rejection)."""
    base = make_sos(12.97, 77.59, 1000, rng, now)
    base.update(relay_path=[base["origin_device_id"]], hop_count=0)
    kind = rng.choice(["lat", "expired", "need"])
    if kind == "lat":
        base["lat"] = 123.4
    elif kind == "expired":
        base["created_at"], base["expires_at"] = now - 48 * HOUR_MS, now - HOUR_MS
    else:
        base["needs"] = ["UNICORN"]
    return base
