"""Stage 6 (partial): metrics available from any movement source plus heart rate.

Cadence per segment and window; heart rate per segment and window; HR drift within
steady segments; early vs late and last-rep vs first-rep changes at matched pace.
Foot-only metrics (contact time, asymmetry, foot-strike angle) are emitted as
`not_valid` when no foot-mounted source exists, so the LLM can say they were not
measured. Metric objects follow analysis-output.md section 3.

Statistics (Lecture 4 s.17, s.32 to 35): per-second HR and per-window cadence are
autocorrelated, so 95% intervals come from a moving-block bootstrap (blocks of
block_s), not from treating samples as independent. Skew is checked per window; above
skew_limit the median is used instead of the mean, and the metric says so.

HR drift = least-squares slope of HR against time within a steady segment, after
settle_min. The idea (cardiovascular drift: HR rising while running speed stays
constant) is from Takayama and Aoyagi 2025, p.1; the slope in bpm/min is our own
measure of it, and drift often appears only after about 15 to 20 min (Ferri Marini
et al. 2022, p.7), hence the caveat `drift_measure_ours`.

Contact-time asymmetry = (right - left) / mean(left, right) x 100, the symmetry index of
Siebers et al. 2021, Eq. 1 (p.2). No "clinically significant" threshold is applied.
Ledger: docs/analysis-design.md section 9.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import skew

from .config import Config

ROUND = {"ms": 1, "%": 1, "bpm": 0, "bpm/min": 2, "steps/min": 1, "deg": 1, "r": 2, "ppm": 0, "min": 1,
         "count": 0, "AU": 0, "km/h": 1, "s": 1}


def _r(v, unit, change=False):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return None
    d = ROUND.get(unit, 2) + (1 if change and unit == "bpm" else 0)   # bpm changes to 0.1
    out = round(float(v), d)
    return int(out) if d == 0 else out


def metric(id_, label, value, unit, n, *, ci=None, status="ok", caveats=(), method="", **extra) -> dict:
    ch = any(x in id_ for x in ("_vs_",))
    m = {"id": id_, "label": label, "value": _r(value, unit, ch), "unit": unit, "n": int(n) if n is not None else None,
         "ci95": [_r(ci[0], unit, ch), _r(ci[1], unit, ch)] if ci is not None else None,
         "status": status if value is not None else ("not_computed" if status == "ok" else status),
         "caveats": sorted(set(caveats)), "method": method}
    m.update(extra)
    if m["value"] is None and m["status"] in ("ok", "caveat"):
        m["status"] = "not_computed"
    elif m["status"] == "ok" and m["caveats"]:
        m["status"] = "caveat"
    return m


# ---------------------------------------------------------------- bootstrap helpers
def _block_idx(n: int, L: int, reps: int, rng) -> np.ndarray:
    L = max(1, min(L, n))
    nb = int(np.ceil(n / L))
    starts = rng.integers(0, n - L + 1, size=(reps, nb))
    return (starts[:, :, None] + np.arange(L)).reshape(reps, -1)[:, :n]


def boot_stat(y: np.ndarray, L: int, cfg: Config, stat, rng) -> np.ndarray:
    idx = _block_idx(len(y), L, cfg["stats"]["bootstrap_n"], rng)
    return stat(y[idx], axis=1)


def boot_slope(t: np.ndarray, y: np.ndarray, L: int, cfg: Config, rng) -> np.ndarray:
    idx = _block_idx(len(y), L, cfg["stats"]["bootstrap_n"], rng)
    tt, yy = t[idx], y[idx]
    tc = tt - tt.mean(axis=1, keepdims=True)
    return (tc * (yy - yy.mean(axis=1, keepdims=True))).sum(1) / (tc ** 2).sum(1)


def _ci(samples: np.ndarray) -> tuple[float, float]:
    return float(np.percentile(samples, 2.5)), float(np.percentile(samples, 97.5))


# ---------------------------------------------------------------- series selection
def _window(df: pd.DataFrame, a: float, b: float, col: str, spans=None) -> tuple[np.ndarray, np.ndarray]:
    """Samples in [a, b], or in the union of `spans` when given (windows cut around stops)."""
    t = df.t_run_s.to_numpy()
    if spans:
        m = np.zeros(len(t), bool)
        for s0, s1 in spans:
            m |= (t >= s0) & (t <= s1)
    else:
        m = (t >= a) & (t <= b)
    w = df[m]
    return w.t_run_s.to_numpy(), w[col].to_numpy(dtype=float)


def _block_len(t: np.ndarray, block_s: float) -> int:
    return max(1, int(round(block_s / np.median(np.diff(t))))) if len(t) > 1 else 1


def compute_metrics(seg: dict, cad: pd.DataFrame, hr: pd.DataFrame | None, *, foot_mounted: bool,
                    movement_desc: str, cfg: Config, steps: dict[str, pd.DataFrame] | None = None) -> list[dict]:
    rng = np.random.default_rng(cfg["stats"]["seed"])
    block_s = cfg["stats"]["block_s"]
    skew_limit = cfg["stats"]["skew_limit"]
    settle = cfg["windows"]["settle_min"] * 60
    trim = cfg["windows"]["edge_trim_s"]
    run_cad = cad[cad.running]
    out: list[dict] = []
    if seg.get("status") == "not_computed":
        return out
    segs = seg["segments"]
    running = seg["running"]
    move_cav = [] if foot_mounted else ["phone_not_foot"]
    cad_method = (f"median of 20 s spectral cadence windows (5 s hop) while running; source: {movement_desc}")

    # ---- whole run
    stops_s = sum(b - a for a, b in running["stops"])
    run_min = (running["t_end_s"] - running["t_start_s"] - stops_s) / 60
    out.append(metric("running_min.whole.both", "Time spent running", run_min, "min", None,
                      method="start of running to end of running, minus stops"))
    out.append(metric("stops_count.whole.both", "Stops while running (at least 10 s)", len(running["stops"]),
                      "count", None, method="not-running spells inside the run of at least stop_min_s"))
    steady = [s for s in segs if s["kind"] == "steady"]
    out.append(metric("steady_running_min.whole.both", "Time in steady segments", sum(s["duration_min"] for s in steady),
                      "min", len(steady), method="sum of steady segments"))
    w = run_cad[(run_cad.t_run_s >= running["t_start_s"]) & (run_cad.t_run_s <= running["t_end_s"])]
    out.append(metric("cadence_spm.whole.both", "Cadence, whole run (median)", w.cadence_spm.median() if len(w) else None,
                      "steps/min", len(w), caveats=move_cav, method=cad_method))
    if hr is not None:
        run_spans = [[running["t_start_s"], running["t_end_s"]]]
        for a0, b0 in running["stops"]:                       # stops are not running
            run_spans = [p for x in run_spans for p in ([x] if b0 <= x[0] or a0 >= x[1] else
                         [q for q in ([x[0], a0], [b0, x[1]]) if q[1] > q[0]])]
        th, yh = _window(hr, 0, 0, "hr_bpm", spans=run_spans)
        out.append(metric("hr_mean_bpm.whole.both", "Mean heart rate while running", yh.mean() if len(yh) else None,
                          "bpm", len(yh), method="mean of strap samples while running (stops left out)"))
        out.append(metric("hr_max_bpm.whole.both", "Highest heart rate while running", yh.max() if len(yh) else None,
                          "bpm", len(yh), method="maximum strap sample while running"))

    # ---- per segment
    for s in segs:
        if s["kind"] in ("marker", "stop"):
            continue
        a, b = s["t_start_s"], s["t_end_s"]
        tc, yc = _window(run_cad, a, b, "cadence_spm")
        out.append(metric(f"cadence_spm.{s['id']}.both", f"Cadence, {s['label']} (median)",
                          np.median(yc) if len(yc) else None, "steps/min", len(yc), caveats=move_cav, method=cad_method))
        if hr is not None:
            th, yh = _window(hr, a, b, "hr_bpm", spans=s.get("clean"))
            out.append(metric(f"hr_mean_bpm.{s['id']}.both", f"Mean heart rate, {s['label']}",
                              yh.mean() if len(yh) else None, "bpm", len(yh),
                              method="mean of strap samples" + (" (stops left out)" if s.get("stops_inside") else "")))
            if s["kind"] == "steady":
                th2, yh2 = _window(hr, a + settle, b - trim, "hr_bpm", spans=s.get("clean_settled"))
                if len(yh2) >= 120:
                    slope = np.polyfit(th2, yh2, 1)[0] * 60
                    bs = boot_slope(th2, yh2, _block_len(th2, block_s), cfg, rng) * 60
                    out.append(metric(f"hr_drift_bpm_per_min.{s['id']}.both",
                                      f"Heart-rate drift within {s['label']}", slope, "bpm/min", len(yh2),
                                      ci=_ci(bs), caveats=["drift_measure_ours"],
                                      method=(f"least-squares slope of HR vs time after the first "
                                              f"{cfg['windows']['settle_min']:g} min, last {trim:g} s left out"
                                              f"{'; each stop left out, with 1 min plus the stop length after it (at most 2 min)' if s.get('stops_inside') else ''}"
                                              f"; moving-block bootstrap 95% CI ({block_s:g} s blocks)"),
                                      segment=s["id"], hr_start_bpm=_r(yh2[: 60].mean(), "bpm"),
                                      hr_end_bpm=_r(yh2[-60:].mean(), "bpm")))

    drifts = [m for m in out if m["id"].startswith("hr_drift_bpm_per_min.seg") and m["value"] is not None]
    if drifts:
        wts = np.array([m["n"] for m in drifts], float)
        val = float(np.sum(wts * np.array([m["value"] for m in drifts])) / wts.sum())
        out.append(metric("hr_drift_bpm_per_min.steady.both", "Heart-rate drift, steady segments (weighted mean)",
                          val, "bpm/min", int(wts.sum()), caveats=["drift_measure_ours"],
                          method="duration-weighted mean of the per-segment drift slopes",
                          segments=[m["segment"] for m in drifts]))

    # ---- early vs late at matched pace
    win = seg.get("windows") or {}
    if win:
        e, l = win["early"], win["late"]
        match_cav = ["speed_from_run_notes"] if win["matched_by"] == "speed" else ["no_speed_matched_by_cadence"]
        _diff_metrics(out, "cadence_spm", "Cadence", run_cad, "cadence_spm", e, l, "steps/min", True,
                      move_cav + match_cav, cfg, rng, block_s, skew_limit, cad_method)
        if hr is not None:
            _diff_metrics(out, "hr_mean_bpm", "Heart rate", hr, "hr_bpm", e, l, "bpm", False,
                          match_cav, cfg, rng, block_s, skew_limit, "strap samples")
        matched = [s for s in segs if s["id"] in win["matched_segments"]]
        if len(matched) >= 2 and hr is not None:
            f, la = matched[0], matched[-1]
            ef = {"t_start_s": f["t_start_s"] + settle, "t_end_s": f["t_end_s"] - trim, "segment_label": f["label"],
                  "intervals": f.get("clean_settled")}
            el = {"t_start_s": la["t_start_s"] + settle, "t_end_s": la["t_end_s"] - trim, "segment_label": la["label"],
                  "intervals": la.get("clean_settled")}
            _diff_metrics(out, "hr_mean_bpm", "Heart rate", hr, "hr_bpm", ef, el, "bpm", False, match_cav, cfg, rng,
                          block_s, skew_limit, "strap samples", scope="last_vs_first_steady",
                          names=("first_steady", "last_steady"))
            _diff_metrics(out, "cadence_spm", "Cadence", run_cad, "cadence_spm", ef, el, "steps/min", True,
                          move_cav + match_cav, cfg, rng, block_s, skew_limit, cad_method,
                          scope="last_vs_first_steady", names=("first_steady", "last_steady"))

    # ---- foot-only metrics (stage 5)
    if steps:
        compute_gait_metrics(out, seg, steps, cfg, rng)
        if len(steps) < 2:
            out.append(metric("contact_time_asymmetry.whole.both", "Left vs right contact-time asymmetry", None, "%",
                              None, status="not_valid", caveats=["single_pod"], method="needs both feet",
                              reason="only one foot pod in this run"))
    if not foot_mounted:
        for mid, label in (("contact_time_ms.whole.both", "Ground contact time"),
                           ("contact_time_asymmetry.whole.both", "Left vs right contact-time asymmetry"),
                           ("foot_strike_angle_deg.whole.both", "Foot-strike angle")):
            unit = {"contact_time_ms": "ms", "contact_time_asymmetry": "%", "foot_strike_angle_deg": "deg"}[mid.split(".")[0]]
            out.append(metric(mid, label, None, unit, None, status="not_valid", caveats=["phone_not_foot"],
                              method="needs a foot-mounted pod", reason=f"movement data is from {movement_desc}"))
    return out


def _diff_metrics(out, qty, name, df, col, e, l, unit, relative, cav, cfg, rng, block_s, skew_limit, src,
                  scope="late_vs_early", names=("early", "late"), side="both"):
    te, ye = _window(df, e["t_start_s"], e["t_end_s"], col, spans=e.get("intervals"))
    tl, yl = _window(df, l["t_start_s"], l["t_end_s"], col, spans=l.get("intervals"))
    if len(ye) < 10 or len(yl) < 10:
        out.append(metric(f"{qty}.{scope}.{side}", f"{name} change, {scope.replace('_', ' ')}", None,
                          "%" if relative else unit, None, caveats=cav + ["short_window"]))
        return
    sk = (float(skew(ye)), float(skew(yl)))
    use_median = max(abs(sk[0]), abs(sk[1])) > skew_limit
    stat = np.median if use_median else np.mean
    stat_name = "median" if use_median else "mean"
    extra_cav = ["skewed_distribution"] if use_median else []
    be = boot_stat(ye, _block_len(te, block_s), cfg, stat, rng)
    bl = boot_stat(yl, _block_len(tl, block_s), cfg, stat, rng)
    ve, vl = float(stat(ye)), float(stat(yl))
    for nm, v, n, w in ((names[0], ve, len(ye), e), (names[1], vl, len(yl), l)):
        out.append(metric(f"{qty}.{nm}.{side}", f"{name}, {nm.replace('_', ' ')} window ({w['segment_label']})", v, unit, n,
                          caveats=cav + extra_cav, method=f"{stat_name} of {src}",
                          window=[w["t_start_s"], w["t_end_s"]]))
    if relative:
        val, ci = (vl - ve) / ve * 100, _ci((bl - be) / be * 100)
        u = "%"
    else:
        val, ci = vl - ve, _ci(bl - be)
        u = unit
    out.append(metric(f"{qty}.{scope}.{side}", f"{name} change, {names[1].replace('_', ' ')} vs {names[0].replace('_', ' ')}",
                      val, u, len(ye) + len(yl), ci=ci, caveats=cav + extra_cav,
                      method=(f"{stat_name} {names[1]} minus {names[0]}{' as % of ' + names[0] if relative else ''}; "
                              f"moving-block bootstrap 95% CI ({block_s:g} s blocks)"),
                      skew=[round(sk[0], 2), round(sk[1], 2)]))


# ---------------------------------------------------------------- stage 5 metrics
GAIT_REF = ("Falbriard et al. 2018 (Front. Physiol. 9:610): IC = min pitch rate (k1), "
            "TC = first local max of vertical acceleration after the stance pitch-rate minimum (t5)")


def compute_gait_metrics(out: list[dict], seg: dict, steps: dict[str, pd.DataFrame], cfg: Config, rng) -> None:
    """Contact time, stride time and swing time per foot; early vs late; left vs right."""
    block_s, skew_limit = cfg["stats"]["block_s"], cfg["stats"]["skew_limit"]
    trim = cfg["windows"]["edge_trim_s"]
    lo, hi = cfg["gait"]["validated_speed_kmh"]
    win = seg.get("windows") or {}
    base_cav = ["ct_known_bias", "no_independent_reference"]
    if win.get("matched_by") == "speed" and not (lo <= win["matched_value"] <= hi):
        base_cav.append("outside_validated_speed")
    match_cav = (["speed_from_run_notes"] if win.get("matched_by") == "speed"
                 else ["no_speed_matched_by_cadence"] if win else [])
    low_rate = cfg["gait"].get("low_rate_below_hz", 0)
    any_low = False
    any_moved = False
    valid_steps: dict[str, pd.DataFrame] = {}
    for side, st in steps.items():
        v = st[st.valid].rename(columns={"t_ic": "t_run_s"})
        if v.empty:
            continue
        valid_steps[side] = v
        side_low = st.attrs.get("sample_hz", 500.0) < low_rate
        any_low = any_low or side_low
        side_cav = base_cav + (["ct_low_rate"] if side_low else [])
        if st.attrs.get("tilt_max_deg", 0) > cfg["gait"].get("moved_caveat_deg", 10.0):
            side_cav = side_cav + ["sensor_moved"]
            any_moved = True
        feat = st["tc_feature"].mode().iat[0] if "tc_feature" in st and len(st) else "t5"
        method = (f"median over valid steps; {GAIT_REF}; TC feature used: {feat}"
                  f"{'; sub-sample event times at ' + format(st.attrs['sample_hz'], '.0f') + ' Hz' if side_low else ''}")
        out.append(metric(f"contact_time_ms.whole.{side}", f"Ground contact time, whole run ({side} foot)",
                          v.contact_ms.median(), "ms", len(v), caveats=side_cav, method=method,
                          contact_t1_ms=_r(v.contact_t1_ms.median(), "ms")))
        out.append(metric(f"stride_time_ms.whole.{side}", f"Stride time, whole run ({side} foot)",
                          v.stride_ms.median(), "ms", int(v.stride_ms.notna().sum()), method=method))
        out.append(metric(f"swing_time_ms.whole.{side}", f"Swing time, whole run ({side} foot)",
                          v.swing_ms.median(), "ms", int(v.swing_ms.notna().sum()), caveats=["ct_known_bias"],
                          method=method))
        ang_cav = ["msdi_method"]
        lo20, hi20 = cfg["gait"]["angle_validated_speed_kmh"]
        if win.get("matched_by") == "speed" and not (lo20 <= win["matched_value"] <= hi20):
            ang_cav.append("outside_validated_speed")
        ang_method = ("median over valid steps; pitch angle by modified strap-down integration (MSDI), "
                      "Falbriard et al. 2020 (Front. Bioeng. Biotechnol. 8:65), sagittal-plane simplification")
        out.append(metric(f"foot_strike_angle_deg.whole.{side}", f"Foot-strike angle at initial contact ({side} foot)",
                          v.strike_deg.median() if v.strike_deg.notna().any() else None, "deg",
                          int(v.strike_deg.notna().sum()), caveats=ang_cav, method=ang_method))
        out.append(metric(f"preactivation_angle_deg.whole.{side}", f"Foot pitch just before landing ({side} foot)",
                          v.preact_deg.median() if v.preact_deg.notna().any() else None, "deg",
                          int(v.preact_deg.notna().sum()), caveats=ang_cav, method=ang_method))
        for s_ in seg["segments"]:
            if s_["kind"] in ("marker", "stop"):
                continue
            w = v[(v.t_run_s >= s_["t_start_s"]) & (v.t_run_s <= s_["t_end_s"] - trim)]
            out.append(metric(f"contact_time_ms.{s_['id']}.{side}", f"Ground contact time, {s_['label']} ({side} foot)",
                              w.contact_ms.median() if len(w) else None, "ms", len(w), caveats=side_cav, method=method))
        if win:
            e, l = win["early"], win["late"]
            _diff_metrics(out, "contact_time_ms", f"Ground contact time ({side} foot)", v, "contact_ms", e, l, "ms",
                          True, side_cav + match_cav, cfg, rng, block_s, skew_limit, "valid steps", side=side)

    if any_low:
        base_cav = base_cav + ["ct_low_rate"]
    if any_moved:
        base_cav = base_cav + ["sensor_moved"]
    if {"left", "right"} <= set(steps) and win:
        # left vs right: symmetry index, Siebers et al. 2021 Eq. 1 (p.2), per window
        for nm in ("early", "late"):
            L = next((m for m in out if m["id"] == f"contact_time_ms.{nm}.left"), None)
            Rm = next((m for m in out if m["id"] == f"contact_time_ms.{nm}.right"), None)
            if L and Rm and L["value"] and Rm["value"]:
                asym = (Rm["value"] - L["value"]) / ((Rm["value"] + L["value"]) / 2) * 100
                out.append(metric(f"contact_time_asymmetry.{nm}.both", f"Contact-time asymmetry, {nm} window",
                                  asym, "%", (L["n"] or 0) + (Rm["n"] or 0),
                                  caveats=base_cav + match_cav,
                                  method=("symmetry index (right - left) / mean(left, right) x 100 of the window values "
                                          "(Siebers et al. 2021, Eq. 1); no threshold applied")))
        ae = next((m for m in out if m["id"] == "contact_time_asymmetry.early.both"), None)
        al = next((m for m in out if m["id"] == "contact_time_asymmetry.late.both"), None)
        if ae and al:
            ci = _asymmetry_change_ci(valid_steps, win["early"], win["late"], cfg, block_s, skew_limit)
            out.append(metric("contact_time_asymmetry.late_vs_early.both", "Contact-time asymmetry change, late vs early",
                              abs(al["value"]) - abs(ae["value"]), "%", None, ci=ci,
                              caveats=base_cav + match_cav,
                              method=("|asymmetry late| - |asymmetry early|, percentage points; moving-block bootstrap "
                                      f"95% CI ({block_s:g} s blocks), each foot and window resampled separately"
                                      if ci else "|asymmetry late| - |asymmetry early|, percentage points; no CI "
                                      "(too few steps)")))


def _asymmetry_change_ci(valid: dict[str, pd.DataFrame], e: dict, l: dict, cfg: Config, block_s: float,
                         skew_limit: float) -> tuple[float, float] | None:
    """CI of |SI late| - |SI early|: bootstrap the window statistic of each foot in each window
    (the same mean or median as the window values), form the symmetry index per replicate.
    Own generator, so adding it leaves every other bootstrap result unchanged (0.7.0)."""
    if not {"left", "right"} <= set(valid):
        return None
    rng = np.random.default_rng(cfg["stats"]["seed"] + 1)
    reps = {}
    for side in ("left", "right"):
        v = valid[side]
        te, ye = _window(v, e["t_start_s"], e["t_end_s"], "contact_ms", spans=e.get("intervals"))
        tl, yl = _window(v, l["t_start_s"], l["t_end_s"], "contact_ms", spans=l.get("intervals"))
        if len(ye) < 10 or len(yl) < 10:
            return None
        stat = np.median if max(abs(float(skew(ye))), abs(float(skew(yl)))) > skew_limit else np.mean
        reps[side] = (boot_stat(ye, _block_len(te, block_s), cfg, stat, rng),
                      boot_stat(yl, _block_len(tl, block_s), cfg, stat, rng))
    si = lambda r, lft: (r - lft) / ((r + lft) / 2) * 100  # noqa: E731
    change = (np.abs(si(reps["right"][1], reps["left"][1])) - np.abs(si(reps["right"][0], reps["left"][0])))
    return _ci(change)

