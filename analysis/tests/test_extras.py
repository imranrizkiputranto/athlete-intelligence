"""Foot pitch angle (MSDI), contact time vs HR cross-correlation, across-run summary.

Written by Claude Code (AI), 2026-11-14.
"""

import json

import numpy as np
import pandas as pd
import pytest

from runpod.compare import summarise, write
from runpod.gait import msdi_pitch
from runpod.relationships import contact_vs_hr, lagged_xcorr


def test_msdi_recovers_angle_despite_gyro_bias():
    """Known pitch angle 20 sin(2 pi (t - tm)/T) deg, zero at each MinRot; a constant gyro
    bias of 0.05 rad/s (about 3 deg/s) is added and must be removed by the linear blend."""
    hz, T = 500, 0.7
    t = np.arange(0, 7, 1 / hz)
    theta = 20 * np.sin(2 * np.pi * t / T)
    rate = np.radians(np.gradient(theta, t)) + 0.05
    minrot = [int(round(k * T * hz)) for k in range(10)]
    est = msdi_pitch(t, rate, minrot)
    ic = int(round((4 * T - 0.1 * T) * hz))                    # 0.1 T before a MinRot
    assert est[ic] == pytest.approx(theta[ic], abs=0.5)
    assert np.isnan(est[-1])


def _seg(minutes):
    s = {"id": "seg01", "kind": "steady", "label": "steady run", "t_start_s": 0.0, "t_end_s": minutes * 60.0}
    return {"segments": [s], "windows": {"matched_segments": ["seg01"], "matched_by": "speed", "matched_value": 10.9}}


def _series(minutes, lag_min, seed=0):
    """HR per minute: trend + random walk; contact time follows HR by lag_min minutes."""
    rng = np.random.default_rng(seed)
    n = minutes + 10
    hr_min = 150 + 0.3 * np.arange(n) + np.cumsum(rng.normal(0, 1.0, n))
    ct_min = 220 + 0.2 * np.arange(n) + 1.5 * np.roll(hr_min - hr_min.mean(), lag_min) + rng.normal(0, 0.3, n)
    t_hr = np.arange(0, minutes * 60, 1.0)
    hr = pd.DataFrame({"t_run_s": t_hr, "hr_bpm": hr_min[(t_hr // 60).astype(int)]})
    t_ic = np.arange(0.2, minutes * 60, 0.714)
    steps = pd.DataFrame({"t_ic": t_ic, "contact_ms": ct_min[(t_ic // 60).astype(int)], "valid": True})
    return steps, hr


def test_xcorr_finds_planted_lag(cfg):
    steps, hr = _series(40, 2)
    rel = contact_vs_hr({"left": steps}, hr, _seg(40), cfg)
    assert rel["status"] == "caveat" and rel["peak_lag_min"] == 2 and rel["peak_r"] > rel["band_95"]
    assert "not a cause" in rel["interpretation"]


def test_xcorr_short_segment_not_computed(cfg):
    steps, hr = _series(15, 2)
    rel = contact_vs_hr({"left": steps}, hr, _seg(15), cfg)          # 15 - 2 settle - trim < 15 min
    assert rel["status"] == "not_computed" and "fewer than" in rel["reason"]


def test_xcorr_without_pods(cfg):
    assert contact_vs_hr({}, None, {}, cfg)["reason"] == "contact time needs a foot pod"


def test_lagged_xcorr_sign():
    x = np.sin(np.arange(50) / 3)
    y = np.roll(x, -2)                                                # x follows y by 2
    best = max(lagged_xcorr(x, y, 5), key=lambda z: z[1])
    assert best[0] == 2


def test_compare_table(tmp_path):
    for i, (rpe, ct) in enumerate([(6, 3.1), (4, 0.5)]):
        d = tmp_path / f"run{i}"
        d.mkdir()
        (d / f"run{i}.analysis.json").write_text(json.dumps({
            "run_id": f"run{i}", "run": {"date_local": f"2026-11-1{i}", "rpe": rpe, "duration_min": 40,
                                         "session_load_au": rpe * 40, "session": {"type": "steady"}},
            "stages": {"gait": "done"},
            "metrics": [{"id": "contact_time_ms.late_vs_early.left", "value": ct, "status": "caveat"}]}))
    df = summarise(tmp_path)
    assert list(df.session_load_au) == [240, 160] and list(df.contact_late_vs_early_left_pct) == [3.1, 0.5]
    csv, md = write(df, tmp_path / "out")
    assert csv.exists() and "Descriptive only" in md.read_text()
