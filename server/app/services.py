"""Run grouping and background processing (upload.md section 6)."""

import logging
from datetime import datetime, timezone

from starlette.concurrency import run_in_threadpool

from . import pipeline
from .config import settings
from .db import get_db, new_id, now

log = logging.getLogger("runpod")


async def new_run(start_unix: int | None = None) -> str:
    run_id = new_id("run")
    await get_db().runs.insert_one({
        "_id": run_id,
        "created_at": now(),
        "start_unix": start_unix or None,
        "started_at": datetime.fromtimestamp(start_unix, timezone.utc) if start_unix else None,
        "status": "received",
        "pods": [],
        "rpe": None,
        "analysis_id": None,
    })
    return run_id


async def assign_run(start_unix: int) -> str:
    """Join a run whose files started within the grouping window, else create one."""
    if start_unix:
        w = settings.group_window_s
        r = await get_db().runs.find_one(
            {"start_unix": {"$gte": start_unix - w, "$lte": start_unix + w}}, sort=[("start_unix", 1)]
        )
        if r:
            return r["_id"]
    return await new_run(start_unix)


async def process_run(run_id: str) -> None:
    """Run the Pipeline on all of a run's files and store the analysis JSON."""
    db = get_db()
    run = await db.runs.find_one({"_id": run_id})
    if run is None:
        return
    pod_files = await db.pod_files.find({"run_id": run_id}).to_list(None)
    hr_files = await db.hr_files.find({"run_id": run_id}).to_list(None)
    if not pod_files and not hr_files:
        await db.runs.update_one({"_id": run_id}, {"$set": {"status": "empty"}})
        return

    t0 = now()
    await db.runs.update_one({"_id": run_id}, {"$set": {"status": "processing", "processing_started_at": t0,
                                                         "error": None}})
    try:
        analysis, source = await run_in_threadpool(pipeline.analyse, run, pod_files, hr_files)
    except Exception as e:  # keep the error on the run for the dashboard and RQ5
        log.exception("pipeline failed for %s", run_id)
        await db.runs.update_one({"_id": run_id}, {"$set": {"status": "failed", "error": f"{type(e).__name__}: {e}",
                                                             "processed_at": now()}})
        return

    t1 = now()
    analysis_id = new_id("ana")
    await db.analyses.insert_one({
        "_id": analysis_id, "run_id": run_id, "created_at": t1, "source": source,
        "inputs": {"pod_files": [f["_id"] for f in pod_files], "hr_files": [f["_id"] for f in hr_files]},
        "analysis": analysis,
    })
    last_upload = run.get("last_upload_at") or t0
    update = {
        "status": "processed",
        "analysis_id": analysis_id,
        "analysis_source": source,
        "analysis_contract": analysis.get("contract"),
        "processed_at": t1,
        "processing_s": (t1 - t0).total_seconds(),
    }
    # RQ5 measures the first result after the last upload; a later re-analysis (new RPE or
    # notes, a newer pipeline) keeps that value instead of counting the hours since the upload.
    prev = run.get("processed_at")
    if prev is None or run.get("last_upload_at") is None or prev < run["last_upload_at"] or run.get("status") == "failed":
        update["upload_to_processed_s"] = (t1 - last_upload).total_seconds()
    # A phone-only run has no pod clock: take the start time the Pipeline found.
    start_utc = (analysis.get("run") or {}).get("start_utc")
    if not run.get("started_at") and start_utc:
        try:
            update["started_at"] = datetime.fromisoformat(start_utc.replace("Z", "+00:00"))
        except ValueError:
            pass
    await db.runs.update_one({"_id": run_id}, {"$set": update})
