"""Simulate mesh gateways uploading SOS batches to the CrisisNet backend.

Examples:
    python scripts/simulate_mesh.py --count 60 --gateways 4 --duplicate-rate 0.3
    python scripts/simulate_mesh.py --count 100 --interval 3 --batch-size 5   # trickle for live demo
"""
import argparse
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make `app` importable
from app.demo.generator import DemoPhones, make_invalid, make_sos, routed  # noqa: E402


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base-url", default="http://127.0.0.1:8000/api/v1")
    p.add_argument("--count", type=int, default=40, help="number of distinct SOS messages")
    p.add_argument("--center-lat", type=float, default=12.9716)
    p.add_argument("--center-lng", type=float, default=77.5946)
    p.add_argument("--radius-km", type=float, default=8.0)
    p.add_argument("--gateways", type=int, default=3)
    p.add_argument("--duplicate-rate", type=float, default=0.25,
                   help="fraction of messages also delivered via a second gateway")
    p.add_argument("--invalid-rate", type=float, default=0.0,
                   help="fraction of extra deliberately-invalid messages per batch")
    p.add_argument("--interval", type=float, default=0.0,
                   help="seconds between batches (0 = send everything at once)")
    p.add_argument("--batch-size", type=int, default=0,
                   help="messages per batch (default: count/gateways, or 5 with --interval)")
    p.add_argument("--signed-rate", type=float, default=0.85,
                   help="fraction of messages signed by their (fake) phone")
    p.add_argument("--seed", type=int, default=None, help="RNG seed for reproducible runs")
    p.add_argument("--username", default="admin", help="operator account for the server-side summary")
    p.add_argument("--password", default="", help="that account's password, to print the server-side summary")
    return p.parse_args()


URGENCY_LABEL = {0: "CRIT", 1: "HIGH", 2: "MED "}


def main() -> int:
    a = parse_args()
    rng = random.Random(a.seed)
    gateways = [f"gw-{i + 1}" for i in range(a.gateways)]
    relay_pool = [f"relay-{i:02d}" for i in range(40)]
    cursors: dict[str, int | None] = defaultdict(lambda: None)
    totals = defaultdict(int)
    acks_seen: set[str] = set()

    batch_size = a.batch_size or (5 if a.interval else max(1, -(-a.count // a.gateways)))
    phones = DemoPhones()
    now = int(time.time() * 1000)
    msgs = [make_sos(a.center_lat, a.center_lng, a.radius_km * 1000, rng, now) for _ in range(a.count)]
    msgs = [phones.sign(m) if rng.random() < a.signed_rate else m for m in msgs]
    chunks = [msgs[i:i + batch_size] for i in range(0, len(msgs), batch_size)]

    print(f"Simulating {a.count} SOS via {a.gateways} gateways -> {a.base_url}")
    print(f"{len(chunks)} rounds, batch size {batch_size}, duplicate rate {a.duplicate_rate:.0%}\n")

    with httpx.Client(base_url=a.base_url, timeout=10) as http:
        try:
            http.get("/health").raise_for_status()
        except httpx.HTTPError as e:
            print(f"Backend not reachable at {a.base_url}: {e}", file=sys.stderr)
            return 1

        def upload(gw: str, batch: list[dict], label: str) -> None:
            r = http.post("/sync", json={"gateway_device_id": gw, "last_ack_sync": cursors[gw], "messages": batch})
            r.raise_for_status()
            res = r.json()
            cursors[gw] = res["server_time"]
            totals["sent"] += len(batch)
            totals["accepted"] += len(res["accepted"])
            totals["duplicates"] += len(res["duplicates"])
            totals["rejected"] += len(res["rejected"])
            print(f"[{gw}] {label}: sent {len(batch):3d} | accepted {len(res['accepted']):3d} | "
                  f"dup {len(res['duplicates']):3d} | rejected {len(res['rejected']):2d} | acks {len(res['acks'])}")
            for rej in res["rejected"]:
                print(f"      x rejected {str(rej['id'])[:8]}: {rej['reason']} ({rej['detail'][:70]})")
            for ack in res["acks"]:
                new = ack["id"] not in acks_seen
                acks_seen.add(ack["id"])
                print(f"      <- ACK for {ack['ack_for'][:8]} from {ack['responder']}: "
                      f"\"{ack['message']}\"{'' if new else ' (already carried by another gateway)'}")

        for n, chunk in enumerate(chunks, 1):
            gw = gateways[(n - 1) % len(gateways)]
            batch = [routed(m, gw, rng, relay_pool) for m in chunk]
            # occasionally the origin phone itself regains signal (0 hops)
            for i, m in enumerate(chunk):
                if rng.random() < 0.05:
                    batch[i] = routed(m, m["origin_device_id"], rng, relay_pool)
            batch += [make_invalid(rng, int(time.time() * 1000))
                      for _ in range(sum(rng.random() < a.invalid_rate for _ in chunk))]
            rng.shuffle(batch)
            crit = sum(1 for m in chunk if m["urgency"] == 0)
            upload(gw, batch, f"round {n:2d} ({crit} critical)")

            # same messages reaching the server again through other gateways / paths
            if len(gateways) > 1 and a.duplicate_rate > 0:
                dups = [m for m in chunk if rng.random() < a.duplicate_rate]
                if dups:
                    other = rng.choice([g for g in gateways if g != gw])
                    upload(other, [routed(m, other, rng, relay_pool) for m in dups], f"round {n:2d} re-delivery")

            if a.interval and n < len(chunks):
                time.sleep(a.interval)

        print("\nFinal ACK poll from every gateway:")
        for gw in gateways:
            upload(gw, [], "ack poll")

        stats = None
        if a.password:  # the server-side summary is control-room data: needs an operator login
            tok = http.post("/auth/login", json={"username": a.username, "password": a.password}).json().get("token")
            r = http.get("/stats", headers={"Authorization": f"Bearer {tok}"})
            stats = r.json() if r.status_code == 200 else None

    print("\n=== Summary ===")
    print(f"sent {totals['sent']} | accepted {totals['accepted']} | duplicates {totals['duplicates']} | "
          f"rejected {totals['rejected']} | distinct ACKs received {len(acks_seen)}")
    if stats is None:
        print("(pass --password (and --username if not admin) to also print the server-side summary)")
        return 0
    print(f"server: {stats['total']} SOS, {stats['total_sightings']} sightings, "
          f"{stats['total_people_affected']} people, avg hops {stats['avg_hop_count']}, "
          f"{stats['incidents']} incidents, {stats['verified']} verified senders")
    print(f"by status:  {stats['by_status']}")
    print(f"by urgency: { {URGENCY_LABEL[int(k)].strip(): v for k, v in stats['by_urgency'].items()} }")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
