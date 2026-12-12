"""In-process pub/sub hub for the dashboard live feed.

`publish()` is a plain function callable from any thread (sync routers run in a
threadpool). Each WebSocket subscriber owns an asyncio.Queue bound to its own
event loop; events are handed over with `call_soon_threadsafe`.

Single-process only: run uvicorn with one worker (a Redis pub/sub can replace
this in Phase 4 if we scale out).
"""
import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)

QUEUE_MAX = 1000


@dataclass(eq=False)
class Subscriber:
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[dict[str, Any]] = field(default_factory=lambda: asyncio.Queue(QUEUE_MAX))


class LiveHub:
    def __init__(self) -> None:
        self._subs: set[Subscriber] = set()

    @property
    def subscriber_count(self) -> int:
        return len(self._subs)

    def subscribe(self) -> Subscriber:
        """Register a subscriber; must be called from inside its event loop."""
        sub = Subscriber(loop=asyncio.get_running_loop())
        self._subs.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self._subs.discard(sub)

    def publish(self, event: dict[str, Any]) -> None:
        """Fan an event out to every subscriber. Never blocks, never raises."""
        for sub in list(self._subs):
            try:
                sub.loop.call_soon_threadsafe(self._put, sub, event)
            except RuntimeError:  # loop closed -> subscriber is gone
                self._subs.discard(sub)

    @staticmethod
    def _put(sub: Subscriber, event: dict[str, Any]) -> None:
        try:
            sub.queue.put_nowait(event)
        except asyncio.QueueFull:
            # Slow client: drop its backlog and tell it to refetch full state.
            log.warning("live subscriber overflowed; sending resync")
            while not sub.queue.empty():
                sub.queue.get_nowait()
            sub.queue.put_nowait({"type": "resync"})


hub = LiveHub()
