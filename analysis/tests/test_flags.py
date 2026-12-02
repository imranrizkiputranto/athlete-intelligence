"""Recommendation flags (CTI-8, pipeline 0.7.0): one test per flag on hand-made metrics, the
asymmetry-change CI, and the flags reaching the analysis JSON and llm_input."""

import json

import numpy as np
import pandas as pd

from runpod.findings import build_llm_input, numbers_in
from runpod.flags import build_flags
from runpod.metrics import _asymmetry_change_ci, metric
from runpod.pipeline import analyse_run
from conftest import make_sensor_logger_export

WIN = {"matched_by": "speed", "matched_value": 10.0, "matched_unit": "km/h",
       "early": {"t_start_s": 120.0, "t_end_s": 420.0, "description": "early"},
       "late": {"t_start_s": 1200.0, "t_end_s": 1500.0, "description": "late"}}


def flags_for(metrics, run=None, caveats=(), rel=None, cfg=None, history=None, windows=WIN):
    out = build_flags(metrics, run or {}, windows, list(caveats), rel, cfg, history)
    return {f["id"]: f for f in out}


def hr(e, l):
    return [metric("hr_mean_bpm.early.both", "HR early", e, "bpm", 300),
            metric("hr_mean_bpm.late.both", "HR late", l, "bpm", 300)]


def test_hr_drift_uses_the_1_025_ratio(cfg):
    f = flags_for(hr(150, 154), cfg=cfg)["hr_drift"]          # 154/150 = 1.027
    assert f["triggered"] is True and f["values"]["ratio_late_to_early"] == 1.027 and f["level"] == "low"
    assert flags_for(hr(150, 153), cfg=cfg)["hr_drift"]["triggered"] is False   # 1.02
    assert flags_for(hr(150, 170), cfg=cfg)["hr_drift"]["level"] == "moderate"  # 1.133
    assert flags_for(hr(150, 180), cfg=cfg)["hr_drift"]["level"] == "high"      # 1.2
    assert flags_for([], cfg=cfg)["hr_drift"]["triggered"] is None


def test_hard_session_at_rpe_7(cfg):
    assert flags_for([], {"rpe": 7}, cfg=cfg)["hard_session"]["triggered"] is True
    assert flags_for([], {"rpe": 6}, cfg=cfg)["hard_session"]["triggered"] is False
    assert flags_for([], {}, cfg=cfg)["hard_session"]["triggered"] is None


def test_high_weekly_load_against_median_of_previous_weeks(cfg):
    run = {"session_load_au": 300}
    wk = lambda this, prev: flags_for([], run, cfg=cfg, history={"this_week": this, "previous_weeks": prev})
    assert wk([], [900])["high_weekly_load"]["triggered"] is None                  # 1 week < 2
    f = wk([400, 350], [0, 900, 1000, 1200, 1100])["high_weekly_load"]             # last 4: median 1050
    assert f["values"]["median_previous_weeks_au"] == 1050.0 and f["values"]["weeks_used"] == 4
    assert f["values"]["week_so_far_au"] == 1050.0 and f["triggered"] is False     # equal is not above
    assert wk([400, 351], [900, 1000, 1200, 1100])["high_weekly_load"]["triggered"] is True
    assert wk([], [0, 0])["high_weekly_load"]["triggered"] is True                 # empty weeks count as 0
    assert flags_for([], run, cfg=cfg, history=[200, 250, 280])["high_weekly_load"]["triggered"] is None
    assert flags_for([], {}, cfg=cfg, history={"this_week": [], "previous_weeks": [1, 2]})[
        "high_weekly_load"]["triggered"] is None


def ct(side, v, lo, hi):
    return metric(f"contact_time_ms.late_vs_early.{side}", "CT change", v, "%", 400, ci=(lo, hi))


def test_contact_time_rose_needs_ci_above_zero(cfg):
    f = flags_for([ct("left", 1.1, 0.7, 2.2), ct("right", 0.5, -0.8, 1.5)], cfg=cfg)["contact_time_rose"]
    assert f["triggered"] is True and f["values"]["feet_rose"] == ["left"]
    f = flags_for([ct("left", 0.5, -0.8, 1.5), ct("right", 0.2, -0.3, 0.9)], cfg=cfg)["contact_time_rose"]
    assert f["triggered"] is False


def si(w, v):
    return metric(f"contact_time_asymmetry.{w}.both", "SI", v, "%", 800)


def test_asymmetry_high_at_15_percent_either_way(cfg):
    assert flags_for([si("early", -6.6), si("late", -6.9)], cfg=cfg)["asymmetry_high"]["triggered"] is False
    assert flags_for([si("early", 4.0), si("late", -15.2)], cfg=cfg)["asymmetry_high"]["triggered"] is True


def test_asymmetry_grew_needs_ci_above_zero(cfg):
    grew = metric("contact_time_asymmetry.late_vs_early.both", "SI change", 2.2, "%", None, ci=(0.4, 3.9))
    assert flags_for([grew], cfg=cfg)["asymmetry_grew"]["triggered"] is True
    flat = metric("contact_time_asymmetry.late_vs_early.both", "SI change", 0.3, "%", None, ci=(-0.9, 1.4))
    assert flags_for([flat], cfg=cfg)["asymmetry_grew"]["triggered"] is False


def test_low_confidence_from_slip_stops_and_short_stretch(cfg):
    moved = metric("contact_time_ms.whole.left", "CT", 290.0, "ms", 2000, caveats=["sensor_moved"])
    stops = metric("stops_count.whole.both", "stops", 5, "count", None)
    f = flags_for([moved, stops], cfg=cfg, rel={"n_minutes": 6})["low_confidence"]
    assert f["triggered"] is True and f["values"] == {"sensor_moved": ["left"], "stops": 5, "longest_steady_min": 6}
    clean = metric("stops_count.whole.both", "stops", 0, "count", None)
    assert flags_for([clean], cfg=cfg, rel={"n_minutes": 25})["low_confidence"]["triggered"] is False


def test_flag_reasons_use_only_numbers_in_the_flag(cfg):
    fl = build_flags(hr(150, 154) + [ct("left", 1.1, 0.7, 2.2), si("early", -6.6), si("late", -6.9)],
                     {"rpe": 7, "session_load_au": 300}, WIN, [], {"n_minutes": 20}, cfg,
                     {"this_week": [120], "previous_weeks": [200, 250, 280]})
    for f in fl:
        allowed = numbers_in({k: v for k, v in f.items() if k not in ("reason", "source", "label")})
        bad = [x for x in numbers_in(f["reason"]) if x not in allowed]
        assert not bad, (f["id"], bad)
    li = build_llm_input({}, {}, [], [], [], cfg, flags=fl)
    assert [f["id"] for f in li["flags"]] == [f["id"] for f in fl] and "source" not in li["flags"][0]


def test_asymmetry_change_ci_brackets_a_real_increase(cfg):
    """Right foot 300 ms throughout; left 300 ms early and 285 ms late: the asymmetry grows by about 5 points."""
    rng = np.random.default_rng(4)
    t = np.arange(0, 1600, 0.7)
    left = pd.DataFrame({"t_run_s": t, "contact_ms": np.where(t > 1000, 285, 300) + rng.normal(0, 4, len(t))})
    right = pd.DataFrame({"t_run_s": t, "contact_ms": 300 + rng.normal(0, 4, len(t))})
    lo, hi = _asymmetry_change_ci({"left": left, "right": right}, WIN["early"], WIN["late"], cfg, 60.0, 1.0)
    true = (300 - 285) / 292.5 * 100                     # 5.13 points
    assert 0 < lo and abs((lo + hi) / 2 - true) < 1


def test_flags_in_analysis_json_and_llm_input(tmp_path, cfg):
    exp = make_sensor_logger_export(tmp_path / "Threshold_Run_-2026-10-27_06-53-47")
    out = analyse_run(phone_export_dirs=[exp], run_notes={"rpe": 7}, config=cfg, load_history={"this_week": [100], "previous_weeks": [120, 140]})
    json.dumps(out)
    if out["metrics"]:
        ids = [f["id"] for f in out["flags"]]
        assert ids == ["hr_drift", "hard_session", "high_weekly_load", "contact_time_rose", "asymmetry_high",
                       "asymmetry_grew", "low_confidence"]
        assert {f["id"]: f["triggered"] for f in out["flags"]}["hard_session"] is True
        assert out["llm_input"]["flags"]
    else:
        assert out["flags"] == []


def test_asymmetry_figure_sign_and_time_base():
    """0.7.1: per-10 s symmetry index on the contact-time bins; right longer gives a positive value;
    a bin with only one foot is null."""
    from runpod.pipeline import build_figures
    t = np.arange(0, 60, 0.7)
    left = pd.DataFrame({"t_ic": t, "contact_ms": 300.0, "valid": True})
    right = pd.DataFrame({"t_ic": t, "contact_ms": 315.0, "valid": True})
    right = right[right.t_ic < 50]                                   # last 10 s bin: left only
    fig = build_figures(None, None, {"segments": []}, {}, {"left": left, "right": right})
    a = fig["contact_time_asymmetry_pct"]
    assert a["unit"] == "%" and a["t_s"] == fig["contact_time_ms_left"]["t_s"]
    assert a["values"][0] == round(15 / 307.5 * 100, 1) and a["values"][-1] is None
