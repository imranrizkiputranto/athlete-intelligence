"""Stage 7: rule-written findings and the `llm_input` block (analysis-output.md 4.10 and 5).

Every number in a finding's text is taken from a metric value, a CI bound, or the
`llm_input` context (run, windows, labels), so the RQ4 check can match every number
the LLM later uses. Signs are carried by words ("higher", "lower"), so a number may
appear as its absolute value. `numbers_in_llm_input()` is the check used in the tests.
"""

from __future__ import annotations

import re

CAVEAT_TEXT = {
    "phone_not_foot": "Contact time, asymmetry and foot-strike angle were not measured: movement data came from a phone in a pocket, not a foot pod.",
    "speed_from_run_notes": "Pace matching uses the treadmill speed the runner entered, not a measured speed.",
    "no_speed_matched_by_cadence": "No speed was recorded, so early and late were matched by cadence instead of speed.",
    "drift_measure_ours": ("Heart-rate drift means heart rate rising while speed stays the same; the bpm-per-minute "
                           "slope is this project's own way of measuring it. Drift often only starts after about "
                           "15 to 20 minutes, so a short rep can show little."),
    "hr_shared_clock": "Heart rate is timed by the phone's clock; Bluetooth delay is unknown.",
    "marker_missing_end": "No jump marker was found at the end of the run.",
    "marker_missing_start": "No jump marker was found at the start of the run.",
    "no_hr": "No heart-rate data was recorded for this run.",
    "boundary_from_notes": "Some segment boundaries come from the run notes because the data did not show a clear change.",
    "skewed_distribution": "Some values were skewed, so medians were used.",
    "gaps_present": "Some data is missing (gaps in the recording).",
    "single_run_exploratory": "This is one run, so changes describe this session only.",
    "ct_low_rate": ("Contact time comes from a phone on the foot sampling at about 100 Hz; the method was validated "
                    "at 500 Hz with a sensor fixed to the shoe, so compare changes within a run, not absolute values."),
    "sensor_moved": ("A foot phone shifted on the foot during the run (more than 10 degrees); the pipeline follows the "
                     "shift minute by minute, but contact-time changes of a few percent may partly reflect it."),
    "ct_known_bias": "Contact time from the pod method reads about 15 ms shorter than a force plate in the validation study; changes between windows at the same speed are less affected than absolute values.",
    "no_independent_reference": "Contact time has not been checked against an independent reference for this runner.",
    "outside_validated_speed": "The matched speed is outside the 10 to 20 km/h range the contact-time method was validated for.",
    "single_pod": "Only one foot pod was worn, so left vs right asymmetry was not measured.",
    "msdi_method": "Foot angles use a simpler method that assumes the foot is flat mid-stance; it read about 4 degrees high at landing in its validation and is less reliable for forefoot strikers.",
}

_NUM = re.compile(r"-?\d+(?:\.\d+)?")


def _f(v):
    return f"{v:g}" if isinstance(v, float) else str(v)


def _get(metrics: dict, mid: str):
    m = metrics.get(mid)
    return m if m and m["status"] in ("ok", "caveat") and m["value"] is not None else None


def _confidence(m: dict) -> str:
    ci = m.get("ci95")
    excl = ci is not None and None not in ci and (ci[0] > 0 or ci[1] < 0)
    if excl and m["status"] == "ok":
        return "high"
    if excl:
        return "moderate"
    return "low"


def build_findings(metrics_list: list[dict], windows: dict, segments: list[dict], cfg) -> list[dict]:
    M = {m["id"]: m for m in metrics_list}
    out: list[dict] = []
    seg_label = {s["id"]: s["label"] for s in segments}

    def add(text, ids, kind, conf_metric):
        out.append({"id": f"F{len(out) + 1}", "text": text, "metric_ids": ids, "kind": kind,
                    "confidence": _confidence(conf_metric)})

    if windows:
        pace = (f"the same treadmill speed ({_f(windows['matched_value'])} km/h)" if windows["matched_by"] == "speed"
                else f"a similar cadence (about {_f(round(windows['matched_value'], 1))} steps/min)")
        d, e, l = _get(M, "hr_mean_bpm.late_vs_early.both"), _get(M, "hr_mean_bpm.early.both"), _get(M, "hr_mean_bpm.late.both")
        if d and e and l:
            if abs(d["value"]) < 1:
                text = (f"Heart rate was about the same in the late window as in the early window, at {pace}: "
                        f"{_f(l['value'])} vs {_f(e['value'])} bpm (difference {_f(d['value'])} bpm).")
            else:
                word = "higher" if d["value"] > 0 else "lower"
                text = (f"Heart rate was {_f(abs(d['value']))} bpm {word} in the late window than in the early "
                        f"window, at {pace}: {_f(l['value'])} vs {_f(e['value'])} bpm.")
            add(text,
                [d["id"], e["id"], l["id"]], "hr", d)
        d = _get(M, "hr_mean_bpm.last_vs_first_steady.both")
        e, l = _get(M, "hr_mean_bpm.first_steady.both"), _get(M, "hr_mean_bpm.last_steady.both")
        if d and e and l:
            word = "higher" if d["value"] > 0 else "lower" if d["value"] < 0 else "different"
            first_lbl = seg_label[windows["matched_segments"][0]]
            last_lbl = seg_label[windows["matched_segments"][-1]]
            add(f"Average heart rate in {last_lbl} was {_f(abs(d['value']))} bpm {word} than in {first_lbl}, "
                f"leaving out the first {_f(cfg['windows']['settle_min'])} min of each: "
                f"{_f(l['value'])} vs {_f(e['value'])} bpm.",
                [d["id"], e["id"], l["id"]], "hr", d)
    for side in ("left", "right"):
        d = _get(M, f"contact_time_ms.late_vs_early.{side}")
        e, l = _get(M, f"contact_time_ms.early.{side}"), _get(M, f"contact_time_ms.late.{side}")
        if d and e and l:
            if abs(d["value"]) < 0.1:
                text = (f"Ground contact time ({side} foot) was about the same in the late window as in the early "
                        f"window: {_f(l['value'])} vs {_f(e['value'])} ms.")
            else:
                word = "longer" if d["value"] > 0 else "shorter"
                text = (f"Ground contact time ({side} foot) was {_f(abs(d['value']))}% {word} in the late window "
                        f"than in the early window: {_f(l['value'])} vs {_f(e['value'])} ms.")
            add(text, [d["id"], e["id"], l["id"]], "contact", d)
    a = _get(M, "contact_time_asymmetry.late_vs_early.both")
    ae, al = _get(M, "contact_time_asymmetry.early.both"), _get(M, "contact_time_asymmetry.late.both")
    if a and ae and al:
        word = "larger" if a["value"] > 0 else "smaller" if a["value"] < 0 else "unchanged"
        add(f"Left vs right contact-time asymmetry was {_f(abs(a['value']))} percentage points {word} late than early "
            f"({_f(al['value'])}% vs {_f(ae['value'])}%).", [a["id"], ae["id"], al["id"]], "asymmetry", a)
    for m in metrics_list:
        if m["id"].startswith("hr_drift_bpm_per_min.seg") and m["value"] is not None:
            word = "rose" if m["value"] > 0 else "fell"
            add(f"Within {seg_label.get(m['segment'], m['segment'])}, heart rate {word} by about "
                f"{_f(abs(m['value']))} bpm per minute after the first {_f(cfg['windows']['settle_min'])} min "
                f"(from about {_f(m['hr_start_bpm'])} to {_f(m['hr_end_bpm'])} bpm).",
                [m["id"]], "hr_drift", m)
    if windows:
        d, e, l = (_get(M, "cadence_spm.late_vs_early.both"), _get(M, "cadence_spm.early.both"),
                   _get(M, "cadence_spm.late.both"))
        if d and e and l:
            if abs(d["value"]) < 0.1:
                text = (f"Cadence was about the same in the late window as in the early window: "
                        f"{_f(l['value'])} vs {_f(e['value'])} steps/min.")
            else:
                word = "higher" if d["value"] > 0 else "lower"
                text = (f"Cadence was {_f(abs(d['value']))}% {word} in the late window than in the early window: "
                        f"{_f(l['value'])} vs {_f(e['value'])} steps/min.")
            add(text,
                [d["id"], e["id"], l["id"]], "cadence", d)
    order = {"contact": 0, "asymmetry": 1, "hr": 2, "hr_drift": 3, "cadence": 4}
    out.sort(key=lambda f: (order.get(f["kind"], 9), int(f["id"][1:])))
    out = out[: cfg["findings"]["max_findings"]]
    for i, f in enumerate(out, 1):
        f["id"] = f"F{i}"
    return out


HEADLINE = ("cadence_spm.whole.both", "hr_mean_bpm.whole.both", "hr_drift_bpm_per_min.steady.both",
            "running_min.whole.both", "contact_time_ms.whole.left", "contact_time_ms.whole.right")


FLAG_KEYS = ("id", "label", "triggered", "reason", "values", "threshold", "basis", "level")


def build_llm_input(run: dict, windows: dict, findings: list[dict], metrics_list: list[dict],
                    caveat_codes: list[str], cfg, flags: list[dict] | None = None) -> dict:
    ids = {i for f in findings for i in f["metric_ids"]} | set(HEADLINE)
    mets = [{k: v for k, v in m.items() if k not in ("method",)} for m in metrics_list
            if m["id"] in ids and m["status"] in ("ok", "caveat")]
    not_avail = [m["id"].split(".")[0] for m in metrics_list if m["status"] == "not_valid"]
    return {
        "run": {k: run.get(k) for k in ("date_local", "duration_min", "rpe", "session_load_au")}
               | {"session": (run.get("session") or {}).get("type"), "surface": (run.get("session") or {}).get("surface")},
        "windows": ({"matched_by": windows["matched_by"], "matched_value": round(windows["matched_value"], 1),
                     "matched_unit": windows["matched_unit"], "early": windows["early"]["description"],
                     "late": windows["late"]["description"], "settle_min": cfg["windows"]["settle_min"],
                     "window_min": cfg["windows"]["window_min"]} if windows else None),
        "findings": findings,
        "metrics": mets,
        # run-level caveats, then those carried by the metrics the LLM sees (text, not just codes)
        "caveats": [CAVEAT_TEXT[c] for c in dict.fromkeys(list(caveat_codes) + [c for m in mets for c in m.get("caveats") or []])
                    if c in CAVEAT_TEXT],
        "not_available": not_avail,
        # recommendation flags (0.7.0): decided by the Pipeline, not by the LLM
        "flags": [{k: f[k] for k in FLAG_KEYS if k in f} for f in (flags or [])],
        "rules": ("Only state numbers that appear above, with their units. Keep every number exactly as given. "
                  "Do not infer causes. Say when something was not measured. "
                  "Base any recommendation only on the flags: do not add, remove or re-decide a flag; "
                  "a flag with triggered null was not evaluated."),
    }


def numbers_in(obj) -> set[float]:
    """Every number in a JSON-like object, including numbers inside strings, plus absolute values."""
    found: set[float] = set()
    def walk(o):
        if isinstance(o, bool) or o is None:
            return
        if isinstance(o, (int, float)):
            found.add(round(float(o), 6))
        elif isinstance(o, str):
            for x in _NUM.findall(o):
                found.add(round(float(x), 6))
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v)
    walk(obj)
    return found | {abs(x) for x in found}


def unmatched_numbers(llm_input: dict) -> list[str]:
    """Numbers in finding texts that do not appear elsewhere in llm_input (should be empty)."""
    context = {k: v for k, v in llm_input.items() if k != "findings"}
    context["findings_meta"] = [{k: v for k, v in f.items() if k != "text"} for f in llm_input["findings"]]
    allowed = numbers_in(context)
    bad = []
    for f in llm_input["findings"]:
        for x in _NUM.findall(f["text"]):
            if round(abs(float(x)), 6) not in allowed:
                bad.append(f"{f['id']}: {x}")
    return bad
