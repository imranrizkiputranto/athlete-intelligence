"""Evaluation tables across runs, for the report: RQ3, RQ4 and RQ5, each as JSON and as CSV.

    GET /api/eval/tables/{name}        JSON rows
    GET /api/eval/tables/{name}.csv    the same rows as a CSV download

Names: rq3_runs, rq4_models, rq4_explanations, rq5_uploads, rq5_runs, rq5_push_sessions,
rq5_push_batches, rq5_streams.
Every value is copied from a stored analysis, explanation or log entry; the only arithmetic
is counting, summing and taking medians across rows. Descriptive only (RQ3: no significance
testing with 3 to 5 runs, project log S2).
"""

import csv
import io
from datetime import datetime

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from ..db import get_db
from ..pipeline import KNOWN_CONTRACTS

router = APIRouter()

# Same columns as analysis/runpod/compare.py, so the App table and the Pipeline's
# runs_summary.csv agree. (column, metric id or analysis field, unit)
RQ3_COLUMNS = [
    ("date", "run.date_local", ""),
    ("session", "run.session.type", ""),
    ("rpe", "run.rpe", ""),
    ("duration_min", "run.duration_min", "min"),
    ("session_load_au", "run.session_load_au", "AU"),
    ("contact_late_vs_early_left_pct", "contact_time_ms.late_vs_early.left", "%"),
    ("contact_late_vs_early_right_pct", "contact_time_ms.late_vs_early.right", "%"),
    ("asymmetry_change_pp", "contact_time_asymmetry.late_vs_early.both", "pp"),
    ("hr_late_vs_early_bpm", "hr_mean_bpm.late_vs_early.both", "bpm"),
    ("hr_drift_steady_bpm_per_min", "hr_drift_bpm_per_min.steady.both", "bpm/min"),
    ("cadence_late_vs_early_pct", "cadence_spm.late_vs_early.both", "%"),
    ("matched_by", "segmentation.windows.matched_by", ""),
    ("movement_source", "movement", ""),
    ("pipeline_version", "provenance.pipeline_version", ""),
    ("git_commit", "provenance.git_commit", ""),
]


def _get(d, path: str):
    for k in path.split("."):
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def _median(values):
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    m = len(v) // 2
    return v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


async def _latest_analyses() -> list[tuple[dict, dict]]:
    """(run, analysis) for every run whose current analysis uses a contract we know."""
    db = get_db()
    runs = await db.runs.find({"analysis_id": {"$exists": True}}).sort("created_at", 1).to_list(None)
    ids = [r["analysis_id"] for r in runs]
    by_id = {a["_id"]: a async for a in db.analyses.find({"_id": {"$in": ids}})}
    pairs = []
    for r in runs:
        doc = by_id.get(r["analysis_id"])
        a = (doc or {}).get("analysis") or {}
        if a.get("contract") in KNOWN_CONTRACTS:
            pairs.append((r, {**a, "_source": doc.get("source")}))
    return pairs


async def rq3_runs() -> list[dict]:
    """RQ3: per run, session load next to the late-vs-early changes."""
    rows = []
    for run, a in await _latest_analyses():
        metrics = {m["id"]: m for m in a.get("metrics", [])}
        row = {"run_id": run["_id"], "analysis_source": a["_source"]}
        for col, key, _ in RQ3_COLUMNS:
            if key == "movement":
                srcs = {x.get("source") for x in a.get("sources", []) if isinstance(x, dict)}
                gait = (a.get("stages") or {}).get("gait") == "done"
                row[col] = ("foot phones" if gait and "phone_pod" in srcs else "foot pods" if gait
                            else "phone")  # same rule as analysis/runpod/compare.py
            elif key in metrics:
                m = metrics[key]
                row[col] = m.get("value") if m.get("status") in ("ok", "caveat") else None
            else:
                row[col] = _get(a, key)
        rows.append(row)
    return sorted(rows, key=lambda r: r.get("date") or "")


async def rq4_explanations() -> list[dict]:
    """RQ4: one row per LLM call, failures included."""
    docs = await get_db().explanations.find({}, {"request": 0, "text": 0, "pipeline_findings": 0, "usage": 0}) \
        .sort("created_at", 1).to_list(None)
    rows = []
    for e in docs:
        nc = e.get("number_check") or {}
        rating = e.get("rating") or {}
        rows.append({
            "explanation_id": e["_id"], "run_id": e.get("run_id"), "created_at": _iso(e.get("created_at")),
            "model_requested": e.get("model_requested"), "model": e.get("model"),
            "prompt_version": e.get("prompt_version"), "question_id": e.get("question_id"),
            "ok": not e.get("error"), "numbers": nc.get("total"),
            "numbers_found": (nc["total"] - nc.get("unmatched", 0)) if "total" in nc else None,
            "numbers_rounded": nc.get("rounded"), "numbers_not_found": nc.get("unmatched"),
            "latency_ms": e.get("latency_ms"), "cost_usd": e.get("cost_usd"),
            "usefulness": rating.get("usefulness"), "accurate": rating.get("accurate"),
            "error": (e.get("error") or "")[:200] or None,
        })
    return rows


async def rq4_models() -> list[dict]:
    """RQ4: explanation calls grouped by the model that answered and the prompt version."""
    groups: dict[tuple, list[dict]] = {}
    for r in await rq4_explanations():
        key = (r["model"] or r["model_requested"] or "unknown", r["prompt_version"] or "unknown")
        groups.setdefault(key, []).append(r)
    rows = []
    for (model, prompt), rs in sorted(groups.items()):
        ok = [r for r in rs if r["ok"]]
        rated = [r["usefulness"] for r in ok if r["usefulness"] is not None]
        rows.append({
            "model": model, "prompt_version": prompt, "calls": len(rs), "failed": len(rs) - len(ok),
            "numbers": sum(r["numbers"] or 0 for r in ok),
            "numbers_found": sum(r["numbers_found"] or 0 for r in ok),
            "numbers_rounded": sum(r["numbers_rounded"] or 0 for r in ok),
            "numbers_not_found": sum(r["numbers_not_found"] or 0 for r in ok),
            "answers_all_found": sum(1 for r in ok if r["numbers_not_found"] == 0),
            "median_latency_ms": _median([r["latency_ms"] for r in ok]),
            "total_cost_usd": round(sum(r["cost_usd"] or 0 for r in ok), 6),
            "rated": len(rated), "mean_usefulness": round(sum(rated) / len(rated), 2) if rated else None,
        })
    return rows


async def rq5_uploads() -> list[dict]:
    """RQ5: every upload attempt, oldest first (upload.md section 7)."""
    fields = ["received_at", "kind", "pod_id", "file_name", "run_id", "status_code", "result", "error",
              "bytes_expected", "bytes_received", "duration_ms", "throughput_kbps", "crc_claimed",
              "crc_computed", "pod_fw", "pod_rssi_dbm", "pod_vbat_v"]
    docs = await get_db().upload_events.find().sort("received_at", 1).to_list(None)
    return [{"upload_id": d["_id"], **{f: _iso(d.get(f)) for f in fields}} for d in docs]


async def rq5_runs() -> list[dict]:
    """RQ5: per run, how long from the last upload to a result, and how much data was kept."""
    db = get_db()
    runs = await db.runs.find().sort("created_at", 1).to_list(None)
    ids = [r["analysis_id"] for r in runs if r.get("analysis_id")]
    quality = {a["_id"]: (a.get("analysis") or {}).get("quality") or {}
               async for a in db.analyses.find({"_id": {"$in": ids}}, {"analysis.quality": 1})}
    rows = []
    for r in runs:
        streams = (quality.get(r.get("analysis_id")) or {}).get("streams") or {}
        kept = {k: s.get("samples_kept_pct") for k, s in streams.items() if isinstance(s, dict)}
        rows.append({
            "run_id": r["_id"], "created_at": _iso(r.get("created_at")), "status": r.get("status"),
            "pods": "+".join(r.get("pods") or []), "analysis_source": r.get("analysis_source"),
            "first_upload_at": _iso(r.get("first_upload_at")), "last_upload_at": _iso(r.get("last_upload_at")),
            "processing_s": r.get("processing_s"), "upload_to_processed_s": r.get("upload_to_processed_s"),
            "streams": len(kept),
            "samples_kept_min_pct": min((v for v in kept.values() if v is not None), default=None),
            "error": (r.get("error") or "")[:200] or None,
        })
    return rows


async def rq5_push_batches() -> list[dict]:
    """RQ5: every streamed batch (Sensor Logger HTTP Push, CTI-14), oldest first."""
    docs = await get_db().ingest_batches.find({}, {"path": 0}).sort("received_at", 1).to_list(None)
    keep = ["phone", "device_id", "session_id", "message_id", "test", "received_at", "samples", "first_sample_ns",
            "last_sample_ns", "bytes_raw", "bytes_gzip", "receive_ms", "server_ms", "handling_ms", "result", "error"]
    return [{"batch_id": d["_id"], **{k: _iso(d.get(k)) for k in keep},
             "sensors": " ".join(f"{k}:{v.get('n')}" for k, v in sorted((d.get("sensors") or {}).items())) or None}
            for d in docs]


def _sensor_rates(ds: list[dict]) -> str | None:
    """'accelerometer 100.0/s, gravity 100.0/s' over a recording: samples / time span per sensor."""
    agg: dict[str, list] = {}
    for d in ds:
        for name, v in (d.get("sensors") or {}).items():
            a = agg.setdefault(name, [0, None, None])
            a[0] += v.get("n") or 0
            if v.get("t0") is not None:
                a[1] = v["t0"] if a[1] is None else min(a[1], v["t0"])
                a[2] = v["t1"] if a[2] is None else max(a[2], v["t1"])
    parts = []
    for name, (n, lo, hi) in sorted(agg.items(), key=lambda x: -x[1][0]):
        rate = f"{(n - 1) / ((hi - lo) / 1e9):.1f}/s" if lo is not None and hi and hi > lo else "rate n/a"
        parts.append(f"{name} {rate}")
    return ", ".join(parts) or None


async def rq5_push_sessions() -> list[dict]:
    """RQ5: one row per phone recording (device and session): batches, missing messageIds, gaps,
    data rate and delay. Sensor Logger's test-button batches are left out."""
    docs = await get_db().ingest_batches.find({"result": "saved", "test": {"$ne": True}}, {"path": 0}) \
        .sort("received_at", 1).to_list(None)
    groups: dict[tuple, list[dict]] = {}
    for d in docs:
        groups.setdefault((d.get("phone"), d.get("device_id"), d.get("session_id")), []).append(d)
    rows = []
    for (phone, device, session), ds in groups.items():
        arr = [d["received_at"].timestamp() for d in ds]
        gaps = [b - a for a, b in zip(arr, arr[1:], strict=False)]
        ids = [d["message_id"] for d in ds if isinstance(d.get("message_id"), int)]
        missing = sorted(set(range(min(ids), max(ids) + 1)) - set(ids)) if ids else []
        span = arr[-1] - arr[0]
        raw = sum(d.get("bytes_raw") or 0 for d in ds)
        gz = sum(d.get("bytes_gzip") or 0 for d in ds)
        per_min = (len(ds) - 1) / len(ds) * 60 / span if span > 0 else None  # batches spanned per minute
        delays = [d["received_at"].timestamp() - d["last_sample_ns"] / 1e9 for d in ds if d.get("last_sample_ns")]
        firsts = [d["first_sample_ns"] for d in ds if d.get("first_sample_ns")]
        lasts = [d["last_sample_ns"] for d in ds if d.get("last_sample_ns")]
        rows.append({
            "phone": phone, "device_id": device, "session_id": session,
            "first_arrival": _iso(ds[0]["received_at"]), "last_arrival": _iso(ds[-1]["received_at"]),
            "arrival_span_s": round(span, 1), "batches": len(ds),
            "message_id_first": min(ids) if ids else None, "message_id_last": max(ids) if ids else None,
            "missing_messages": len(missing), "missing_message_ids": " ".join(map(str, missing[:50])) or None,
            "duplicate_messages": len(ids) - len(set(ids)),
            "median_interval_s": round(_median(gaps), 3) if gaps else None,
            "max_interval_s": round(max(gaps), 2) if gaps else None,
            "gaps_over_2s": sum(g > 2 for g in gaps),
            "samples": sum(d.get("samples") or 0 for d in ds),
            "sensors": _sensor_rates(ds),
            "sample_span_s": round((max(lasts) - min(firsts)) / 1e9, 1) if firsts and lasts else None,
            "mb_raw": round(raw / 1e6, 2), "mb_gzip": round(gz / 1e6, 2),
            "mb_per_min_raw": round(raw / 1e6 * per_min, 2) if per_min else None,
            "median_handling_ms": _median([d.get("handling_ms") for d in ds]),
            # receive = request start to body complete as seen by the server (behind Railway's proxy);
            # server = decode, gzip, write and log
            "median_receive_ms": _median([d.get("receive_ms") for d in ds]),
            "median_server_ms": _median([d.get("server_ms") for d in ds]),
            # newest sample to arrival; phone and server clocks are not synchronised, so indicative only
            "median_delay_s": round(_median(delays), 2) if delays else None,
        })
    return rows


async def rq5_streams() -> list[dict]:
    """RQ5, streamed runs (CTI-18): one row per phone recording as assembled into a run: what
    arrived, what was lost, sample gaps per sensor, delay, and stream end to processed result."""
    db = get_db()
    docs = await db.streams.find().sort("first_received_at", 1).to_list(None)
    runs = {r["_id"]: r async for r in db.runs.find({"_id": {"$in": [d.get("run_id") for d in docs]}},
                                                     {"status": 1, "upload_to_processed_s": 1})}
    rows = []
    for d in docs:
        c = d.get("completeness") or {}
        sensors = c.get("sensors") or {}
        run = runs.get(d.get("run_id")) or {}
        acc = sensors.get("accelerometer") or {}
        rows.append({
            "stream_id": d["_id"], "phone": d.get("phone"), "status": d.get("status"), "run_id": d.get("run_id"),
            "run_status": run.get("status"), "first_received_at": _iso(d.get("first_received_at")),
            "last_received_at": _iso(d.get("last_received_at")), "span_s": c.get("span_s"),
            "batches": c.get("batches"), "missing_messages": c.get("missing_messages"), "loss_pct": c.get("loss_pct"),
            "duplicates": c.get("duplicates"), "out_of_order": c.get("out_of_order"), "samples": c.get("samples"),
            "sensors": ", ".join(f"{n} {v.get('rate_hz')}/s" for n, v in sensors.items()) or None,
            # Gaps on the accelerometer only: every motion stream shares its timestamps, and the
            # sparse Bluetooth streams (signal strength, metadata) would count their normal spacing.
            "acc_rate_hz": acc.get("rate_hz"), "acc_samples": acc.get("samples"), "acc_gaps": acc.get("gaps"),
            "acc_gap_total_s": acc.get("gap_total_s"), "acc_longest_gap_s": acc.get("longest_gap_s"),
            "acc_gap_pct_of_span": (round(100 * acc["gap_total_s"] / c["span_s"], 2)
                                    if acc.get("gap_total_s") is not None and c.get("span_s") else None),
            "median_delay_s": c.get("median_delay_s"), "max_delay_s": c.get("max_delay_s"),
            "stream_end_to_processed_s": run.get("upload_to_processed_s"),
            "reason": d.get("reason") or (d.get("error") or "")[:200] or None,
        })
    return rows


TABLES = {"rq3_runs": rq3_runs, "rq4_models": rq4_models, "rq4_explanations": rq4_explanations,
          "rq5_uploads": rq5_uploads, "rq5_runs": rq5_runs,
          "rq5_push_sessions": rq5_push_sessions, "rq5_push_batches": rq5_push_batches,
          "rq5_streams": rq5_streams}


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return buf.getvalue()


@router.get("/eval/tables/{name}")
async def table(name: str):
    as_csv = name.endswith(".csv")
    key = name.removesuffix(".csv")
    if key not in TABLES:
        raise HTTPException(404, f"unknown table; choose one of {', '.join(TABLES)}")
    rows = await TABLES[key]()
    if not as_csv:
        return rows
    return Response(to_csv(rows), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="runpod_{key}.csv"'})
