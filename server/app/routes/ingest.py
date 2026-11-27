"""Streaming ingest for Sensor Logger HTTP Push (CTI-14).

Each phone POSTs one JSON batch per second during a recording (format measured in the home
test, docs/worklog.md 26 Nov):

    {"messageId": 0, "sessionId": "<uuid>", "deviceId": "<uuid>",
     "payload": [{"name": "accelerometer", "time": <ns since epoch>, "values": {...}}, ...]}

The route checks the phone's key, stores the body as received (gzip-compressed) and logs one
row per batch for RQ5 (loss and delay). It reads only the IDs and the sample count, so it
returns quickly; grouping the phones into a run and running the Pipeline is CTI-18.

Auth: Sensor Logger's "Auth Header" setting. The key may arrive as `Authorization: Bearer <key>`
or as the bare key, so both are accepted. Keys: PHONE_KEYS="left:<key>,right:<key>,hr:<key>"
in server/.env or Railway variables; the name before the colon labels the phone.
"""

import gzip
import hmac
import json
import logging
import re
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..config import settings
from ..db import get_db, new_id, now

router = APIRouter()
log = logging.getLogger("runpod")

SAFE_ID = re.compile(r"[^A-Za-z0-9-]")
SAFE_NAME = re.compile(r"[^A-Za-z0-9_]")  # sensor names become MongoDB keys: no dots or dollar signs


def phone_for_key(header: str) -> str | None:
    """Name of the phone whose key matches the Authorization header, else None."""
    given = header.strip()
    if given.lower().startswith("bearer "):
        given = given[7:].strip()
    if not given:
        return None
    match = None
    for name, key in settings.phone_key_map().items():
        if hmac.compare_digest(given.encode(), key.encode()):
            match = name  # no early return: constant work whichever key matches
    return match


def _write(path, data: bytes) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    packed = gzip.compress(data, 6)
    path.write_bytes(packed)
    return len(packed)


@router.post("/ingest")
async def ingest(request: Request):
    t_arrival = now()
    t0 = time.perf_counter()
    header = request.headers.get("authorization", "")
    phone = phone_for_key(header)
    if phone is None:
        # Say why, without revealing any key; log the header names (never values) to debug app settings.
        if not settings.phone_key_map():
            reason = "server has no PHONE_KEYS set (or the service was not redeployed after setting them)"
        elif not header.strip():
            reason = "no Authorization header received"
        else:
            reason = "key not recognised"
        log.warning("ingest 401: %s; header names: %s", reason, sorted(request.headers.keys()))
        return JSONResponse({"ok": False, "error": f"bad key: {reason}"}, status_code=401)

    raw = await request.body()
    t_received = time.perf_counter()  # body complete, as seen by the server (Railway's proxy is in between)
    if request.headers.get("content-encoding", "").lower() == "gzip" or raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    if len(raw) > settings.max_ingest_bytes:
        return JSONResponse({"ok": False, "error": "batch too large"}, status_code=413)
    try:
        body = json.loads(raw)
        if not isinstance(body, dict):
            raise ValueError("not an object")
    except ValueError:
        await get_db().ingest_batches.insert_one({
            "_id": new_id("ib"), "phone": phone, "received_at": t_arrival, "bytes_raw": len(raw),
            "result": "rejected", "error": "not a JSON object"})
        return JSONResponse({"ok": False, "error": "expected a JSON object"}, status_code=400)

    device = SAFE_ID.sub("", str(body.get("deviceId", "")))[:64] or "unknown"
    session = SAFE_ID.sub("", str(body.get("sessionId", "")))[:64] or "unknown"
    message = body.get("messageId")
    payload = body.get("payload") if isinstance(body.get("payload"), list) else []
    times = [s["time"] for s in payload if isinstance(s, dict) and isinstance(s.get("time"), (int, float))]
    # Samples and time span per sensor, so the summary shows each phone's streams and their rates.
    sensors: dict[str, dict] = {}
    for s in payload:
        if not isinstance(s, dict):
            continue
        entry = sensors.setdefault(SAFE_NAME.sub("_", str(s.get("name", "?")))[:40], {"n": 0, "t0": None, "t1": None})
        entry["n"] += 1
        t = s.get("time")
        if isinstance(t, (int, float)):
            entry["t0"] = t if entry["t0"] is None else min(entry["t0"], t)
            entry["t1"] = t if entry["t1"] is None else max(entry["t1"], t)
    is_test = bool(payload) and all(isinstance(s, dict) and s.get("name") == "test" for s in payload)

    name = f"{message:06d}" if isinstance(message, int) and message >= 0 else new_id("m")
    path = settings.data_dir / "raw" / "push" / device / session / f"{name}.json.gz"
    if path.exists():  # a resend of the same message: keep both
        path = path.with_name(f"{name}_{new_id('dup')}.json.gz")
    gz_bytes = await run_in_threadpool(_write, path, raw)

    await get_db().ingest_batches.insert_one({
        "_id": new_id("ib"), "phone": phone, "device_id": device, "session_id": session,
        "message_id": message if isinstance(message, int) else None, "test": is_test,
        "received_at": t_arrival, "samples": len(payload),
        "first_sample_ns": min(times) if times else None, "last_sample_ns": max(times) if times else None,
        "sensors": sensors,
        "bytes_raw": len(raw), "bytes_gzip": gz_bytes, "path": str(path),
        # receive: request start to body complete; server: decode, gzip, write and log; handling: both
        "receive_ms": round((t_received - t0) * 1000, 1),
        "server_ms": round((time.perf_counter() - t_received) * 1000, 1),
        "handling_ms": round((time.perf_counter() - t0) * 1000, 1), "result": "saved",
    })
    return {"ok": True}
