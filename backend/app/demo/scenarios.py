"""Demo mode: scripted scenarios for an online presentation.

They drive the REAL code path (process_batch, create_ack, the live feed); only the
phones are simulated. Each step is narrated to every open dashboard with a
`demo.step` event, so the audience can follow the message hop by hop.
"""
import asyncio
import contextlib
import logging
import random
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app import security
from app.demo.generator import DemoPhones, hotspots, make_sos, make_status, routed, tampered
from app.live import hub
from app.models import Ack, Assignment, Device, Incident, Sighting, SosMessage
from app.schemas import SyncRequest
from app.services.ack_service import build_ack
from app.services.events import publish_ack_created, publish_sos_changed
from app.services.sync_service import process_batch

log = logging.getLogger(__name__)
T = TypeVar("T")
HOUR_MS = 3_600_000


@dataclass
class DemoContext:
    session_factory: sessionmaker[Session]
    clock: Callable[[], int]
    pace: float = 1.0  # 1 = presentation speed, 0 = instant (tests)

    async def sleep(self, seconds: float) -> None:
        if self.pace > 0:
            await asyncio.sleep(seconds * self.pace)

    async def db(self, fn: Callable[[Session, int], T]) -> T:
        """Run blocking DB work in a thread with its own session."""
        def work() -> T:
            with self.session_factory() as db:
                return fn(db, self.clock())
        return await asyncio.to_thread(work)


class DemoRunner:
    """Runs at most one scenario at a time."""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self.current: str | None = None

    async def start(self, name: str, coro: Awaitable[None], wait: bool) -> None:
        await self.stop()
        self.current = name
        if wait:
            await self._guard(coro)
        else:
            self._task = asyncio.create_task(self._guard(coro))

    async def _guard(self, coro: Awaitable[None]) -> None:
        try:
            await coro
        except asyncio.CancelledError:
            hub.publish({"type": "demo.done", "scenario": self.current, "stopped": True})
            raise
        except Exception:  # noqa: BLE001 - a demo failure must never take the server down
            log.exception("demo scenario failed")
            hub.publish({"type": "demo.done", "scenario": self.current, "error": True})
        finally:
            self.current = None

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._task = None


runner = DemoRunner()


def _sync(db: Session, now: int, gateway: str, messages: list[dict[str, Any]], last_ack_sync: int | None = None):
    """Same thing a phone's gateway upload does, plus the live-feed publish."""
    res = process_batch(db, SyncRequest(gateway_device_id=gateway, last_ack_sync=last_ack_sync,
                                        messages=messages), now)
    publish_sos_changed(db, res.changed_ids, now)
    return res


# ------------------------------------------------------------- relay story ----

CHAIN = ["Asha · no signal", "Ravi · no signal", "Meera · 4G", "Control room"]
ASHA_SPOT = (12.935212, 77.624481)  # flood-prone low-lying area, Bengaluru


async def story(ctx: DemoContext) -> None:
    """Asha (no network) -> Ravi -> Meera (gateway) -> control room -> ACK back."""
    phones = DemoPhones()
    total = 9
    sos_id = str(uuid.uuid4())

    def step(n: int, title: str, text: str, at: int, direction: str = "up", **extra: Any) -> None:
        hub.publish({"type": "demo.step", "scenario": "story", "step": n, "total": total, "title": title,
                     "text": text, "chain": CHAIN, "at": at, "direction": direction, "sos_id": sos_id, **extra})

    now = ctx.clock()
    asha = phones.sign({
        "id": sos_id, "type": "SOS", "origin_device_id": "phone-asha",
        "lat": ASHA_SPOT[0], "lng": ASHA_SPOT[1], "accuracy_m": 12.0, "urgency": 0,
        "needs": ["MEDICAL", "TRAPPED"], "people_count": 3,
        "note": "Ground floor flooded, grandmother cannot climb stairs",
        "created_at": now - 4 * 60_000, "expires_at": now + 24 * HOUR_MS, "max_hops": 10,
    })

    step(1, "Asha sends an SOS",
         "Asha's ground floor is flooding and there is no mobile signal. She opens CrisisNet and sends: "
         "CRITICAL · Trapped + Medical · 3 people. Her phone signs the message with its private key.", at=0)
    await ctx.sleep(6)
    step(2, "Hop 1: Bluetooth to Ravi",
         "Ravi's phone, 60 m away, discovers Asha's phone over Bluetooth and receives the SOS (hop 1). "
         "Ravi has no signal either, so his phone simply carries it.", at=1)
    await ctx.sleep(6)
    step(3, "Hop 2: Wi-Fi to Meera",
         "Ravi walks towards the main road. Meera's phone connects to his and receives the SOS (hop 2).", at=2)
    await ctx.sleep(5)

    via_meera = {**asha, "relay_path": ["phone-asha", "phone-ravi", "phone-meera"], "hop_count": 2}
    first = await ctx.db(lambda db, t: _sync(db, t, "phone-meera", [via_meera]))
    step(4, "Meera's phone is a gateway",
         "Meera has 4G, so her phone uploads everything it carries in one batch. The server checks "
         "Asha's signature. The SOS is now on the map.", at=3, select=True)
    await ctx.sleep(7)

    rng = random.Random(7)
    neighbours = []
    for i in range(2):
        m = make_sos(ASHA_SPOT[0], ASHA_SPOT[1], 40, rng, ctx.clock(), origin=f"phone-neighbour{i + 1}")
        m.update(urgency=1, needs=["EVACUATION"], note="Same building, water rising")
        neighbours.append({**phones.sign(m), "relay_path": [m["origin_device_id"], "phone-lata", "phone-kiran"],
                           "hop_count": 2})
    via_kiran = {**asha, "relay_path": ["phone-asha", "phone-lata", "phone-kiran"], "hop_count": 2}
    await ctx.db(lambda db, t: _sync(db, t, "phone-kiran", [via_kiran, *neighbours]))
    step(5, "More reports from the same building",
         "Another gateway (Kiran) uploads Asha's SOS again by a different route. The server de-duplicates it "
         "and records a 2nd route. Two neighbours' SOS from the same building merge into ONE incident, "
         "which raises its triage score.", at=3)
    await ctx.sleep(7)

    step(6, "Control room responds",
         "Click \"Send reply\" on the highlighted SOS. If nobody does, the demo sends one in 12 seconds.",
         at=3, waiting_for_ack=True)
    ack = None
    for _ in range(int(24 * ctx.pace)):
        ack = await ctx.db(lambda db, t: db.scalar(select(Ack).where(Ack.ack_for == sos_id)
                                                   .order_by(Ack.created_at.desc())))
        if ack:
            break
        await asyncio.sleep(0.5)
    if ack is None:
        def auto_ack(db: Session, t: int) -> Ack:
            a = build_ack(db, db.get(SosMessage, sos_id), "Control Room", "Boat team dispatched, ETA 15 min. Stay upstairs.", t)
            db.commit()
            publish_ack_created(db, [a], t)
            return a
        ack = await ctx.db(auto_ack)
    step(6, "Control room responds",
         f"{ack.responder}: \"{ack.message}\". The server signs the ACK so phones can prove it is genuine.", at=3)
    await ctx.sleep(5)

    await ctx.sleep(0.01)  # make sure the next sync's clock is past the ACK's timestamp
    second = await ctx.db(lambda db, t: _sync(db, t, "phone-meera", [], last_ack_sync=first.server_time))
    got = [a for a in second.acks if a.ack_for == sos_id]
    step(7, "Meera's phone picks up the ACK",
         f"On its next sync, Meera's gateway downloads {len(second.acks)} ACK(s) and starts passing them back "
         "into the mesh.", at=2, direction="down")
    await ctx.sleep(5)
    step(8, "ACK hops back to Ravi", "The ACK spreads phone to phone over Bluetooth/Wi-Fi, just like the SOS.",
         at=1, direction="down")
    await ctx.sleep(5)

    a = got[-1] if got else ack
    data = security.canonical(security.ack_fields({"id": a.id, "ack_for": a.ack_for, "responder": a.responder,
                                                   "message": a.message, "created_at": a.created_at,
                                                   "expires_at": a.expires_at}))
    verified = security.verify(security.public_key_b64(security.server_key()), a.signature or "", data)
    step(9, "Asha knows help is coming",
         "Asha's phone checks the control room's signature and shows the message. With no internet, "
         "the round trip took only other people's phones.",
         at=0, direction="down", phone={"title": "Help is coming", "message": a.message,
                                        "from": a.responder, "verified": verified})
    hub.publish({"type": "demo.done", "scenario": "story", "sos_id": sos_id})


# ------------------------------------------------------------------- flood ----

async def flood(ctx: DemoContext, count: int = 40, duration_s: float = 60,
                center: tuple[float, float] = (12.9716, 77.5946), radius_km: float = 8) -> None:
    """Many SOS trickling in through several gateways: duplicates, incidents,
    a few STATUS updates and one tampered message."""
    rng = random.Random()
    phones = DemoPhones()
    gateways = ["phone-gw-north", "phone-gw-south", "phone-gw-east", "phone-gw-west"]
    relay_pool = [f"phone-relay-{i:02d}" for i in range(30)]
    spots = hotspots(*center, radius_km, rng)
    per_batch = 4
    batches = max(1, -(-count // per_batch))
    sent: list[dict[str, Any]] = []

    for b in range(batches):
        now = ctx.clock()
        n = min(per_batch, count - b * per_batch)
        fresh = []
        for _ in range(n):
            if rng.random() < 0.45:
                m = make_sos(*rng.choice(spots), 80, rng, now)
            else:
                m = make_sos(*center, radius_km * 1000, rng, now)
            fresh.append(phones.sign(m) if rng.random() < 0.85 else m)
        if b == min(2, batches - 1):  # one signed message gets altered "in transit"
            fresh[0] = tampered(phones.sign(fresh[0]) if not fresh[0].get("signature") else fresh[0])
        gw = gateways[b % len(gateways)]
        batch = [routed(m, gw, rng, relay_pool) for m in fresh]
        if sent and rng.random() < 0.3:
            earlier = rng.choice([s for s in sent if s["type"] == "SOS"])
            batch.append(routed(phones.sign(make_status(earlier, rng, now)), gw, rng, relay_pool))
        res = await ctx.db(lambda db, t: _sync(db, t, gw, batch))

        dups = [m for m in fresh if rng.random() < 0.3]
        other = rng.choice([g for g in gateways if g != gw])
        dup_res = None
        if dups:
            dup_res = await ctx.db(lambda db, t: _sync(db, t, other, [routed(m, other, rng, relay_pool) for m in dups]))
        sent += fresh
        incidents = await ctx.db(lambda db, t: db.scalar(select(func.count()).select_from(Incident)
                                                         .where(Incident.report_count >= 2)) or 0)
        hub.publish({
            "type": "demo.step", "scenario": "flood", "step": b + 1, "total": batches,
            "title": f"Gateway {gw} synced",
            "text": f"{len(res.accepted)} new message(s)"
                    + (f" · {len(dup_res.duplicates)} arrived again via {other} (de-duplicated)" if dup_res else "")
                    + f" · {incidents} multi-report incident(s) so far",
        })
        await ctx.sleep(duration_s / batches)
    hub.publish({"type": "demo.done", "scenario": "flood"})


# ------------------------------------------------------------------- reset ----

def reset(db: Session) -> None:
    """Delete all data (demo mode only) and tell dashboards to start fresh."""
    for model in (Assignment, Ack, Sighting, SosMessage, Incident, Device):  # teams and accounts stay
        db.execute(delete(model))
    db.commit()
    hub.publish({"type": "reset"})
