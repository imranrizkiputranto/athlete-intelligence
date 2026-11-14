"""Stage 5 (gait events) against synthetic foot-pod data with known event times.

Signal shapes follow Falbriard et al. 2018 Fig. 2 (p.4) qualitatively; the tests check the
detection code against the times planted in that synthetic signal, not real-world accuracy.

Written by Claude Code (AI), 2026-11-14.
"""

import numpy as np
import pytest

from runpod.cadence import cadence_series, running_mask
from runpod.gait import detect_steps, find_static
from runpod.pipeline import analyse_run
from runpod.segments import segment_run
from runpod.streams import Stream
from runpod.sync import synchronise
from conftest import synthetic_foot_pod, write_pod_parquet

UNITS = {c: "m/s^2" for c in ("ax", "ay", "az")} | {c: "rad/s" for c in ("gx", "gy", "gz")}


def _steps(cfg, mount):
    df, truth, _ = synthetic_foot_pod(mount=mount)
    s = Stream(name="pod_left", kind="imu", data=df, units=UNITS, source="pod", device="pod2",
               position="left shoe, lace area", role="movement_primary", clock="pod:pod2", nominal_hz=500)
    sync = synchronise([s], cfg)
    mask = running_mask(s, cfg)
    seg = segment_run(mask, cadence_series(s, cfg, mask), sync, {}, cfg)
    zero = sync["markers"]["pod_left"]["start"]["jumps_t_s"][0]
    static = find_static(s, cfg, t_before=zero)
    r = seg["running"]
    steps, info = detect_steps(s, cfg, [(r["t_start_s"], r["t_end_s"])], static)
    truth = truth.assign(t_ic=truth.t_ic - zero, t_tc=truth.t_tc - zero)
    return steps, truth, info


@pytest.mark.parametrize("mount", [(20.0, 10.0), (-30.0, -15.0)])
def test_events_match_planted_times(cfg, mount):
    steps, truth, info = _steps(cfg, mount)
    assert info["status"] == "ok" and len(steps) >= len(truth) - 2
    j = np.abs(truth.t_ic.to_numpy()[None, :] - steps.t_ic.to_numpy()[:, None]).argmin(axis=1)
    ic_err = (steps.t_ic.to_numpy() - truth.t_ic.to_numpy()[j]) * 1000
    ct_err = steps.contact_ms.to_numpy() - truth.contact_ms.to_numpy()[j]
    assert np.max(np.abs(ic_err)) <= 5 and np.max(np.abs(ct_err)) <= 6
    assert steps.valid.all()
    assert abs(info["calibration"]["foot_x_vs_imu_x_deg"]) == pytest.approx(abs(mount[0]), abs=2)


def test_stride_and_swing(cfg):
    steps, _, _ = _steps(cfg, (20.0, 10.0))
    assert steps.stride_ms.median() == pytest.approx(714, abs=2)
    assert (steps.swing_ms.median() + steps.contact_ms.median()) == pytest.approx(714, abs=3)


def test_no_static_spell_means_not_computed(cfg):
    df, _, _ = synthetic_foot_pod()
    s = Stream(name="pod_left", kind="imu", data=df.assign(t_run_s=df.t_s), units=UNITS, source="pod",
               device="pod2", position="left shoe", role="movement_primary", clock="pod:pod2", nominal_hz=500)
    steps, info = detect_steps(s, cfg, [(10, 120)], static=None)
    assert steps.empty and info["status"] == "not_computed"


def test_two_pods_end_to_end_contact_time_rises(tmp_path, cfg):
    """13 min run, both feet; left contact time 214 -> 234 ms, right 214 -> 244 ms."""
    left, _, _ = synthetic_foot_pod(run_s=780, ct_start_ms=214, ct_end_ms=234, seed=4)
    right, _, _ = synthetic_foot_pod(run_s=780, ct_start_ms=214, ct_end_ms=244, mount=(-15, 5), seed=5,
                                     phase_s=0.357)
    pods = [{"path": str(write_pod_parquet(left, tmp_path / "pod2_RUN0001.parquet", pod_id="pod2", foot="L"))},
            {"path": str(write_pod_parquet(right, tmp_path / "pod1_RUN0001.parquet", pod_id="pod1", foot="R"))}]
    notes = {"speed_schedule": [{"from_min": 0, "to_min": 13, "speed_kmh": 10.9, "label": "steady run"}]}
    out = analyse_run(pod_files=pods, run_notes=notes, config=cfg)
    M = {m["id"]: m for m in out["metrics"]}
    assert out["stages"]["gait"] == "done"
    # expected from the planted trend: early window mean about 220.9 ms, late about 229.8 ms (left)
    assert M["contact_time_ms.late_vs_early.left"]["value"] == pytest.approx(4.0, abs=0.8)
    assert M["contact_time_ms.late_vs_early.right"]["value"] == pytest.approx(6.0, abs=1.0)
    assert M["contact_time_ms.late_vs_early.left"]["ci95"][0] > 0
    assert M["contact_time_asymmetry.late_vs_early.both"]["value"] > 0
    assert "definition_unsourced" not in M["contact_time_asymmetry.late.both"]["caveats"]
    assert "Siebers" in M["contact_time_asymmetry.late.both"]["method"]
    assert "ct_known_bias" in M["contact_time_ms.whole.left"]["caveats"]
    kinds = [f["kind"] for f in out["findings"]]
    assert kinds[:2] == ["contact", "contact"]
    from runpod.findings import unmatched_numbers
    assert unmatched_numbers(out["llm_input"]) == []
    assert "contact_time_ms_left" in out["figures"] and "contact_time_ms_right" in out["figures"]
    assert M["foot_strike_angle_deg.whole.left"]["status"] in ("ok", "caveat")
    assert "msdi_method" in M["foot_strike_angle_deg.whole.left"]["caveats"]
    rel = out["relationships"][0]
    assert rel["id"] == "xcorr.contact_time_vs_hr" and rel["reason"] == "no heart-rate data"
    assert out["provenance"]["processing_s"] > 0
