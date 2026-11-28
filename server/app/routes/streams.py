"""Streamed recordings (CTI-18): list them and run the sweep now instead of waiting for it."""

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .. import streams
from ..db import get_db, out

router = APIRouter()


@router.get("/streams")
async def list_streams(limit: int = 50):
    """Newest first: phone, status (open, assembled, ignored, failed), run and completeness."""
    docs = await get_db().streams.find().sort("last_received_at", -1).limit(limit).to_list(None)
    return [out(d) for d in docs]


@router.post("/streams/sweep")
async def sweep_now():
    """Handle every recording that has ended (no batch for STREAM_END_AFTER_S), as the background sweep does."""
    return await streams.sweep()


class RegroupIn(BaseModel):
    run_ids: list[str] = Field(min_length=1, max_length=50)


@router.post("/streams/regroup")
async def regroup(body: RegroupIn):
    """Rebuild runs made from streamed recordings: their recordings are detached, the runs deleted
    (unless they also hold uploaded files) and the recordings grouped again by time overlap."""
    return await streams.regroup(body.run_ids)
