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


async def assign_run(start_unix: int, role: str | None = None) -> str:
    """Join a run whose files started within the grouping window, else create one.

    With a phone role (streamed runs, CTI-18), only a run whose slot for that role is still free
    is joined, so a second recording from the same phone never replaces the first."""
    if start_unix:
        db = get_db()
        w = settings.group_window_s
        async for r in db.runs.find({"start_unix": {"$gte": start_unix - w, "$lte": start_unix + w}}).sort(
                "start_unix", 1):
            if role is None:
                return r["_id"]
            # No role on a phone file means the HR phone (roles.role_of); role None matches a missing field.
            roles = [role, None] if role == "hr" else [role]
            if not await db.hr_files.find_one({"run_id": r["_id"], "role": {"$in": roles}}, {"_id": 1}):
                return r["_id"]
    return await new_run(start_unix)


async def explain_run(run_id: str, question_id: str = "explain") -> dict:
    """Ask the LLM about the run's current analysis and store the answer (or the failure)."""
    from . import llm

    db = get_db()
    run = await db.runs.find_one({"_id": run_id})
    if run is None or not run.get("analysis_id"):
        raise llm.NoLlmInput("run has no analysis yet")
    analysis = await db.analyses.find_one({"_id": run["analysis_id"]})
    try:
        result = await llm.explain(analysis["analysis"], question_id)
    except (llm.LlmNotConfigured, llm.NoLlmInput):
        raise
    except Exception as e:
        await db.explanations.insert_one({"_id": new_id("exp"), "run_id": run_id, "analysis_id": run["analysis_id"],
                                          "created_at": now(), "question_id": question_id, "error": str(e)[:1000]})
        raise
    doc = {"_id": new_id("exp"), "run_id": run_id, "analysis_id": run["analysis_id"], "created_at": now(),
           "rating": None, **result}
    await db.explanations.insert_one(doc)
    return doc


async def _inputs(db, run_id: str) -> tuple[dict | None, list[dict], list[dict], tuple]:
    """The run, its files, and a signature of everything the Pipeline is given."""
    run = await db.runs.find_one({"_id": run_id})
    pod_files = await db.pod_files.find({"run_id": run_id}).to_list(None)
    hr_files = await db.hr_files.find({"run_id": run_id}).to_list(None)
    sig = (tuple(sorted(f["_id"] for f in pod_files)),
           tuple(sorted((f["_id"], f.get("role") or "hr", f.get("mount") or "") for f in hr_files)),
           repr((run or {}).get("run_notes")), repr(((run or {}).get("rpe") or {}).get("rpe")))
    return run, pod_files, hr_files, sig


async def process_run(run_id: str) -> None:
    """Run the Pipeline on all of a run's files and store the analysis JSON.

    Every change to a run's inputs (an upload, notes, RPE, a moved file) queues its own
    process_run, so several can overlap (three slot uploads in a row). A result whose inputs
    are no longer the run's current inputs is dropped: the newer task will store its own."""
    db = get_db()
    run, pod_files, hr_files, sig = await _inputs(db, run_id)
    if run is None:
        return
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
        if (await _inputs(db, run_id))[3] != sig:
            log.info("dropped a failed analysis of %s: its inputs changed meanwhile", run_id)
            return
        await db.runs.update_one({"_id": run_id}, {"$set": {"status": "failed", "error": f"{type(e).__name__}: {e}",
                                                             "processed_at": now()}})
        return

    if (await _inputs(db, run_id))[3] != sig:
        log.info("dropped an analysis of %s: its inputs changed while it ran", run_id)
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
    last = run.get("last_upload_at")
    if prev is None or last is None or prev < last or run.get("status") == "failed":
        update["upload_to_processed_s"] = (t1 - last_upload).total_seconds()
    # A phone-only run has no pod clock: take the start time the Pipeline found.
    start_utc = (analysis.get("run") or {}).get("start_utc")
    if not run.get("started_at") and start_utc:
        try:
            update["started_at"] = datetime.fromisoformat(start_utc.replace("Z", "+00:00"))
        except ValueError:
            pass
    await db.runs.update_one({"_id": run_id}, {"$set": update})
