"""Runs: list, detail, RPE, heart-rate upload, moving files between runs, reprocessing."""

import re
import time
import uuid
import zlib
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile
from pydantic import BaseModel, Field

from ..config import settings
from ..db import get_db, new_id, now, out
from ..pipeline import KNOWN_CONTRACTS
from ..roles import ROLES
from ..services import new_run, process_run

router = APIRouter()

SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]")


# Newest run first by when it was run, not when it was added: a run uploaded later from an
# older export (e.g. 22 Nov added on 1 Dec) still sorts below newer runs. Runs with no start
# time yet (still processing) fall back to when they were created.
BY_RUN_DATE = [{"$addFields": {"_when": {"$ifNull": ["$started_at", "$created_at"]}}},
               {"$sort": {"_when": -1, "created_at": -1}}, {"$project": {"_when": 0}}]


async def runs_by_date(limit: int | None = None) -> list[dict]:
    pipeline = BY_RUN_DATE + ([{"$limit": limit}] if limit else [])
    return await (await get_db().runs.aggregate(pipeline)).to_list(None)


async def _has_files(run_id: str) -> bool:
    db = get_db()
    return bool(await db.pod_files.find_one({"run_id": run_id}, {"_id": 1})
                or await db.hr_files.find_one({"run_id": run_id}, {"_id": 1}))


async def _run_or_404(run_id: str) -> dict:
    run = await get_db().runs.find_one({"_id": run_id})
    if run is None:
        raise HTTPException(404, "run not found")
    return run


@router.get("/runs")
async def list_runs(limit: int = 100):
    db = get_db()
    runs = await runs_by_date(limit)
    hr_counts = {d["_id"]: d["n"] async for d in await db.hr_files.aggregate(
        [{"$group": {"_id": "$run_id", "n": {"$sum": 1}}}])}
    ids = [r["analysis_id"] for r in runs if r.get("analysis_id")]
    analyses = {a["_id"]: a async for a in db.analyses.find({"_id": {"$in": ids}}, CARD_FIELDS)}
    return [out({**r, "hr_files": hr_counts.get(r["_id"], 0),
                 "summary": card_summary(analyses.get(r.get("analysis_id")))}) for r in runs]


CARD_FIELDS = {"source": 1, "analysis.contract": 1, "analysis.run": 1, "analysis.metrics": 1, "analysis.findings": 1,
               "analysis.caveats": 1, "analysis.figures.hr_bpm": 1, "analysis.figures.cadence_spm": 1,
               "analysis.figures.contact_time_ms_left": 1, "analysis.figures.contact_time_ms_right": 1,
               "analysis.figures.contact_time_ms": 1}
HEADLINE = ["cadence_spm.whole.both", "contact_time_ms.whole.both", "contact_time_ms.whole.left",
            "contact_time_ms.whole.right", "hr_mean_bpm.whole.both", "hr_drift_bpm_per_min.steady.both"]
SPARK_ORDER = ["contact_time_ms_left", "contact_time_ms", "hr_bpm", "cadence_spm"]


def card_summary(a: dict | None, points: int = 48) -> dict | None:
    """What a feed card needs (analysis-output contract): headline metrics, late-vs-early changes,
    the top finding and one downsampled figure."""
    if not a:
        return None
    an = a.get("analysis") or {}
    if an.get("contract") not in KNOWN_CONTRACTS:  # stored before the contract, or an unknown version
        return {"source": a.get("source"), "legacy": True}
    metrics = {m["id"]: m for m in an.get("metrics") or []}
    figures = an.get("figures") or {}
    spark = None
    for key in SPARK_ORDER:
        fig = figures.get(key)
        vals = fig.get("values") if isinstance(fig, dict) else None
        if vals and isinstance(vals, list) and len(vals) > 1:
            step = max(1, len(vals) // points)
            spark = {"id": key, "unit": fig.get("unit"), "values": [v for v in vals[::step] if v is not None]}
            break
    findings = an.get("findings") or []
    run = an.get("run") or {}
    return {
        "source": a.get("source"), "contract": an.get("contract"),
        "duration_min": run.get("duration_min"), "session": (run.get("session") or {}).get("type"),
        "headline": [metrics[i] for i in HEADLINE if i in metrics],
        "changes": [m for i, m in metrics.items() if ".late_vs_early." in i],
        "top_finding": findings[0] if findings else None,
        "findings_count": len(findings),
        "caveats": an.get("caveats") or [],
        "spark": spark,
    }


@router.post("/runs")
async def create_run():
    """An empty run, e.g. a phone-only session: add the Sensor Logger export on its Data tab."""
    run_id = await new_run()
    return {"ok": True, "run_id": run_id}


@router.get("/runs/{run_id}")
async def get_run(run_id: str):
    db = get_db()
    run = await _run_or_404(run_id)
    pod_files = await db.pod_files.find({"run_id": run_id}, {"path": 0}).sort("pod_id", 1).to_list(None)
    hr_files = await db.hr_files.find({"run_id": run_id}, {"path": 0}).to_list(None)
    analysis = await db.analyses.find_one({"_id": run["analysis_id"]}) if run.get("analysis_id") else None
    explanations = await db.explanations.find({"run_id": run_id}).sort("created_at", -1).to_list(None)
    return {
        "run": out(run),
        "pod_files": [out(f) for f in pod_files],
        "hr_files": [out(f) for f in hr_files],
        "analysis": out(analysis),
        "explanations": [out(e) for e in explanations],
    }


class RpeIn(BaseModel):
    rpe: int = Field(ge=0, le=10, description="Session RPE, CR-10 scale")
    duration_min: float | None = Field(default=None, gt=0, le=600)
    note: str | None = Field(default=None, max_length=1000)


@router.put("/runs/{run_id}/rpe")
async def set_rpe(run_id: str, body: RpeIn, background: BackgroundTasks):
    run = await _run_or_404(run_id)
    rpe = body.model_dump()
    rpe["session_load"] = round(body.rpe * body.duration_min, 1) if body.duration_min else None
    rpe["entered_at"] = now()
    await get_db().runs.update_one({"_id": run_id}, {"$set": {"rpe": rpe}})
    # The Pipeline puts RPE and session load in the analysis. Queue a run whenever there are
    # files: an analysis already in progress is dropped because its inputs changed (services.py).
    if run.get("analysis_id") or await _has_files(run_id):
        background.add_task(process_run, run_id)
    return rpe


class SpeedStep(BaseModel):
    from_min: float = Field(ge=0, le=600)
    to_min: float = Field(gt=0, le=600)
    speed_kmh: float = Field(gt=0, le=30)
    incline_pct: float | None = Field(default=None, ge=-10, le=40)
    label: str | None = Field(default=None, max_length=120)


class RunNotesIn(BaseModel):
    """Run notes for the Pipeline (analysis-output contract section 9). RPE is entered separately."""
    session_type: str | None = Field(default=None, max_length=120)
    surface: Literal["treadmill", "outdoor"] | None = None
    phone_position: str | None = Field(default=None, max_length=120)
    speed_schedule: list[SpeedStep] | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=2000)


@router.put("/runs/{run_id}/notes")
async def set_notes(run_id: str, body: RunNotesIn, background: BackgroundTasks):
    run = await _run_or_404(run_id)
    notes = body.model_dump()
    for step in notes.get("speed_schedule") or []:
        if step["to_min"] <= step["from_min"]:
            raise HTTPException(422, "each speed step needs to_min after from_min")
    await get_db().runs.update_one({"_id": run_id}, {"$set": {"run_notes": notes, "run_notes_at": now()}})
    if run.get("analysis_id") or await _has_files(run_id):
        background.add_task(process_run, run_id)
    return notes


@router.post("/runs/{run_id}/hr")
async def upload_hr(run_id: str, file: UploadFile, background: BackgroundTasks):
    """Heart-rate phone export (Sensor Logger CSV or zip): the HR slot, kept for older clients."""
    return await _store_export(run_id, file, "hr", background)


@router.post("/runs/{run_id}/phones/{role}")
async def upload_phone(run_id: str, role: str, file: UploadFile, background: BackgroundTasks,
                       mount: Literal["foot", "shin"] = "foot"):
    """Three-slot upload: a Sensor Logger export for the left foot, right foot or HR phone.
    A new file for a filled slot replaces the old one (the old file stays on disk, detached).
    `mount` (foot phones only): where the phone was worn; gait is computed on the foot only."""
    if role not in ROLES:
        raise HTTPException(404, f"role must be one of {', '.join(ROLES)}")
    return await _store_export(run_id, file, role, background, mount if role != "hr" else None)


class MountIn(BaseModel):
    mount: Literal["foot", "shin"]


@router.patch("/files/{file_id}/mount")
async def set_mount(file_id: str, body: MountIn, background: BackgroundTasks):
    """Correct where a foot-slot phone was worn; the run is re-analysed."""
    db = get_db()
    f = await db.hr_files.find_one({"_id": file_id})
    if f is None or (f.get("role") or "hr") == "hr":
        raise HTTPException(404, "no foot-phone file with this id")
    await db.hr_files.update_one({"_id": file_id}, {"$set": {"mount": body.mount}})
    if f.get("run_id"):
        background.add_task(process_run, f["run_id"])
    return {"ok": True, "mount": body.mount}


async def _store_export(run_id: str, file: UploadFile, role: str, background: BackgroundTasks,
                        mount: str | None = None) -> dict:
    db = get_db()
    await _run_or_404(run_id)
    name = SAFE_NAME.sub("_", file.filename or "export.zip")[:120]
    allowed = (".csv", ".zip") if role == "hr" else (".zip",)
    if not name.lower().endswith(allowed):
        raise HTTPException(400, "expected a Sensor Logger export zip" + (" or HR .csv" if role == "hr" else ""))
    dest = settings.data_dir / "raw" / "hr" / run_id
    dest.mkdir(parents=True, exist_ok=True)
    final = dest / name
    if final.exists():
        final = dest / f"{final.stem}_{uuid.uuid4().hex[:6]}{final.suffix}"

    t0, got, crc = time.perf_counter(), 0, 0
    with open(final, "wb") as f:
        while chunk := await file.read(1 << 20):
            got += len(chunk)
            if got > settings.max_hr_bytes:
                f.close()
                final.unlink(missing_ok=True)
                raise HTTPException(413, f"file too large (max {settings.max_hr_bytes // (1024 * 1024)} MB)")
            crc = zlib.crc32(chunk, crc)
            f.write(chunk)
    secs = time.perf_counter() - t0

    # One file per slot: detach the previous one (older files without a role count as "hr").
    slot = {"run_id": run_id, "role": role} if role != "hr" else \
        {"run_id": run_id, "$or": [{"role": "hr"}, {"role": {"$exists": False}}]}
    replaced = [d["_id"] async for d in db.hr_files.find(slot, {"_id": 1})]
    if replaced:
        await db.hr_files.update_many({"_id": {"$in": replaced}},
                                      {"$set": {"run_id": None, "replaced_at": now(), "replaced_from_run": run_id}})

    file_id = new_id("hr")
    await db.hr_files.insert_one({"_id": file_id, "run_id": run_id, "role": role, "mount": mount,
                                  "original_name": file.filename,
                                  "stored_name": final.name, "path": str(final), "bytes": got,
                                  "crc32": f"{crc & 0xFFFFFFFF:08x}", "uploaded_at": now()})
    await db.upload_events.insert_one({"_id": new_id("upl"), "kind": "phone", "role": role, "received_at": now(),
                                       "finished_at": now(), "file_name": name, "run_id": run_id,
                                       "file_id": file_id, "bytes_received": got,
                                       "duration_ms": round(secs * 1000, 1), "status_code": 200, "result": "saved"})
    await db.runs.update_one({"_id": run_id}, {"$set": {"last_upload_at": now(), "status": "received"}})
    background.add_task(process_run, run_id)
    return {"ok": True, "file_id": file_id, "role": role, "bytes": got, "replaced": replaced}


class MoveIn(BaseModel):
    run_id: str | Literal["new"]


@router.patch("/files/{file_id}")
async def move_file(file_id: str, body: MoveIn, background: BackgroundTasks):
    """Move a pod or heart-rate file to another run (or a new one), then reprocess both runs."""
    db = get_db()
    coll = db.pod_files if file_id.startswith("pf_") else db.hr_files
    f = await coll.find_one({"_id": file_id})
    if f is None:
        raise HTTPException(404, "file not found")
    target = await new_run() if body.run_id == "new" else (await _run_or_404(body.run_id))["_id"]
    old = f.get("run_id")
    if coll.name == "hr_files" and target != old:   # one phone per role: the target's file for this slot is detached
        role = f.get("role") or "hr"
        slot = {"run_id": target, "role": role} if role != "hr" else \
            {"run_id": target, "$or": [{"role": "hr"}, {"role": {"$exists": False}}]}
        await db.hr_files.update_many(slot, {"$set": {"run_id": None, "replaced_at": now(),
                                                      "replaced_from_run": target}})
    await coll.update_one({"_id": file_id}, {"$set": {"run_id": target}})
    for rid in {old, target} - {None}:
        pods = await db.pod_files.distinct("pod_id", {"run_id": rid, "kind": "run"})
        await db.runs.update_one({"_id": rid}, {"$set": {"pods": sorted(pods), "last_upload_at": now()}})
        background.add_task(process_run, rid)
    return {"ok": True, "run_id": target}


@router.post("/runs/{run_id}/process")
async def reprocess(run_id: str, background: BackgroundTasks):
    await _run_or_404(run_id)
    background.add_task(process_run, run_id)
    return {"ok": True}


@router.get("/eval/uploads")
async def eval_uploads(limit: int = 1000):
    """Upload log for RQ5 (upload.md section 7)."""
    docs = await get_db().upload_events.find().sort("received_at", -1).limit(limit).to_list(None)
    return [out(d) for d in docs]


def _median(values: list[float]) -> float | None:
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    m = len(v) // 2
    return v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2


@router.get("/eval/summary")
async def eval_summary():
    """Headline evaluation numbers for the landing page (RQ4, RQ5)."""
    db = get_db()
    runs = await db.runs.find({}, {"status": 1, "upload_to_processed_s": 1}).to_list(None)
    pod_events = await db.upload_events.find({"kind": "pod"}, {"result": 1, "throughput_kbps": 1,
                                                               "bytes_received": 1}).to_list(None)
    exps = await db.explanations.find({}, {"error": 1, "latency_ms": 1, "number_check": 1, "cost_usd": 1,
                                           "rating": 1}).to_list(None)
    ok = [e for e in pod_events if e.get("result") in ("saved", "duplicate")]
    saved = [e for e in pod_events if e.get("result") == "saved"]
    good_exps = [e for e in exps if not e.get("error")]
    numbers = sum((e.get("number_check") or {}).get("total", 0) for e in good_exps)
    unmatched = sum((e.get("number_check") or {}).get("unmatched", 0) for e in good_exps)
    ratings = [e["rating"]["usefulness"] for e in good_exps if e.get("rating")]
    latest = next(iter(await runs_by_date(1)), None)
    latest_summary = None
    if latest and latest.get("analysis_id"):
        latest_summary = card_summary(await db.analyses.find_one({"_id": latest["analysis_id"]}, CARD_FIELDS))
    return {
        "runs": {"total": len(runs), "processed": sum(r.get("status") == "processed" for r in runs),
                 "failed": sum(r.get("status") == "failed" for r in runs),
                 "median_upload_to_processed_s": _median([r.get("upload_to_processed_s") for r in runs])},
        "uploads": {"attempts": len(pod_events), "accepted": len(ok),
                    "incomplete": sum(e.get("result") == "incomplete" for e in pod_events),
                    "rejected": sum(e.get("result") == "rejected" for e in pod_events),
                    "success_rate": round(len(ok) / len(pod_events), 3) if pod_events else None,
                    "bytes_stored": sum(e.get("bytes_received") or 0 for e in saved),
                    "median_kbps": _median([e.get("throughput_kbps") for e in saved])},
        "explanations": {"total": len(exps), "failed": len(exps) - len(good_exps),
                         "numbers_checked": numbers, "numbers_unmatched": unmatched,
                         "median_latency_ms": _median([e.get("latency_ms") for e in good_exps]),
                         "total_cost_usd": round(sum(e.get("cost_usd") or 0 for e in good_exps), 6),
                         "mean_usefulness": round(sum(ratings) / len(ratings), 2) if ratings else None,
                         "rated": len(ratings)},
        "latest_run": ({"id": latest["_id"], "started_at": latest.get("started_at"),
                        "created_at": latest.get("created_at"), "status": latest.get("status"),
                        "pods": latest.get("pods", []), "summary": latest_summary} if latest else None),
    }


@router.get("/eval/runs")
async def eval_runs():
    """Per-run timings for RQ5: upload to processed result."""
    fields = {"created_at": 1, "status": 1, "pods": 1, "first_upload_at": 1, "last_upload_at": 1,
              "processing_started_at": 1, "processed_at": 1, "processing_s": 1, "upload_to_processed_s": 1,
              "analysis_source": 1, "error": 1}
    docs = await get_db().runs.find({}, fields).sort("created_at", -1).to_list(None)
    return [out(d) for d in docs]


@router.delete("/runs/{run_id}")
async def delete_run(run_id: str):
    """Remove a run and its records (files, analyses, explanations), e.g. a test recording.
    Raw files stay on disk. A streamed recording in it is marked deleted, so the sweep does not
    bring it back."""
    db = get_db()
    await _run_or_404(run_id)
    removed = {}
    for name in ("pod_files", "hr_files", "analyses", "explanations"):
        removed[name] = (await db[name].delete_many({"run_id": run_id})).deleted_count
    await db.streams.update_many({"run_id": run_id}, {"$set": {"status": "deleted", "updated_at": now()}})
    await db.runs.delete_one({"_id": run_id})
    return {"ok": True, "removed": removed}
