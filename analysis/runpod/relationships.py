"""RQ2 relationship: lagged cross-correlation of contact time and heart rate within a run.

Lecture 4 (s.31 to 37; L604 to 610): cross-correlation is "one line of code", the work
is interpreting it; autocorrelated series inflate apparent correlation; correlation is
not causation and lagged (Granger-style) relations are predictive only.

Method (ours, settings in config [relationships]):
- one value per minute inside one steady segment at matched pace, after settle_min:
  median contact time (mean of the feet available) and mean heart rate;
- a linear trend removed from each (both drift upwards in a hard run, which alone would
  give a large spurious correlation);
- Pearson r at lags -max_lag..+max_lag minutes (positive lag: contact time follows HR);
- significance band 1.96 / sqrt(n_eff), with n_eff = n (1 - r1x r1y) / (1 + r1x r1y) from
  the lag-1 autocorrelations r1x, r1y (background knowledge, a standard large-sample
  approximation, not from a source read in this project);
- reported as exploratory; "not computed" when the segment is too short or no lag clears
  the band.

Written by Claude Code (AI), 2026-11-14.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Config


def _detrend(y: np.ndarray) -> np.ndarray:
    x = np.arange(len(y))
    return y - np.polyval(np.polyfit(x, y, 1), x)


def _r1(y: np.ndarray) -> float:
    return float(np.corrcoef(y[:-1], y[1:])[0, 1]) if len(y) > 2 else 0.0


def lagged_xcorr(x: np.ndarray, y: np.ndarray, max_lag: int) -> list[tuple[int, float, int]]:
    """(lag, r, n) for lags -max_lag..max_lag; positive lag pairs x[t] with y[t - lag] (x follows y)."""
    out = []
    for k in range(-max_lag, max_lag + 1):
        a, b = (x[k:], y[:len(y) - k]) if k >= 0 else (x[:k], y[-k:])
        out.append((k, float(np.corrcoef(a, b)[0, 1]) if len(a) > 2 else float("nan"), len(a)))
    return out


def contact_vs_hr(steps: dict[str, pd.DataFrame], hr: pd.DataFrame | None, seg: dict, cfg: Config) -> dict:
    c = cfg["relationships"]
    base = {"id": "xcorr.contact_time_vs_hr", "x": "contact_time_ms per min (median, feet averaged)",
            "y": "hr_bpm per min (mean)", "detrend": "linear", "max_lag_min": c["max_lag_min"]}
    if not steps:
        return base | {"status": "not_computed", "reason": "contact time needs a foot pod"}
    if hr is None or hr.empty:
        return base | {"status": "not_computed", "reason": "no heart-rate data"}
    win = seg.get("windows") or {}
    matched = [s for s in seg.get("segments", []) if s["id"] in win.get("matched_segments", [])]
    if not matched:
        return base | {"status": "not_computed", "reason": "no steady segment at matched pace"}
    settle = cfg["windows"]["settle_min"] * 60
    # One unbroken stretch is needed: per-minute series with a stop in the middle would put a
    # gap into the lags. Use the longest clean stretch (stops and the minutes after them removed).
    stretches = [(seg_["id"], p) for seg_ in matched for p in
                 (seg_.get("clean_settled") or [[seg_["t_start_s"] + settle, seg_["t_end_s"] - cfg["windows"]["edge_trim_s"]]])]
    sid, (a, b) = max(stretches, key=lambda x: x[1][1] - x[1][0])
    longest = next(s_ for s_ in matched if s_["id"] == sid)
    edges = np.arange(a, b - 59.999, 60.0)
    if len(edges) < c["min_minutes"]:
        return base | {"status": "not_computed", "segment": longest["id"], "n_minutes": int(len(edges)),
                       "reason": (f"longest unbroken steady stretch gives {len(edges)} usable minutes, "
                                  f"fewer than {c['min_minutes']}"
                                  f"{' (stops split the run)' if longest.get('stops_inside') else ''}")}
    per_foot = []
    for st in steps.values():
        v = st[st.valid]
        per_foot.append([v[(v.t_ic >= e) & (v.t_ic < e + 60)].contact_ms.median() for e in edges])
    ct = np.nanmean(np.array(per_foot, dtype=float), axis=0)
    hrm = np.array([hr[(hr.t_run_s >= e) & (hr.t_run_s < e + 60)].hr_bpm.mean() for e in edges])
    ok = np.isfinite(ct) & np.isfinite(hrm)
    ct, hrm = ct[ok], hrm[ok]
    if len(ct) < c["min_minutes"]:
        return base | {"status": "not_computed", "reason": "too many minutes without steps or HR"}
    x, y = _detrend(ct), _detrend(hrm)
    r1x, r1y = _r1(x), _r1(y)
    n = len(x)
    n_eff = max(3.0, n * (1 - r1x * r1y) / (1 + r1x * r1y))
    band = 1.96 / np.sqrt(n_eff)
    lags = lagged_xcorr(x, y, c["max_lag_min"])
    k, r, _ = max(lags, key=lambda z: abs(z[1]) if np.isfinite(z[1]) else -1)
    out = base | {"segment": longest["id"], "n_minutes": n, "n_effective": round(n_eff, 1),
                  "lag1_autocorr": [round(r1x, 2), round(r1y, 2)], "band_95": round(band, 2),
                  "lags_min": [z[0] for z in lags], "r": [round(z[1], 2) for z in lags],
                  "caveats": ["autocorrelated_series", "exploratory_small_n"]}
    if abs(r) < band:
        return out | {"status": "not_computed", "peak_lag_min": k, "peak_r": round(r, 2),
                      "reason": "no lag clears the 95% band; no detectable relation in this run"}
    direction = ("contact time changes after heart rate" if k > 0 else
                 "contact time changes before heart rate" if k < 0 else "they change together")
    return out | {"status": "caveat", "peak_lag_min": k, "peak_r": round(r, 2),
                  "interpretation": (f"After removing each trend, per-minute contact time and heart rate are most "
                                     f"correlated at a lag of {k} min (r = {r:.2f}): {direction}. "
                                     f"Association within one run only, not a cause.")}
