"""Data-quality checks per stream (feeds RQ5 and the `quality` section of the output).

Checks report; they never change the data. Lecture 4: veracity and the debugging-
data example (s.20, s.22; L330 to 376); explain any cleaning, never drop outliers
for convenience (L870 to 882).

- rate: measured rate vs nominal; interval median, p1, p99, max, jitter
- gaps: intervals longer than gap_factor x median interval (HR: longer than hr_gap_s);
  samples lost inside gaps = sum(round(gap / median interval) - 1)
- order: non-increasing timestamps (duplicates or steps back)
- clipping: samples within a fraction of a known full scale, and plateaus (runs of
  equal samples at a channel's extreme), which catch clipping when the range is unknown
- flat-lines: every channel unchanged for at least flatline_min_s
- HR: values outside hr_min_bpm..hr_max_bpm; missing values

Written by Claude Code (AI), 2026-11-13. See docs/ai-use.md.
"""

from __future__ import annotations

import numpy as np

from .config import Config
from .streams import Stream


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Start and end (exclusive) indices of each run of True values."""
    if not mask.any():
        return []
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def _plateau_samples(x: np.ndarray, min_len: int, min_abs: float) -> int:
    """Samples in runs of >= min_len equal values at the channel's max or min (if |extreme| >= min_abs)."""
    if len(x) < min_len:
        return 0
    total = 0
    for extreme in (np.nanmax(x), np.nanmin(x)):
        if abs(extreme) < min_abs:
            continue
        for a, b in _runs(x == extreme):
            if b - a >= min_len:
                total += b - a
    return total


def check_stream(s: Stream, config: Config) -> dict:
    q = config["quality"]
    df = s.data
    n = len(df)
    out: dict = {"stream": s.name, "samples": n, "caveats": []}
    if n < 2:
        out.update(status="not_valid", caveats=["stream_empty"])
        return out

    t = df["t_s"].to_numpy(dtype=float)
    dt = np.diff(t)
    duration = float(t[-1] - t[0])
    out["t_first_s"] = round(float(t[0]), 3)
    out["t_last_s"] = round(float(t[-1]), 3)
    out["duration_s"] = round(duration, 3)

    # ---- order
    non_increasing = int((dt <= 0).sum())
    out["non_increasing_timestamps"] = non_increasing
    pos = dt[dt > 0]

    # ---- rate and intervals
    med = float(np.median(pos)) if len(pos) else float("nan")
    measured = (n - 1) / duration if duration > 0 else float("nan")
    out["nominal_hz"] = s.nominal_hz
    out["measured_hz"] = round(measured, 3)
    out["interval_ms"] = {
        "median": round(med * 1000, 3),
        "p1": round(float(np.percentile(pos, 1)) * 1000, 3),
        "p99": round(float(np.percentile(pos, 99)) * 1000, 3),
        "max": round(float(pos.max()) * 1000, 3),
        "std": round(float(np.std(pos)) * 1000, 3),
    }
    if s.nominal_hz:
        err = (measured - s.nominal_hz) / s.nominal_hz * 100
        out["rate_error_pct"] = round(err, 2)
        if abs(err) > q["rate_tolerance_pct"]:
            out["caveats"].append("rate_off_nominal")

    # ---- gaps and samples lost
    gap_limit = q["hr_gap_s"] if s.kind == "hr" else q["gap_factor"] * med
    gaps = pos[pos > gap_limit]
    lost = int(np.sum(np.round(gaps / med) - 1)) if len(gaps) else 0
    out["gaps"] = {"threshold_s": round(float(gap_limit), 4), "count": int(len(gaps)),
                   "total_s": round(float(np.sum(gaps - med)), 3) if len(gaps) else 0.0,
                   "longest_s": round(float(gaps.max()), 3) if len(gaps) else 0.0}
    out["samples_lost"] = lost
    out["samples_kept_pct"] = round(100 * n / (n + lost), 3)
    if len(gaps):
        out["caveats"].append("gaps_present")

    cols = s.value_columns
    vals = df[cols].to_numpy(dtype=float)
    out["missing_values"] = int(np.isnan(vals).sum())

    if s.kind == "imu":
        # ---- clipping
        clip: dict = {}
        frac = q["clip_fraction_of_full_scale"]
        for group, prefix in (("acc", "a"), ("gyro", "g")):
            gcols = [c for c in ("x", "y", "z") if f"{prefix}{c}" in df.columns]
            if not gcols:
                continue
            arr = df[[f"{prefix}{c}" for c in gcols]].to_numpy(dtype=float)
            floor = q["plateau_min_abs_acc_ms2"] if group == "acc" else q["plateau_min_abs_gyro_rads"]
            entry = {"plateau_samples": int(sum(_plateau_samples(arr[:, i], q["plateau_min_samples"], floor)
                                               for i in range(arr.shape[1]))),
                     "peak_abs": round(float(np.nanmax(np.abs(arr))), 3)}
            fs = s.full_scale.get(group)
            if fs:
                entry["full_scale"] = round(fs, 3)
                entry["near_full_scale_samples"] = int((np.abs(arr) >= frac * fs).any(axis=1).sum())
            clip[group] = entry
        out["clipping"] = clip
        if any(v.get("plateau_samples", 0) or v.get("near_full_scale_samples", 0) for v in clip.values()):
            out["caveats"].append("clipping_suspected")

        # ---- flat-lines (all channels unchanged)
        unchanged = np.all(np.diff(vals, axis=0) == 0, axis=1)
        flat_s = 0.0
        flat_n = 0
        for a, b in _runs(unchanged):
            span = float(t[b] - t[a])
            if span >= q["flatline_min_s"]:
                flat_s += span
                flat_n += 1
        out["flatline"] = {"count": flat_n, "total_s": round(flat_s, 3)}
        if flat_n:
            out["caveats"].append("flatline_present")

    if s.kind == "hr":
        hr = df["hr_bpm"].to_numpy(dtype=float)
        bad = (hr < q["hr_min_bpm"]) | (hr > q["hr_max_bpm"])
        out["out_of_range"] = int(bad.sum())
        out["hr_bpm"] = {"min": float(np.nanmin(hr)), "median": float(np.nanmedian(hr)),
                         "max": float(np.nanmax(hr))}
        if bad.any():
            out["caveats"].append("hr_out_of_range")

    # ---- reader-level checks (units)
    if s.checks:
        out["reader_checks"] = s.checks
        failed = [k for k, v in s.checks.items() if isinstance(v, bool) and not v]
        if failed:
            out["caveats"].append("units_check_failed")
            out["units_checks_failed"] = failed

    # ---- pod footer counters (pod-data-file.md section 8), when the decoder provides them
    if s.source == "pod":
        footer = s.meta.get("footer")
        out["pod_complete"] = s.meta.get("complete")
        if footer:
            out["pod_footer"] = footer
            lost_fw = sum(int(footer.get(k, 0)) for k in ("missed_ticks", "ring_overflows", "i2c_errors"))
            out["samples_lost_firmware"] = lost_fw

    out["status"] = "caveat" if out["caveats"] else "ok"
    return out
