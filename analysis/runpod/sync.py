"""Stage 3: find the three-jump markers and put every stream on one run clock.

Protocol (project log, 13 Nov): stand still for a few seconds, three jumps, at the
start and at the end of every run. A jump is a flight phase (near free fall) followed
by a landing peak; a marker is three consecutive jumps, right after a quiet spell
(config [sync]). Times reported are the landings.

Clocks: streams that share a clock (phone motion and Sensor Logger HR) need no
alignment between them; different clocks (each pod, the phone) are aligned at the
start marker, refined by cross-correlation (Lecture 4 s.31), and, when both markers
exist on both clocks, corrected for linear drift (reported in ppm).

Output time: t_run_s = seconds from the reference stream's first start jump
(analysis-output.md section 3). Reference: left pod, else right pod, else phone.

Written by Claude Code (AI), 2026-11-13.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import find_peaks

from .config import Config
from .streams import Stream


def accel_magnitude(s: Stream) -> np.ndarray:
    d = s.data
    return np.sqrt(d["ax"] ** 2 + d["ay"] ** 2 + d["az"] ** 2).to_numpy()


def _median_window_std(t: np.ndarray, x: np.ndarray, win: float = 2.0) -> float:
    edges = np.arange(t[0], t[-1], win)
    idx = np.searchsorted(t, edges)
    stds = [x[a:b].std() for a, b in zip(idx[:-1], idx[1:]) if b - a > 10]
    return float(np.median(stds)) if stds else float("nan")


def _flights(t: np.ndarray, m: np.ndarray, c: dict) -> list[tuple[float, float, float]]:
    """Flight phases as (start, end, min |a|): samples below flight_max_ms2, pieces less than
    flight_merge_s apart merged, at least flight_min_s of samples in total."""
    low = np.flatnonzero(m < c["flight_max_ms2"])
    if not len(low):
        return []
    dt = float(np.median(np.diff(t)))
    out, i0, n = [], low[0], 1
    for p, q in zip(low[:-1], low[1:]):
        if t[q] - t[p] > c["flight_merge_s"]:
            out.append((i0, p, n))
            i0, n = q, 0
        n += 1
    out.append((i0, low[-1], n))
    return [(float(t[a]), float(t[b]), float(m[a:b + 1].min())) for a, b, n in out if n * dt >= c["flight_min_s"]]


def find_marker(s: Stream, cfg: Config, where: str) -> dict | None:
    """Return the start or end marker of an IMU stream, or None.

    Jump = flight phase followed by a landing peak; marker = three consecutive jumps with
    landings spacing_min_s..spacing_max_s apart, after a quiet spell (config [sync])."""
    c = dict(cfg["sync"])
    if s.is_foot_mounted:
        # On the foot the airborne dip is short and shallower than free fall: the foot keeps
        # rotating in the air (22 Nov foot runs: dips of 20 to 50 ms, rarely below 3 m/s^2).
        c["flight_max_ms2"] = c.get("flight_max_ms2_foot", c["flight_max_ms2"])
        c["flight_min_s"] = c.get("flight_min_s_foot", c["flight_min_s"])
    t = s.data["t_s"].to_numpy()
    m = accel_magnitude(s)
    fs = 1 / np.median(np.diff(t))
    landing_min = c["landing_min_ms2_pod"] if s.source == "pod" else c["landing_min_ms2_phone"]
    quiet_limit = c["quiet_ratio"] * _median_window_std(t, m)
    half = t[0] + (t[-1] - t[0]) / 2          # start and end searches never overlap
    if where == "start":
        lo, hi = t[0], min(half, t[0] + c["search_s"])
    else:
        lo, hi = max(half, t[-1] - c["search_s"]), t[-1]
    w = (t >= lo) & (t <= hi)
    if w.sum() < fs:
        return None
    tw, mw = t[w], m[w]
    jumps = []
    for f0, f1, fmin in _flights(tw, mw, c):
        lw = (tw > f1) & (tw <= f1 + c["landing_search_s"])
        if not lw.any():
            continue
        k = np.flatnonzero(lw)[np.argmax(mw[lw])]
        if mw[k] >= landing_min:
            jumps.append({"flight": (f0, f1, fmin), "t": float(tw[k]), "peak": float(mw[k])})
    candidates = []
    for i in range(len(jumps) - 2):
        j = jumps[i:i + 3]
        gaps = (j[1]["t"] - j[0]["t"], j[2]["t"] - j[1]["t"])
        if not all(c["spacing_min_s"] <= g <= c["spacing_max_s"] for g in gaps):
            continue
        q_end = j[0]["flight"][0] - c["quiet_gap_s"]
        q = (t >= q_end - c["quiet_s"]) & (t < q_end)
        if q.sum() < 0.5 * c["quiet_s"] * fs:
            continue
        quiet_std = float(m[q].std())
        if quiet_std >= quiet_limit:
            continue
        candidates.append({
            "jumps_t_s": [round(x["t"], 3) for x in j],
            "peaks_ms2": [round(x["peak"], 1) for x in j],
            "spacing_s": [round(g, 3) for g in gaps],
            "flight_s": [round(x["flight"][1] - x["flight"][0] + 1 / fs, 2) for x in j],
            "flight_min_ms2": [round(x["flight"][2], 1) for x in j],
            "quiet_std_ms2": round(quiet_std, 2),
            "quiet_limit_ms2": round(quiet_limit, 2),
            "score": round(min(1.0, 1 - quiet_std / quiet_limit), 2),
        })
    if not candidates:
        return None
    return candidates[0] if where == "start" else candidates[-1]


def _xcorr_refine(ref: Stream, other: Stream, t_ref: float, t_other: float, cfg: Config) -> tuple[float, float]:
    """Refine the time of `other`'s marker by cross-correlating |a| envelopes at 100 Hz.
    Returns (refined t_other, r)."""
    lag_max = cfg["sync"]["xcorr_max_lag_s"]
    grid = np.arange(-1.5, 3.0, 0.01)
    def env(s, t0):
        t = s.data["t_s"].to_numpy()
        x = np.interp(t0 + grid, t, accel_magnitude(s))
        return (x - x.mean()) / (x.std() + 1e-9)
    a = env(ref, t_ref)
    best_r, best_lag = -1.0, 0.0
    for lag in np.arange(-lag_max, lag_max + 1e-9, 0.01):
        b = env(other, t_other + lag)
        r = float(np.mean(a * b))
        if r > best_r:
            best_r, best_lag = r, float(lag)
    return t_other + best_lag, best_r


def synchronise(streams: list[Stream], cfg: Config) -> dict:
    """Find markers, add `t_run_s` to every stream, return the `sync` section."""
    imu = [s for s in streams if s.kind == "imu"]
    if not imu:
        for s in streams:
            s.data["t_run_s"] = s.data["t_s"]
        return {"status": "not_computed", "reason": "no IMU stream to carry the jump marker"}

    def pick_ref():
        for name in ("pod_left", "pod_right"):
            for s in imu:
                if s.name == name:
                    return s
        return imu[0]
    ref = pick_ref()

    clocks: dict[str, list[Stream]] = {}
    for s in streams:
        clocks.setdefault(s.clock, []).append(s)

    caveats: list[str] = []
    markers: dict[str, dict] = {}
    for s in imu:
        markers[s.name] = {"start": find_marker(s, cfg, "start"), "end": find_marker(s, cfg, "end")}

    # Marker transfer: a phone that missed a set of jumps that another phone found gets it from
    # there: the other phone's landing time, moved across by wall-clock time, then refined by
    # cross-correlating the |a| envelopes (as for offsets below). Needs both UTC start times.
    # 24 Nov: the foot rule missed the right foot's start jumps and the left foot's end jumps.
    for s in imu:
        for where in ("start", "end"):
            if markers[s.name][where] is not None or not s.t0_utc_ns:
                continue
            donors = [o for o in imu if o is not s and markers[o.name][where] and o.t0_utc_ns]
            best = None
            for o in donors:
                t_o = markers[o.name][where]["jumps_t_s"][0]
                guess = t_o + (o.t0_utc_ns - s.t0_utc_ns) / 1e9
                t_s, r = _xcorr_refine(o, s, t_o, guess, cfg)
                if r >= cfg["sync"]["xcorr_min_r"] and (best is None or r > best[1]):
                    best = (t_s, r, o.name, t_o)
            if best:
                t_s, r, donor, t_o = best
                shift = t_s - markers[donor][where]["jumps_t_s"][0]
                markers[s.name][where] = {
                    "jumps_t_s": [round(x + shift, 3) for x in markers[donor][where]["jumps_t_s"]],
                    "transferred_from": donor, "xcorr_r": round(r, 2)}
                caveats.append("marker_transferred")

    ref_m = markers[ref.name]
    ref_start = ref_m["start"]["jumps_t_s"][0] if ref_m["start"] else None
    zero = ref_start if ref_start is not None else float(ref.data["t_s"].iloc[0])
    if ref_start is None:
        caveats.append("marker_missing_start")
    if ref_m["end"] is None:
        caveats.append("marker_missing_end")

    clock_maps: dict[str, dict] = {}
    for clock, members in clocks.items():
        carrier = next((s for s in members if s.kind == "imu"), None)
        if clock == ref.clock:
            clock_maps[clock] = {"scale": 1.0, "offset_s": -zero, "method": "reference",
                                 "drift_ppm": 0.0, "xcorr_r": None}
            continue
        mk = markers.get(carrier.name) if carrier else None
        if not (mk and mk["start"] and ref_start is not None):
            # fall back to wall-clock time if both clocks have one
            t_ref0 = ref.t0_utc_ns
            t_s0 = members[0].t0_utc_ns
            if t_ref0 and t_s0:
                off = (t_s0 - t_ref0) / 1e9
                clock_maps[clock] = {"scale": 1.0, "offset_s": off - zero, "method": "utc",
                                     "drift_ppm": None, "xcorr_r": None}
                caveats.append("aligned_by_utc")
            else:
                clock_maps[clock] = {"scale": 1.0, "offset_s": None, "method": "unaligned",
                                     "drift_ppm": None, "xcorr_r": None}
                caveats.append("stream_unaligned")
            continue
        s_start, r = _xcorr_refine(ref, carrier, ref_start, mk["start"]["jumps_t_s"][0], cfg)
        if r < cfg["sync"]["xcorr_min_r"]:
            s_start = mk["start"]["jumps_t_s"][0]
        scale, drift = 1.0, None
        if mk["end"] and ref_m["end"]:
            ref_end = ref_m["end"]["jumps_t_s"][0]
            s_end = mk["end"]["jumps_t_s"][0]
            scale = (ref_end - ref_start) / (s_end - s_start)
            drift = round((1 / scale - 1) * 1e6)      # ppm this clock runs fast (+) vs the reference
        else:
            caveats.append("drift_not_corrected")
        clock_maps[clock] = {"scale": scale, "offset_s": ref_start - s_start * scale - zero,
                             "method": "jump_marker+xcorr" if r >= cfg["sync"]["xcorr_min_r"] else "jump_marker",
                             "drift_ppm": drift, "xcorr_r": round(r, 2)}

    for s in streams:
        cm = clock_maps[s.clock]
        if cm["offset_s"] is None:
            s.data["t_run_s"] = np.nan
        else:
            s.data["t_run_s"] = s.data["t_s"] * cm["scale"] + cm["offset_s"]

    def to_run(s: Stream, mk: dict | None) -> dict | None:
        if not mk:
            return None
        cm = clock_maps[s.clock]
        out = dict(mk)
        if cm["offset_s"] is not None:
            out["jumps_t_run_s"] = [round(v * cm["scale"] + cm["offset_s"], 3) for v in mk["jumps_t_s"]]
        return out

    shared = sorted({s.name for s in streams if s.clock == ref.clock and s is not ref})
    if any(s.kind == "hr" for s in streams):
        caveats.append("hr_shared_clock")
    return {
        "status": "caveat" if caveats else "ok",
        "caveats": sorted(set(caveats)),
        "reference_stream": ref.name,
        "t_run_zero": "first jump of the reference start marker" if ref_start is not None
                      else "first sample of the reference stream",
        "markers": {name: {"start": to_run(next(s for s in imu if s.name == name), m["start"]),
                           "end": to_run(next(s for s in imu if s.name == name), m["end"])}
                    for name, m in markers.items()},
        "clocks": {k: {kk: (round(vv, 9) if isinstance(vv, float) and kk == "scale" else vv)
                       for kk, vv in v.items()} | {"streams": [s.name for s in clocks[k]]}
                   for k, v in clock_maps.items()},
        "shared_clock_with_reference": shared,
        "duration_marker_to_marker_min": (round((ref_m["end"]["jumps_t_s"][0] - ref_start) / 60, 1)
                                          if ref_m["end"] and ref_start is not None else None),
    }
