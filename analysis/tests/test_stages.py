"""Stages 3 to 7 against synthetic runs with known answers. Written by Claude Code (AI), 2026-11-13."""

import numpy as np
import pytest

from runpod.cadence import cadence_series, running_mask
from runpod.findings import build_llm_input, unmatched_numbers
from runpod.metrics import compute_metrics
from runpod.pipeline import analyse_run
from runpod.segments import segment_run
from runpod.sync import synchronise
from conftest import (SESSION_NOTES, SESSION_PLAN, hr_stream, imu_stream, session_hr, synthetic_motion)

T_END = 1770.0


def _phone_session():
    t = np.arange(0, T_END, 0.01)
    z = synthetic_motion(t, SESSION_PLAN, start_jumps=6.0, end_jumps=1753.0)
    phone = imu_stream("phone_imu", t, z, source="sensor_logger", position="thigh pocket", clock="phone",
                       role="movement_fallback", hz=100)
    th = np.arange(0.5, T_END, 1.0)
    return phone, hr_stream(th, session_hr(th))


def test_sync_finds_markers_offset_and_drift():
    """Pod clock starts 3 s late and runs 200 ppm fast; both markers present."""
    t_true = np.arange(0, 120, 0.002)
    plan = [(0, 6, "still", 0), (8, 100, "run", 1.45), (100, 120, "still", 0)]
    z = synthetic_motion(t_true, plan, start_jumps=6.0, end_jumps=110.0, seed=1)
    t_pod = (t_true - 3.0) * (1 + 200e-6)
    pod = imu_stream("pod_left", t_pod, z, source="pod", position="left shoe", clock="pod:pod2",
                     role="movement_primary", hz=500)
    t_ph = np.arange(0, 120, 0.01)
    phone = imu_stream("phone_imu", t_ph, synthetic_motion(t_ph, plan, start_jumps=6.0, end_jumps=110.0, seed=2),
                       source="sensor_logger", position="thigh pocket", clock="phone", role="marker_only", hz=100)
    sync = synchronise([pod, phone], _cfg())
    assert sync["reference_stream"] == "pod_left"
    assert sync["clocks"]["phone"]["drift_ppm"] == pytest.approx(-200, abs=30)   # phone slow vs the fast pod clock
    mk = sync["markers"]
    for where in ("start", "end"):
        a = mk["pod_left"][where]["jumps_t_run_s"]
        b = mk["phone_imu"][where]["jumps_t_run_s"]
        assert np.allclose(a, b, atol=0.015)
    assert mk["pod_left"]["start"]["jumps_t_run_s"][0] == 0.0


def test_sync_missing_end_marker_is_reported():
    phone, hr = _phone_session()
    phone.data["az"] = synthetic_motion(phone.data.t_s.to_numpy(), SESSION_PLAN, start_jumps=6.0, end_jumps=None)
    sync = synchronise([phone, hr], _cfg())
    assert "marker_missing_end" in sync["caveats"] and sync["duration_marker_to_marker_min"] is None
    assert sync["markers"]["phone_imu"]["start"]["jumps_t_s"] == pytest.approx([6.0, 6.5, 7.0], abs=0.02)


def test_two_flights_are_not_a_marker():
    """Three impacts after a quiet spell but only two flight phases (e.g. a step down then two hops)."""
    from conftest import add_jumps
    t = np.arange(0, 120, 0.01)
    plan = [(0, 6, "still", 0), (8, 100, "run", 2.9), (100, 120, "still", 0)]
    z = synthetic_motion(t, plan, start_jumps=6.0, end_jumps=None)
    add_jumps(t, z, 110.0, 3, flight_before_first=False)
    phone = imu_stream("phone_imu", t, z, source="sensor_logger", position="thigh pocket", clock="phone",
                       role="movement_fallback", hz=100)
    sync = synchronise([phone], _cfg())
    assert sync["markers"]["phone_imu"]["start"] is not None
    assert sync["markers"]["phone_imu"]["end"] is None and "marker_missing_end" in sync["caveats"]


def test_strong_push_off_and_soft_last_landing_still_a_marker():
    """The real endings: push-off peak (60 m/s^2) before the first flight, last landing soft (34 m/s^2)."""
    t = np.arange(0, 120, 0.01)
    plan = [(0, 6, "still", 0), (8, 100, "run", 2.9), (100, 120, "still", 0)]
    z = synthetic_motion(t, plan, start_jumps=6.0, end_jumps=None)
    z += 50 * np.exp(-0.5 * ((t - 109.55) / 0.02) ** 2)          # push-off
    from conftest import add_jumps
    add_jumps(t, z, 110.0, 3, flight_before_first=True)
    z[(t > 110.9) & (t < 111.1)] -= 0                              # keep flights
    z -= 35 * np.exp(-0.5 * ((t - 111.0) / 0.02) ** 2)             # soften the last landing to about 34
    phone = imu_stream("phone_imu", t, z, source="sensor_logger", position="thigh pocket", clock="phone",
                       role="movement_fallback", hz=100)
    end = synchronise([phone], _cfg())["markers"]["phone_imu"]["end"]
    assert end is not None and end["jumps_t_s"] == pytest.approx([110.0, 110.5, 111.0], abs=0.02)


def test_cadence_and_running_mask():
    phone, _ = _phone_session()
    cfg = _cfg()
    synchronise([phone], cfg)
    cad = cadence_series(phone, cfg)
    run = cad[cad.running]
    rep = run[(run.t_run_s > 400) & (run.t_run_s < 850)]
    assert rep.cadence_spm.median() == pytest.approx(2.97 * 60, abs=0.5)
    walk = cad[(cad.t_run_s > -1) & (cad.t_run_s < 5)]
    assert not walk.running.any()


def test_segments_follow_schedule_and_data():
    phone, hr = _phone_session()
    cfg = _cfg()
    sync = synchronise([phone, hr], cfg)
    mask = running_mask(phone, cfg)
    cad = cadence_series(phone, cfg, mask)
    seg = segment_run(mask, cad, sync, SESSION_NOTES, cfg)
    by = {s["label"]: s for s in seg["segments"]}
    # true boundaries on the run clock (start jump at 6.0 s true time)
    assert by["rep 1"]["t_start_s"] == pytest.approx(315 - 6, abs=15)
    assert by["rep 1"]["t_end_s"] == pytest.approx(915 - 6, abs=5)       # snapped to the stop
    assert by["rep 2"]["t_start_s"] == pytest.approx(1055 - 6, abs=15)
    assert [s["kind"] for s in seg["segments"] if s["kind"] not in ("marker",)] == \
        ["warmup", "steady", "stop", "recovery", "steady"]
    w = seg["windows"]
    assert w["matched_by"] == "speed" and w["matched_value"] == 10.9
    assert w["early"]["segment_label"] == "rep 1" and w["late"]["segment_label"] == "rep 2"


def test_metrics_recover_known_hr_drift_and_findings_are_traceable():
    phone, hr = _phone_session()
    cfg = _cfg()
    sync = synchronise([phone, hr], cfg)
    mask = running_mask(phone, cfg)
    cad = cadence_series(phone, cfg, mask)
    seg = segment_run(mask, cad, sync, SESSION_NOTES, cfg)
    mets = compute_metrics(seg, cad, hr.data[["t_run_s", "hr_bpm"]], foot_mounted=False,
                           movement_desc="phone, thigh pocket", cfg=cfg)
    M = {m["id"]: m for m in mets}
    drift = [m for m in mets if m["id"].startswith("hr_drift_bpm_per_min.seg")]
    assert len(drift) == 2 and all(m["value"] == pytest.approx(0.5, abs=0.05) for m in drift)
    assert all(m["caveats"] == ["drift_measure_ours"] for m in drift)
    assert M["contact_time_ms.whole.both"]["status"] == "not_valid"
    assert M["cadence_spm.late_vs_early.both"]["value"] == pytest.approx(0.0, abs=0.5)

    from runpod.findings import build_findings
    findings = build_findings(mets, seg["windows"], seg["segments"], cfg)
    llm = build_llm_input({"date_local": "2026-11-13", "session": SESSION_NOTES}, seg["windows"], findings, mets,
                          ["phone_not_foot"], cfg)
    assert any("own way of measuring" in c for c in llm["caveats"])
    assert findings and unmatched_numbers(llm) == []
    for f in findings:                                     # findings never cite unusable metrics
        assert all(M[i]["status"] in ("ok", "caveat") for i in f["metric_ids"])
    llm["findings"][0]["text"] += " Peak 999 bpm."         # an invented number is caught
    assert unmatched_numbers(llm) == ["F1: 999"]


def _cfg():
    from runpod.config import load_config
    return load_config()
