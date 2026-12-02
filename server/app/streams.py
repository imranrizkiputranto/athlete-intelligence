"""Streamed runs (CTI-18): Sensor Logger HTTP Push batches become a processed run, no manual step.

    phones --POST /ingest--> raw/push/<device>/<session>/<messageId>.json.gz + ingest_batches row
        |
    sweep (every STREAM_SWEEP_S, default 30 s)
        a phone's recording = (phone key, deviceId, sessionId); it has ended when no batch has
        arrived for STREAM_END_AFTER_S (default 120 s). Sensor Logger sends no end marker.
        |
    assemble: batches in messageId order, resends dropped, samples sorted by time, written in
        the Sensor Logger export layout (one CSV per sensor + Metadata.csv) to
        DATA_DIR/streams/<device>/<session>/, so the Pipeline reads it like an exported folder
        |
    group: the phone's key name is its role (left, right, hr; app/roles.py). The recording joins
        the run whose recordings it overlaps most in time and that has that role free, else a new
        run. Keys with any other name, and recordings under STREAM_MIN_S (60 s), are stored but
        not processed.
        |
    process: once no other recording in the same window is still open, process_run (feet as
        pod_files, HR as hr_files), then the LLM overview if OpenRouter is configured.
    regroup: POST /api/streams/regroup detaches the recordings of given runs, deletes those runs
        and sweeps again, so runs grouped under an older rule are rebuilt.

Completeness per recording (RQ5: batches, missing messages, resends, out of order, gaps per
sensor, delay) is stored on the `streams` document and exported as the rq5_streams table.
Location samples, if a phone sends any, are kept in the raw batches only and never written to
the assembled export (the Pipeline does not use them).
"""

import asyncio
import gzip
import json
import logging
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from starlette.concurrency import run_in_threadpool

from .config import settings
from .db import get_db, new_id, now
from .roles import ROLES
from .services import new_run, process_run

log = logging.getLogger("runpod")
_lock = asyncio.Lock()

# Push names are lower case; the export's file names are not (worklog 26 Nov, 24 Nov export).
EXPORT_NAMES = {
    "accelerometer": "Accelerometer", "accelerometeruncalibrated": "AccelerometerUncalibrated",
    "gravity": "Gravity", "gyroscope": "Gyroscope", "gyroscopeuncalibrated": "GyroscopeUncalibrated",
    "magnetometer": "Magnetometer", "magnetometeruncalibrated": "MagnetometerUncalibrated",
    "orientation": "Orientation", "pedometer": "Pedometer", "activity": "Activity",
    "heartrate": "HeartRate", "barometer": "Barometer", "battery": "Battery",
    "bluetoothmetadata": "BluetoothMetadata",  # strap name, read by the Pipeline (28 Nov push: this name)
}
NOT_WRITTEN = {"location", "test"}
SAFE_FILE = re.compile(r"[^A-Za-z0-9_-]")
HR_KEY = re.compile(r"heart.?rate|bpm", re.I)


def _export_name(name: str, values: dict) -> tuple[str, str | None]:
    """(CSV file stem, value key to rename to heartRate_bpm or None) for a push sensor name.

    A Bluetooth heart-rate strap becomes bluetooth-data-hrs-<id>.csv with heartRate_bpm, as in an
    export. Its push name has not been seen yet (first strap push on 28 Nov), so any non-watch
    stream carrying a heart-rate value is treated as the strap. The 28 Nov push named it
    bluetooth-data-hrs-<strap id>, as the export file is."""
    low = name.lower()
    hr_key = next((k for k in values if HR_KEY.search(k)), None)
    if hr_key and low != "heartrate":
        dev = re.sub(r"^bluetooth(-data)?(-hrs)?[-_]?", "", name, flags=re.I) or "stream"
        return f"bluetooth-data-hrs-{SAFE_FILE.sub('', dev)[:64] or 'stream'}", hr_key
    if low.startswith("bluetooth-"):  # e.g. a device's signal strength: keep the export's name
        return SAFE_FILE.sub("", name)[:100], None
    return EXPORT_NAMES.get(low) or SAFE_FILE.sub("", name.title())[:64] or "Unknown", None


def _local_time(t0_ns: int) -> tuple[str, str]:
    """Recording time as the export writes it (YYYY-MM-DD_HH-MM-SS, local) and the zone name."""
    from zoneinfo import ZoneInfo

    try:
        tz, name = ZoneInfo(settings.stream_timezone), settings.stream_timezone
    except Exception:  # no tz database in the image: fall back to UTC and say so
        tz, name = timezone.utc, "UTC"
    return datetime.fromtimestamp(t0_ns / 1e9, tz).strftime("%Y-%m-%d_%H-%M-%S"), name


def assemble(batches: list[dict], folder: Path, *, phone: str, device: str) -> dict:
    """Rebuild one phone's recording from its stored batches (ingest_batches rows, any order).

    Writes the export into `folder` (replacing it) and returns the completeness record."""
    order = sorted(batches, key=lambda b: (b.get("message_id") is None, b.get("message_id") or 0, b["received_at"]))
    seen: set[int] = set()
    duplicates = 0
    samples: dict[str, dict[int, dict]] = {}
    for b in order:
        mid = b.get("message_id")
        if mid is not None and mid in seen:
            duplicates += 1  # a resend: the first copy is kept
            continue
        if mid is not None:
            seen.add(mid)
        body = json.loads(gzip.decompress(Path(b["path"]).read_bytes()))
        for s in body.get("payload") or []:
            if not isinstance(s, dict) or not isinstance(s.get("time"), (int, float)):
                continue
            name = str(s.get("name", ""))
            if name.lower() in NOT_WRITTEN or not isinstance(s.get("values"), dict):
                continue
            samples.setdefault(name, {}).setdefault(int(s["time"]), s["values"])  # same time twice: keep first

    # Messages arriving after a later one (by arrival time), and missing message numbers.
    out_of_order, top = 0, -1
    for b in sorted(batches, key=lambda b: b["received_at"]):
        mid = b.get("message_id")
        if mid is None:
            continue
        if mid < top:
            out_of_order += 1
        top = max(top, mid)
    ids = sorted(seen)
    missing = sorted(set(range(ids[0], ids[-1] + 1)) - seen) if ids else []
    expected = (ids[-1] - ids[0] + 1) if ids else 0

    if not samples:
        raise ValueError("no samples in this recording")
    t0_ns = min(min(v) for v in samples.values())
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)

    sensors_out: dict[str, dict] = {}
    names, rates = [], []
    for name, by_time in sorted(samples.items()):
        times = np.array(sorted(by_time), dtype=np.int64)
        stem, hr_key = _export_name(name, next(iter(by_time.values())))
        rows = pd.DataFrame.from_records([by_time[t] for t in times])
        if hr_key:
            rows = rows.rename(columns={hr_key: "heartRate_bpm"})
        rows.insert(0, "seconds_elapsed", (times - t0_ns) / 1e9)
        rows.insert(0, "time", times)
        rows.to_csv(folder / f"{stem}.csv", index=False)

        dt = np.diff(times) / 1e9
        med = float(np.median(dt)) if len(dt) else None
        gap_s = max(settings.stream_gap_s, 3 * med) if med else settings.stream_gap_s
        gaps = dt[dt > gap_s]
        span = (times[-1] - times[0]) / 1e9
        sensors_out[SAFE_FILE.sub("_", name)[:40]] = {
            "file": f"{stem}.csv", "samples": int(len(times)),
            "rate_hz": round((len(times) - 1) / span, 2) if span > 0 else None,
            "gaps": int(len(gaps)), "gap_total_s": round(float(gaps.sum()), 2),
            "longest_gap_s": round(float(gaps.max()), 2) if len(gaps) else 0.0,
            "first_ns": int(times[0]), "last_ns": int(times[-1]),
        }
        if not stem.startswith("bluetooth-"):
            names.append(stem)
            rates.append(f"{med * 1000:.0f}" if med else "")

    # The Pipeline joins Accelerometer, Gravity and Gyroscope on identical timestamps (exports and
    # the 26 Nov push share them); report the share that matches, in case a phone does otherwise.
    acc = set(samples.get("accelerometer", {}))
    matched = {n: round(100 * len(acc & set(samples[n])) / len(samples[n]), 1)
               for n in ("gravity", "gyroscope") if n in samples and acc}

    local, zone = _local_time(t0_ns)
    pd.DataFrame([{
        "version": 3, "device name": f"iPhone ({phone} phone, streamed)", "recording epoch time": t0_ns // 1_000_000,
        "recording time": local, "recording timezone": zone, "platform": settings.stream_platform,
        "appVersion": "http-push", "device id": device, "sensors": "|".join(names),
        "sampleRateMs": "|".join(rates), "standardisation": "false", "platform version": "unknown",
    }]).to_csv(folder / "Metadata.csv", index=False)

    delays = [(b["received_at"].timestamp() - b["last_sample_ns"] / 1e9) for b in batches
              if b.get("last_sample_ns") and b.get("received_at")]
    end_ns = max(v["last_ns"] for v in sensors_out.values())
    return {
        "batches": len(seen), "batches_logged": len(batches), "duplicates": duplicates, "out_of_order": out_of_order,
        "message_first": ids[0] if ids else None, "message_last": ids[-1] if ids else None,
        "missing_messages": len(missing), "missing_message_ids": missing[:50],
        "loss_pct": round(100 * len(missing) / expected, 2) if expected else None,
        "samples": sum(v["samples"] for v in sensors_out.values()), "sensors": sensors_out,
        "start_ns": int(t0_ns), "end_ns": int(end_ns), "span_s": round((end_ns - t0_ns) / 1e9, 1),
        "median_delay_s": round(float(np.median(delays)), 3) if delays else None,
        "max_delay_s": round(float(max(delays)), 3) if delays else None,
        "timestamps_matching_accelerometer_pct": matched,
        "bytes": sum(p.stat().st_size for p in folder.iterdir()),
    }


async def _groups(since: datetime) -> list[dict]:
    """Every recording whose LAST batch arrived after `since`, counted over ALL its batches.

    The lookback chooses which recordings to look at; it must never cut a recording's own batches.
    Until 2 Dec it did ($match on received_at before grouping): 48 h after the 29 Nov run its oldest
    batches slid out of view sweep by sweep, so the count kept changing, the run was rebuilt and
    re-analysed on every sweep, and at 12 s left the recordings were labelled false starts."""
    pipeline = [
        {"$match": {"result": "saved", "test": False}},
        {"$group": {"_id": {"phone": "$phone", "device": "$device_id", "session": "$session_id"},
                    "n": {"$sum": 1}, "first_at": {"$min": "$received_at"}, "last_at": {"$max": "$received_at"},
                    "t0": {"$min": "$first_sample_ns"}, "t1": {"$max": "$last_sample_ns"}}},
        {"$match": {"last_at": {"$gte": since}}},
    ]
    return await (await get_db().ingest_batches.aggregate(pipeline)).to_list(None)


def _overlap_s(a0, a1, b0, b1) -> float:
    """Seconds two recordings overlap in time (ns bounds); 0 if they do not, or a bound is missing."""
    if None in (a0, a1, b0, b1):
        return 0.0
    return max(0.0, (min(a1, b1) - max(a0, b0)) / 1e9)


async def _run_for(start_ns: int, end_ns: int, role: str) -> str:
    """The run of the recordings this one overlaps most in time, with this phone's slot free.

    Overlap, not "started within 10 min" (services.assign_run): on 28 Nov a restart 7 min after a
    first walk put the second walk's feet into the first walk's run (worklog 28 Nov)."""
    db = get_db()
    best, best_s = None, 0.0
    async for s in db.streams.find({"status": "assembled", "run_id": {"$ne": None}}):
        ov = _overlap_s(start_ns, end_ns, s.get("start_ns"), s.get("end_ns"))
        if ov > best_s:
            roles = [role, None] if role == "hr" else [role]
            if not await db.hr_files.find_one({"run_id": s["run_id"], "role": {"$in": roles}}, {"_id": 1}):
                best, best_s = s["run_id"], ov
    if best and await db.runs.find_one({"_id": best}, {"_id": 1}):
        return best
    return await new_run(start_ns // 1_000_000_000)


async def _run_span(run_id: str) -> tuple[int | None, int | None]:
    docs = await get_db().streams.find({"run_id": run_id, "status": "assembled"}).to_list(None)
    starts = [d["start_ns"] for d in docs if d.get("start_ns")]
    ends = [d["end_ns"] for d in docs if d.get("end_ns")]
    return (min(starts) if starts else None, max(ends) if ends else None)


async def sweep(at: datetime | None = None) -> dict:
    """Assemble every recording that has ended, attach it to a run, process the runs it completes."""
    async with _lock:
        return await _sweep(at or now())


async def _sweep(at: datetime) -> dict:
    db = get_db()
    cutoff = at - timedelta(seconds=settings.stream_end_after_s)
    report = {"assembled": [], "open": 0, "ignored": [], "failed": [], "processed": [], "waiting": []}
    touched: set[str] = set()
    groups = sorted(await _groups(at - timedelta(hours=settings.stream_lookback_h)), key=lambda g: g["t0"] or 0)
    for g in groups:
        phone, device, session = g["_id"]["phone"], g["_id"]["device"], g["_id"]["session"]
        sid = f"st_{device}_{session}"
        doc = await db.streams.find_one({"_id": sid})
        base = {"phone": phone, "device_id": device, "session_id": session, "batches_logged": g["n"],
                "first_received_at": g["first_at"], "last_received_at": g["last_at"],
                "start_ns": g["t0"], "end_ns": g["t1"]}
        if doc and doc.get("status") == "deleted":
            continue  # its run was deleted on purpose (DELETE /api/runs/{id})
        if doc and doc.get("status") != "open" and (doc.get("batches_logged") or 0) >= g["n"] \
                and doc.get("status") != "pending":
            continue  # nothing new since it was handled (only MORE batches, e.g. a phone reconnecting, reopen it)
        if g["last_at"] > cutoff:
            report["open"] += 1
            await db.streams.update_one({"_id": sid}, {"$set": {**base, "status": "open", "updated_at": at},
                                                       "$setOnInsert": {"created_at": at}}, upsert=True)
            continue
        span_s = ((g["t1"] or 0) - (g["t0"] or 0)) / 1e9
        if phone not in ROLES or "unknown" in (device, session) or span_s < settings.stream_min_s:
            reason = (f"key name {phone!r} is not a role ({', '.join(ROLES)})" if phone not in ROLES
                      else "batch has no deviceId or sessionId" if "unknown" in (device, session)
                      else f"shorter than {settings.stream_min_s} s ({span_s:.0f} s), e.g. a false start")
            log.warning("stream %s not processed: %s", sid, reason)
            report["ignored"].append(sid)
            await db.streams.update_one({"_id": sid}, {"$set": {**base, "status": "ignored", "reason": reason,
                                                                "updated_at": at},
                                                       "$setOnInsert": {"created_at": at}}, upsert=True)
            continue

        batches = await db.ingest_batches.find(
            {"result": "saved", "test": False, "phone": phone, "device_id": device, "session_id": session},
            {"message_id": 1, "received_at": 1, "path": 1, "last_sample_ns": 1}).to_list(None)
        folder = settings.data_dir / "streams" / device / session
        try:
            comp = await run_in_threadpool(assemble, batches, folder, phone=phone, device=device)
        except Exception as e:
            log.exception("could not assemble stream %s", sid)
            report["failed"].append(sid)
            await db.streams.update_one({"_id": sid}, {"$set": {**base, "status": "failed", "updated_at": at,
                                                                "error": f"{type(e).__name__}: {e}"},
                                                       "$setOnInsert": {"created_at": at}}, upsert=True)
            continue

        # Re-assembled (late batches): keep the run its file is in now, even if moved on the dashboard.
        prev = (await db.hr_files.find_one({"_id": doc["file_id"]}, {"run_id": 1})
                if doc and doc.get("file_id") else None)
        run_id = (prev or {}).get("run_id")
        if not run_id or not await db.runs.find_one({"_id": run_id}, {"_id": 1}):
            run_id = await _run_for(comp["start_ns"], comp["end_ns"], phone)
        file_id = (doc or {}).get("file_id") or new_id("hr")
        await db.hr_files.replace_one({"_id": file_id}, {
            "_id": file_id, "run_id": run_id, "role": phone, "mount": "foot" if phone != "hr" else None,
            "source": "stream", "stream_id": sid, "original_name": f"streamed {phone} phone ({session[:8]})",
            "stored_name": folder.name, "path": str(folder), "bytes": comp["bytes"], "uploaded_at": at,
        }, upsert=True)
        await db.runs.update_one({"_id": run_id}, {"$set": {"streamed": True, "status": "received"},
                                                   "$max": {"last_upload_at": g["last_at"]}})
        await db.streams.update_one({"_id": sid}, {"$set": {
            **base, "status": "assembled", "run_id": run_id, "file_id": file_id, "folder": str(folder),
            "completeness": comp, "assembled_at": now(), "updated_at": at, "error": None},
            "$setOnInsert": {"created_at": at}}, upsert=True)
        log.info("stream %s (%s) assembled into %s: %d batches, %d missing", sid, phone, run_id,
                 comp["batches"], comp["missing_messages"])
        report["assembled"].append(sid)
        touched.add(run_id)

    for run_id in sorted(touched):
        r0, r1 = await _run_span(run_id)
        still_open = [s async for s in db.streams.find({"status": "open", "phone": {"$in": list(ROLES)}})
                      if _overlap_s(r0, r1 + settings.stream_end_after_s * 10**9 if r1 else None,
                                    s.get("start_ns"), s.get("end_ns")) > 0]
        if still_open:  # another phone of this run is still sending: process once, when it ends
            report["waiting"].append(run_id)
            continue
        await process_run(run_id)  # also writes the overview (services.process_run)
        report["processed"].append(run_id)
    return report


async def regroup(run_ids: list[str]) -> dict:
    """Take the streamed recordings out of these runs, delete the runs, and sweep again."""
    async with _lock:
        db = get_db()
        sids = [d["_id"] async for d in db.streams.find({"run_id": {"$in": run_ids}}, {"_id": 1})]
        await db.hr_files.delete_many({"run_id": {"$in": run_ids}, "source": "stream"})
        deleted = []
        for run_id in run_ids:
            if await db.pod_files.find_one({"run_id": run_id}) or await db.hr_files.find_one({"run_id": run_id}):
                continue  # still holds uploaded files: keep it
            for name in ("analyses", "explanations"):
                await db[name].delete_many({"run_id": run_id})
            if (await db.runs.delete_one({"_id": run_id})).deleted_count:
                deleted.append(run_id)
        await db.streams.update_many({"_id": {"$in": sids}}, {
            "$set": {"status": "pending", "run_id": None, "file_id": None, "batches_logged": None},
        })
        report = await _sweep(now())
    return {"recordings": len(sids), "runs_deleted": deleted, **report}


async def repair_mislabelled() -> list[str]:
    """Undo the 2 Dec lookback bug (see _groups): a recording that was assembled into a run, then
    labelled a false start because its oldest batches slid out of view, still has its file in the
    run. Mark it assembled again with its full batch count. Nothing is rebuilt or re-analysed: the
    stored completeness and the run's analysis came from a full assembly."""
    db = get_db()
    fixed = []
    async for d in db.streams.find({"status": "ignored", "file_id": {"$ne": None}, "run_id": {"$ne": None}}):
        if not await db.hr_files.find_one({"_id": d["file_id"], "run_id": d["run_id"]}, {"_id": 1}):
            continue
        n = await db.ingest_batches.count_documents({"result": "saved", "test": False, "phone": d["phone"],
                                                     "device_id": d["device_id"], "session_id": d["session_id"]})
        await db.streams.update_one({"_id": d["_id"]}, {"$set": {"status": "assembled", "batches_logged": n,
                                                                  "reason": None, "updated_at": now()}})
        fixed.append(d["_id"])
    if fixed:
        log.warning("restored %d recordings wrongly labelled false starts: %s", len(fixed), fixed)
    return fixed


async def run_forever() -> None:
    """Background sweep, started with the app (main.py) when STREAM_SWEEP_S > 0."""
    try:
        await repair_mislabelled()
    except Exception:
        log.exception("could not repair mislabelled recordings")
    while True:
        try:
            await sweep()
        except Exception:
            log.exception("stream sweep failed")
        await asyncio.sleep(settings.stream_sweep_s)
