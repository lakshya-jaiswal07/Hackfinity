from fastapi import APIRouter, Depends

from app import security
from app.clock import now_ms
from app.schemas import ServerKeyOut

router = APIRouter(tags=["health"])


@router.get("/health")
def health(now: int = Depends(now_ms)) -> dict:
    return {"status": "ok", "server_time": now}


@router.get("/server-key", response_model=ServerKeyOut)
def server_key() -> ServerKeyOut:
    """Public keys: one verifies ACK signatures, one is what phones encrypt location + note to.
    Phones cache both the first time they are online."""
    return ServerKeyOut(public_key=security.public_key_b64(security.server_key()),
                        encryption_key=security.public_key_b64(security.encryption_key()))
