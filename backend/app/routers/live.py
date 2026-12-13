"""WebSocket live feed for the dashboard."""
import asyncio
import contextlib

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.auth import CurrentOperator, ws_operator
from app.clock import now_ms
from app.live import hub

router = APIRouter(tags=["live"])

PING_EVERY_S = 25.0


async def _drain(ws: WebSocket) -> None:
    """Read (and ignore) client frames until the socket closes."""
    with contextlib.suppress(WebSocketDisconnect, RuntimeError):
        while True:
            await ws.receive_text()


@router.websocket("/ws")
async def live_feed(ws: WebSocket, now: int = Depends(now_ms), operator: CurrentOperator | None = Depends(ws_operator)) -> None:
    """Push events to the dashboard. On (re)connect the client should refetch
    full state via REST, then apply events. A {"type":"resync"} event means the
    client fell behind and must refetch. Needs an operator token (?token=)."""
    if operator is None:
        await ws.close(code=4401)  # before accept: the handshake is refused
        return
    await ws.accept()
    sub = hub.subscribe()
    reader = asyncio.create_task(_drain(ws))
    try:
        await ws.send_json({"type": "hello", "server_time": now})
        while True:
            getter = asyncio.create_task(sub.queue.get())
            done, _ = await asyncio.wait({getter, reader}, timeout=PING_EVERY_S,
                                         return_when=asyncio.FIRST_COMPLETED)
            if reader in done:
                getter.cancel()
                break
            if getter in done:
                await ws.send_json(getter.result())
            else:
                getter.cancel()
                await ws.send_json({"type": "ping"})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hub.unsubscribe(sub)
        reader.cancel()
