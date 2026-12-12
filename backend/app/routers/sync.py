from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.clock import now_ms
from app.db import get_db
from app.schemas import AckOut, SyncRequest, SyncResponse
from app.services.events import publish_sos_changed
from app.services.sync_service import BatchTooLarge, process_batch

router = APIRouter(tags=["sync"])


@router.post("/sync", response_model=SyncResponse)
def sync(req: SyncRequest, db: Session = Depends(get_db), now: int = Depends(now_ms)) -> SyncResponse:
    """Gateway upload: carried mesh messages in, pending ACKs out."""
    try:
        res = process_batch(db, req, now)
    except BatchTooLarge as e:
        raise HTTPException(status_code=413, detail=str(e))
    publish_sos_changed(db, res.changed_ids, now)
    return SyncResponse(
        accepted=res.accepted,
        duplicates=res.duplicates,
        rejected=res.rejected,
        acks=[AckOut.model_validate(a) for a in res.acks],
        server_time=res.server_time,
    )
