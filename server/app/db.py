"""MongoDB connection and helpers.

Collections:
  runs           one per session (left pod, right pod, heart rate), plus RPE and timings
  pod_files      one per uploaded pod file (raw file stays on disk)
  hr_files       one per heart-rate export uploaded on the dashboard
  analyses       analysis JSON produced by the Pipeline, one per processing
  explanations   LLM explanations with prompt, model, response, cost, time, number check
  upload_events  every upload attempt, including failures (RQ5)
  ingest_batches one per streamed Sensor Logger batch (CTI-14)
  streams        one per phone recording from those batches: status, run, completeness (CTI-18)
"""

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from .config import settings

log = logging.getLogger("runpod")
_client: AsyncMongoClient | None = None


async def connect() -> None:
    global _client
    _client = AsyncMongoClient(settings.mongo_url, tz_aware=True, serverSelectionTimeoutMS=5000)
    try:
        await _create_indexes(get_db())
    except Exception:  # e.g. MongoDB refusing index builds when its disk is nearly full (Railway, 27 Nov)
        # Indexes only speed up lookups; serving uploads and ingest matters more than having them.
        log.warning("could not create MongoDB indexes; continuing without them", exc_info=True)


async def _create_indexes(db: AsyncDatabase) -> None:
    await db.runs.create_index([("start_unix", ASCENDING)])
    await db.runs.create_index([("created_at", DESCENDING)])
    await db.pod_files.create_index([("pod_id", ASCENDING), ("original_name", ASCENDING), ("crc32", ASCENDING)])
    await db.pod_files.create_index([("run_id", ASCENDING)])
    await db.hr_files.create_index([("run_id", ASCENDING)])
    await db.analyses.create_index([("run_id", ASCENDING), ("created_at", DESCENDING)])
    await db.explanations.create_index([("run_id", ASCENDING), ("created_at", DESCENDING)])
    await db.upload_events.create_index([("received_at", DESCENDING)])
    await db.ingest_batches.create_index([("device_id", ASCENDING), ("session_id", ASCENDING),
                                          ("message_id", ASCENDING)])
    await db.ingest_batches.create_index([("received_at", DESCENDING)])
    await db.streams.create_index([("status", ASCENDING)])


async def close() -> None:
    if _client is not None:
        await _client.close()


def get_db() -> AsyncDatabase:
    assert _client is not None, "database not connected"
    return _client[settings.mongo_db]


def new_id(prefix: str) -> str:
    return f"{prefix}_{ObjectId()}"


def now() -> datetime:
    return datetime.now(timezone.utc)


def out(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """Rename Mongo's _id to id for the API."""
    if doc is None:
        return None
    d = dict(doc)
    d["id"] = d.pop("_id")
    return d
