"""Run grouping and background processing (upload.md section 6)."""

import logging
from datetime import datetime, timedelta, timezone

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


async def explain_run(run_id: str, question_id: str = "overview") -> dict:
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


WEEK_TZ = "Europe/London"


def _week_start(when: datetime):
    """Monday (a date) of the Monday-to-Sunday week containing `when`, in UK time."""
    from zoneinfo import ZoneInfo

    try:
        local = when.astimezone(ZoneInfo(WEEK_TZ))
    except Exception:  # no tz database in the image: UTC is at most an hour out, only at midnight
        local = when.astimezone(timezone.utc)
    d = local.date()
    return d - timedelta(days=d.weekday())


async def load_history(db, run: dict | None) -> dict:
    """Weekly load input for the high_weekly_load flag (Pipeline 0.8.0, contract section 4.11):

        {"this_week": [AU of this runner's OTHER runs earlier in this run's week],
         "previous_weeks": [total AU per complete week before it, oldest first, 0 for a week with no runs]}

    Weeks run Monday 00:00 to Sunday 23:59, UK time, by run start. Loads are the session_load_au the
    Pipeline stored for each earlier run (RPE x Pipeline minutes); runs without one count as 0. This
    run is always left out, including when it is re-analysed."""
    empty = {"this_week": [], "previous_weeks": []}
    if not run:
        return empty
    when = run.get("started_at") or run.get("created_at")
    if when is None:
        return empty
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    this_monday = _week_start(when)
    others = await db.runs.find({"_id": {"$ne": run["_id"]}, "analysis_id": {"$ne": None}},
                                {"analysis_id": 1, "started_at": 1, "created_at": 1}).to_list(None)
    loads = {a["_id"]: ((a.get("analysis") or {}).get("run") or {}).get("session_load_au")
             async for a in db.analyses.find({"_id": {"$in": [r["analysis_id"] for r in others]}},
                                             {"analysis.run.session_load_au": 1})}
    this_week: list[float] = []
    weekly: dict = {}
    for r in others:
        t = r.get("started_at") or r.get("created_at")
        if t is None:
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        if t >= when:
            continue  # only runs before this one
        load = loads.get(r["analysis_id"])
        load = float(load) if isinstance(load, (int, float)) else None
        monday = _week_start(t)
        if monday == this_monday:
            if load is not None:
                this_week.append(load)
        elif monday < this_monday:
            weekly[monday] = weekly.get(monday, 0.0) + (load or 0.0)
    previous: list[float] = []
    if weekly:
        week = min(weekly)
        while week < this_monday:  # every complete week from the first one with a run, 0 when empty
            previous.append(round(weekly.get(week, 0.0), 1))
            week += timedelta(days=7)
    return {"this_week": this_week, "previous_weeks": previous}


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
        history = await load_history(db, run)
        analysis, source = await run_in_threadpool(pipeline.analyse, run, pod_files, hr_files, history)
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
    if settings.auto_overview and settings.openrouter_api_key:
        # The run page shows this overview at the top; it is made once per analysis, so a page
        # visit reads it instead of calling the model again. A failure leaves a stored error and
        # the page offers to try again.
        try:
            await explain_run(run_id, "overview")
        except Exception:
            log.warning("automatic overview failed for %s", run_id, exc_info=True)
