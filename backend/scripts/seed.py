"""Populate the configured database with demo data (no running server needed).

    python scripts/seed.py --count 50          # add data
    python scripts/seed.py --count 50 --reset  # wipe tables first
"""
import argparse
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make `app` importable

from app import models  # noqa: E402,F401
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.demo.generator import DemoPhones, hotspots, make_sos, routed  # noqa: E402
from app.schemas import Status, SyncRequest  # noqa: E402
from app.services.ack_service import create_ack  # noqa: E402
from app.services.sos_service import change_status  # noqa: E402
from app.services.sync_service import process_batch  # noqa: E402

ACK_MESSAGES = [
    "Rescue team en route, ETA 20 min",
    "Boat dispatched to your location",
    "Medical team assigned, stay where you are",
    "Help is coming. Move to the highest floor",
]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--count", type=int, default=40)
    p.add_argument("--center-lat", type=float, default=12.9716)
    p.add_argument("--center-lng", type=float, default=77.5946)
    p.add_argument("--radius-km", type=float, default=8.0)
    p.add_argument("--reset", action="store_true", help="drop and recreate all tables first")
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args()

    rng = random.Random(a.seed)
    if a.reset:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    now = int(time.time() * 1000)
    phones = DemoPhones()
    gateways = ["phone-gw-1", "phone-gw-2", "phone-gw-3"]
    relay_pool = [f"phone-relay-{i:02d}" for i in range(40)]
    spots = hotspots(a.center_lat, a.center_lng, a.radius_km, rng)
    msgs = []
    for _ in range(a.count):
        if rng.random() < 0.4:
            m = make_sos(*rng.choice(spots), 80, rng, now)  # several reports from one place
        else:
            m = make_sos(a.center_lat, a.center_lng, a.radius_km * 1000, rng, now)
        msgs.append(phones.sign(m) if rng.random() < 0.85 else m)

    with SessionLocal() as db:
        for i, gw in enumerate(gateways):
            batch = [routed(m, gw, rng, relay_pool) for m in msgs[i::len(gateways)]]
            batch += [routed(m, gw, rng, relay_pool) for m in rng.sample(msgs, k=a.count // 5)]
            res = process_batch(db, SyncRequest(gateway_device_id=gw, messages=batch), now)
            print(f"{gw}: accepted {len(res.accepted)}, duplicates {len(res.duplicates)}, rejected {len(res.rejected)}")

        critical = [m for m in msgs if m["urgency"] == 0]
        for m in critical[: max(1, len(critical) // 2)]:
            create_ack(db, m["id"], "Control Room", rng.choice(ACK_MESSAGES), now)
        for m in critical[:2]:
            change_status(db, m["id"], Status.DISPATCHED, now)
        for m in [m for m in msgs if m["urgency"] == 2][:2]:
            change_status(db, m["id"], Status.RESOLVED, now)
    print("Seeded.")


if __name__ == "__main__":
    main()
