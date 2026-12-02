"""Recommendation flags (CTI-8, pipeline 0.7.0): yes/no signals from metrics the Pipeline already
computed, for the LLM to word a next-session recommendation (analysis-output.md section 4.12).

The Pipeline decides; the LLM only words. Each flag carries the values and the threshold that
decided it, a one-line reason (every number in it also appears in `values` or `threshold`), and
its basis: "source" (a threshold taken from a paper read in full) or "ours" (a project choice).
Thresholds live in config [flags]; sources and their limits are listed in
docs/report-notes/pipeline.md section 8.

triggered: True or False when evaluated; None when the data needed is missing (`reason` says why).
"""

from __future__ import annotations

import numpy as np

from .config import Config


def _m(metrics: dict, mid: str):
    m = metrics.get(mid)
    return m if m and m["status"] in ("ok", "caveat") and m["value"] is not None else None


def _flag(id_, label, triggered, reason, *, basis, source=None, values=None, threshold=None, metric_ids=(),
          **extra) -> dict:
    return {"id": id_, "label": label, "triggered": triggered, "reason": reason, "values": values or {},
            "threshold": threshold or {}, "basis": basis, "source": source, "metric_ids": list(metric_ids)} | extra


def hr_drift(M: dict, windows: dict, c: dict) -> dict:
    label = "Heart rate drifted upwards at the same pace"
    src = "Smyth et al. 2022, Sports Med 52:2283 (onset of decoupling above 1.025; groups below 1.1, 1.1 to 1.2, 1.2 or more)"
    e, l = _m(M, "hr_mean_bpm.early.both"), _m(M, "hr_mean_bpm.late.both")
    if not (e and l and windows):
        return _flag("hr_drift", label, None, "No early and late heart-rate windows at matched pace.", basis="source",
                     source=src)
    ratio = round(l["value"] / e["value"], 3)
    on, mod, high = c["hr_drift_ratio_onset"], c["hr_drift_ratio_moderate"], c["hr_drift_ratio_high"]
    level = "high" if ratio >= high else "moderate" if ratio >= mod else "low"
    trig = ratio >= on
    by = ("the same treadmill speed" if windows.get("matched_by") == "speed" else "a similar cadence (no speed recorded)")
    reason = (f"Late-window heart rate was {ratio} times the early-window value ({l['value']} vs {e['value']} bpm) at "
              f"{by}; the flag is raised at {on} or more.")
    return _flag("hr_drift", label, trig, reason, basis="source", source=src,
                 values={"hr_early_bpm": e["value"], "hr_late_bpm": l["value"], "ratio_late_to_early": ratio,
                         "matched_by": windows.get("matched_by")},
                 threshold={"ratio_onset": on, "ratio_moderate": mod, "ratio_high": high},
                 metric_ids=[e["id"], l["id"]], level=level)


def hard_session(run: dict, c: dict) -> dict:
    label = "Session rated very hard"
    src = "Foster et al. 2001, J Strength Cond Res 15(1):109 (modified CR-10 scale: 7 = Very Hard)"
    rpe = run.get("rpe")
    if rpe is None:
        return _flag("hard_session", label, None, "No session RPE was entered.", basis="source", source=src)
    t = c["hard_session_rpe"]
    trig = rpe >= t
    return _flag("hard_session", label, trig,
                 f"Session RPE was {rpe}; the flag is raised at {t} (Very Hard) or more.",
                 basis="source", source=src, values={"rpe": rpe}, threshold={"rpe_min": t})


def high_weekly_load(run: dict, history: dict | None, c: dict) -> dict:
    """Weekly load (0.8.0, App request, Imran's decision 2 Dec): this week's load so far, including this
    run, against the median of the previous complete weeks. The server sums the loads, with Monday to
    Sunday weeks in Europe/London; the pipeline does not know other runs' dates (contract section 4.11)."""
    label = "Load this week above this runner's usual week"
    n, need = c["weekly_lookback"], c["weekly_min_weeks"]
    thr = {"lookback_weeks": n, "min_weeks": need}
    load = run.get("session_load_au")
    if load is None:
        return _flag("high_weekly_load", label, None, "No session load for this run (needs RPE and duration).",
                     basis="ours", threshold=thr)
    if not isinstance(history, dict):
        return _flag("high_weekly_load", label, None, "No weekly load history was given.", basis="ours",
                     values={"this_run_au": load}, threshold=thr)
    earlier = [float(x) for x in (history.get("this_week") or []) if x is not None]
    weeks = [float(x) for x in (history.get("previous_weeks") or []) if x is not None][-n:]
    week = round(load + sum(earlier), 1)
    vals = {"this_run_au": load, "week_so_far_au": week, "earlier_runs_this_week": len(earlier),
            "previous_weeks_au": weeks}
    if len(weeks) < need:
        return _flag("high_weekly_load", label, None,
                     f"This week's load so far is {week} AU; at least {need} earlier complete weeks are needed to "
                     f"compare (have {len(weeks)}).", basis="ours", values=vals | {"weeks_used": len(weeks)},
                     threshold=thr)
    med = round(float(np.median(weeks)), 1)
    trig = week > med
    return _flag("high_weekly_load", label, trig,
                 f"This week's load so far is {week} AU against a median of {med} AU over the previous "
                 f"{len(weeks)} weeks; the flag is raised above the median.", basis="ours",
                 values=vals | {"median_previous_weeks_au": med, "weeks_used": len(weeks)}, threshold=thr)


def contact_time_rose(M: dict) -> dict:
    label = "Ground contact time rose late vs early"
    src = "Direction only: Apte et al. 2021, Front Physiol 12:646042 (contact time increases with fatigue)"
    feet = {s: _m(M, f"contact_time_ms.late_vs_early.{s}") for s in ("left", "right")}
    feet = {s: m for s, m in feet.items() if m and m.get("ci95") and None not in m["ci95"]}
    if not feet:
        return _flag("contact_time_rose", label, None, "No late vs early contact-time change with a CI.",
                     basis="ours", source=src)
    rose = [s for s, m in feet.items() if m["ci95"][0] > 0]
    parts = [f"{s} {m['value']}% (CI {m['ci95'][0]} to {m['ci95'][1]})" for s, m in feet.items()]
    reason = ("Late vs early contact time: " + "; ".join(parts) + ". The flag is raised when a whole CI is above 0.")
    return _flag("contact_time_rose", label, bool(rose), reason, basis="ours", source=src,
                 values={f"{s}_pct": m["value"] for s, m in feet.items()}
                 | {f"{s}_ci95": m["ci95"] for s, m in feet.items()} | {"feet_rose": rose},
                 threshold={"ci_lower_above": 0}, metric_ids=[m["id"] for m in feet.values()])


def asymmetry_high(M: dict, c: dict) -> dict:
    label = "Left vs right contact-time asymmetry high"
    src = ("Glassbrook et al. 2018, ISBS Proc 36:622 (15% commonly used for the symmetry index; origin in strength "
           "tests, so weak for gait)")
    ws = {w: _m(M, f"contact_time_asymmetry.{w}.both") for w in ("early", "late")}
    ws = {w: m for w, m in ws.items() if m}
    if not ws:
        return _flag("asymmetry_high", label, None, "Asymmetry needs both feet and matched windows.", basis="source",
                     source=src)
    t = c["asymmetry_si_pct"]
    trig = any(abs(m["value"]) >= t for m in ws.values())
    parts = [f"{w} {m['value']}%" for w, m in ws.items()]
    return _flag("asymmetry_high", label, trig,
                 f"Symmetry index: {', '.join(parts)}; the flag is raised at {t}% or more either way.",
                 basis="source", source=src, values={f"si_{w}_pct": m["value"] for w, m in ws.items()},
                 threshold={"abs_si_pct_min": t}, metric_ids=[m["id"] for m in ws.values()])


def asymmetry_grew(M: dict) -> dict:
    label = "Left vs right asymmetry grew late vs early"
    a = _m(M, "contact_time_asymmetry.late_vs_early.both")
    if not a or not a.get("ci95") or None in a["ci95"]:
        return _flag("asymmetry_grew", label, None, "No asymmetry change with a CI.", basis="ours")
    trig = a["ci95"][0] > 0
    return _flag("asymmetry_grew", label, trig,
                 f"The size of the asymmetry changed by {a['value']} percentage points late vs early (CI "
                 f"{a['ci95'][0]} to {a['ci95'][1]}); the flag is raised when the whole CI is above 0.",
                 basis="ours", values={"change_pp": a["value"], "ci95": a["ci95"]}, threshold={"ci_lower_above": 0},
                 metric_ids=[a["id"]])


def low_confidence(M: dict, caveats: list[str], relationship: dict | None, c: dict) -> dict:
    label = "Data quality limits this run"
    why: list[str] = []
    vals: dict = {}
    moved = sorted({s for s in ("left", "right") if "sensor_moved" in ((M.get(f"contact_time_ms.whole.{s}") or {})
                                                                          .get("caveats") or [])})
    if moved:
        why.append(f"a foot phone moved on the foot ({', '.join(moved)})")
        vals["sensor_moved"] = moved
    missing = [x for x in ("marker_missing_start", "marker_missing_end") if x in caveats]
    if missing:
        why.append("a jump marker is missing")
        vals["markers_missing"] = missing
    stops = _m(M, "stops_count.whole.both")
    if stops and stops["value"] >= c["low_confidence_stops"]:
        why.append(f"{stops['value']} stops")
        vals["stops"] = stops["value"]
    n_min = (relationship or {}).get("n_minutes")
    need = c["low_confidence_steady_min"]
    if n_min is not None and n_min < need:
        why.append(f"the longest unbroken steady stretch is {n_min} min")
        vals["longest_steady_min"] = n_min
    reason = ("; ".join(why).capitalize() + ". Soften any recommendation." if why
              else "No data-quality limits found.")
    return _flag("low_confidence", label, bool(why), reason, basis="ours", values=vals,
                 threshold={"stops_min": c["low_confidence_stops"], "steady_min_below": need})


def build_flags(metrics_list: list[dict], run: dict, windows: dict, caveats: list[str], relationship: dict | None,
                cfg: Config, load_history: dict | None = None) -> list[dict]:
    M = {m["id"]: m for m in metrics_list}
    c = cfg["flags"]
    return [hr_drift(M, windows, c), hard_session(run, c), high_weekly_load(run, load_history, c),
            contact_time_rose(M), asymmetry_high(M, c), asymmetry_grew(M),
            low_confidence(M, caveats, relationship, c)]
