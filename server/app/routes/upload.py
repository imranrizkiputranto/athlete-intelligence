"""Pod upload endpoint: docs/contracts/upload.md.

PUT /upload/{pod_id}/{file_name} with X-Pod-Key and X-CRC32. The reply must
contain the CRC hex string: the firmware marks a file synced only then.
"""

import hmac
import logging
import re
import time
import uuid
import zlib

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import JSONResponse
from starlette.requests import ClientDisconnect

from ..config import settings
from ..db import get_db, new_id, now
from ..podfile import HEADER_BYTES, read_header
from ..services import assign_run, process_run

router = APIRouter()
log = logging.getLogger("runpod")

POD_RE = re.compile(r"^[A-Za-z0-9_-]{1,12}$")
NAME_RE = re.compile(r"^(RUN|TEST)\d{4}\.BIN$")


def _float_header(request: Request, name: str) -> float | None:
    try:
        return float(request.headers[name])
    except (KeyError, ValueError):
        return None


@router.put("/upload/{pod_id}/{file_name}")
async def upload(pod_id: str, file_name: str, request: Request, background: BackgroundTasks):
    db = get_db()
    ev = {
        "_id": new_id("upl"),
        "kind": "pod",
        "received_at": now(),
        "pod_id": pod_id,
        "file_name": file_name,
        "client_ip": request.client.host if request.client else None,
        "bytes_expected": None,
        "bytes_received": 0,
        "crc_claimed": request.headers.get("x-crc32", "").lower() or None,
        "pod_fw": request.headers.get("x-pod-fw"),
        "pod_rssi_dbm": _float_header(request, "x-pod-rssi"),
        "pod_vbat_v": _float_header(request, "x-pod-vbat"),
    }

    async def reply(code: int, body: dict, result: str, error: str | None = None) -> JSONResponse:
        ev.update(status_code=code, result=result, error=error, finished_at=now())
        try:
            await db.upload_events.insert_one(ev)
        except Exception:  # logging must never turn a good upload into a failure
            log.exception("could not write upload event")
        return JSONResponse(body, status_code=code)

    if not POD_RE.match(pod_id) or not NAME_RE.match(file_name):
        return await reply(400, {"ok": False, "error": "bad path, expected /upload/<pod>/<RUNnnnn.BIN>"},
                           "rejected", "bad path")

    expected_key = settings.pod_key_map().get(pod_id)
    given_key = request.headers.get("x-pod-key", "")
    if not expected_key or not hmac.compare_digest(given_key.encode(), expected_key.encode()):
        return await reply(401, {"ok": False, "error": "bad key"}, "rejected", "bad key")

    try:
        length = int(request.headers.get("content-length", "-1"))
    except ValueError:
        length = -1
    ev["bytes_expected"] = length
    if length < 0 or length > settings.max_upload_bytes:
        return await reply(411, {"ok": False, "error": "Content-Length required (max 200 MB)"},
                           "rejected", "length")

    dest = settings.data_dir / "raw" / "pods" / pod_id
    dest.mkdir(parents=True, exist_ok=True)
    tmp = dest / f"{file_name}.{uuid.uuid4().hex[:8]}.part"
    crc, got, head = 0, 0, b""
    try:
        t0 = None
        with open(tmp, "wb") as f:
            async for chunk in request.stream():
                if not chunk:
                    continue
                if t0 is None:
                    t0 = time.perf_counter()
                if got + len(chunk) > length:  # never accept more than announced
                    got += len(chunk)
                    break
                crc = zlib.crc32(chunk, crc)
                f.write(chunk)
                got += len(chunk)
                if len(head) < HEADER_BYTES:
                    head += chunk[: HEADER_BYTES - len(head)]
        secs = max(time.perf_counter() - t0, 1e-6) if t0 else 0.0
    except ClientDisconnect:
        # The pod closed the connection mid-file (a button press cuts a sync short; pod_logger
        # v0.2). Not a server fault: logged as incomplete, the file is re-sent at the next sync.
        tmp.unlink(missing_ok=True)
        log.info("INCOMPLETE %s/%s: pod disconnected after %d of %d bytes", pod_id, file_name, got, length)
        ev.update(bytes_received=got)
        return await reply(422, {"ok": False, "error": "incomplete"}, "incomplete",
                           f"pod disconnected after {got} of {length} bytes")
    except Exception as e:
        tmp.unlink(missing_ok=True)
        log.exception("upload stream failed")
        return await reply(500, {"ok": False, "error": "server error"}, "rejected", f"stream: {e}")

    crc_hex = f"{crc & 0xFFFFFFFF:08x}"
    ev.update(bytes_received=got, crc_computed=crc_hex, duration_ms=round(secs * 1000, 1),
              throughput_kbps=round(got / 1024 / secs, 1) if secs else None)

    if got != length or crc_hex != ev["crc_claimed"]:
        tmp.unlink(missing_ok=True)
        short = got < length
        return await reply(422, {"ok": False, "error": "incomplete or CRC mismatch", "crc32": crc_hex},
                           "incomplete" if short else "rejected",
                           f"got {got} of {length} bytes, crc {crc_hex} vs {ev['crc_claimed']}")

    try:
        existing = await db.pod_files.find_one({"pod_id": pod_id, "original_name": file_name, "crc32": crc_hex})
        if existing:
            tmp.unlink(missing_ok=True)
            return await reply(200, {"ok": True, "crc32": crc_hex, "bytes": got, "file_id": existing["_id"],
                                     "run_id": existing.get("run_id"), "duplicate": True}, "duplicate")

        stored_name = file_name
        if (dest / stored_name).exists():  # same name, different content: keep both
            stored_name = f"{file_name[:-4]}_{crc_hex}.BIN"
        final = dest / stored_name
        tmp.replace(final)

        header = read_header(head)
        is_run = file_name.startswith("RUN")
        run_id = await assign_run(header.get("start_unix") or 0) if is_run else None
        file_id = new_id("pf")
        await db.pod_files.insert_one({
            "_id": file_id,
            "kind": "run" if is_run else "test",
            "pod_id": pod_id,
            "foot": header.get("foot"),
            "original_name": file_name,
            "stored_name": stored_name,
            "path": str(final),
            "bytes": got,
            "crc32": crc_hex,
            "header": header,
            "run_id": run_id,
            "uploaded_at": now(),
            "upload_event_id": ev["_id"],
        })
        if run_id:
            t = now()
            await db.runs.update_one({"_id": run_id}, {
                "$addToSet": {"pods": pod_id},
                "$set": {"last_upload_at": t, "status": "received"},
                "$min": {"first_upload_at": t},
            })
            background.add_task(process_run, run_id)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        log.exception("upload store failed")
        return await reply(500, {"ok": False, "error": "server error"}, "rejected", f"store: {e}")

    log.info("SAVED %s/%s %d bytes in %.1f s, crc %s, run %s", pod_id, stored_name, got, secs, crc_hex, run_id)
    ev["file_id"], ev["run_id"] = file_id, run_id
    return await reply(200, {"ok": True, "crc32": crc_hex, "bytes": got, "file_id": file_id, "run_id": run_id,
                             "duplicate": False}, "saved")
