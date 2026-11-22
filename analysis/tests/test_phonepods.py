"""Foot phones as a pod fallback (22 Nov 2026): Sensor Logger exports read as foot pods,
per-device clocks, foot jump settings, stride frequency, and 100 Hz gait events with
sub-sample timing, and the iOS acceleration sign.

Written by Claude Code (AI), 2026-11-22.
"""

import numpy as np
import pandas as pd
import pytest

from runpod.cadence import cadence_series, running_mask
from runpod.gait import _stride_freq, detect_steps, find_static
from runpod.readers import read_sensor_logger, read_sensor_logger_pod
from runpod.segments import segment_run
from runpod.streams import Stream
from runpod.sync import find_marker, synchronise
from conftest import G, make_sensor_logger_export, synthetic_foot_pod

UNITS = {c: "m/s^2" for c in ("ax", "ay", "az")} | {c: "rad/s" for c in ("gx", "gy", "gz")}


def _export(tmp_path, name, device_id):
    f = make_sensor_logger_export(tmp_path / name)
    meta = f / "Metadata.csv"
    meta.write_text(meta.read_text().replace("test-device", device_id))
    return f


def test_sensor_logger_export_read_as_foot_pod(tmp_path, cfg):
    s = read_sensor_logger_pod(_export(tmp_path, "left", "aaaa1111-x"), cfg, foot="L", pod_id="phoneL",
                               forward_axis="+y")
    assert s.name == "pod_left" and s.source == "phone_pod" and s.is_foot_mounted
    assert s.role == "movement_primary" and s.meta["forward_axis_vector"] == [0.0, 1.0, 0.0]
    assert s.data["az"].mean() == pytest.approx(G, abs=0.05)              # iOS gravity-down flipped to +g up
    assert s.checks["acceleration_sign"].startswith("negated")
    assert {"ax", "ay", "az", "gx", "gy", "gz"} <= set(s.data.columns)
    with pytest.raises(ValueError):
        read_sensor_logger_pod(tmp_path / "left", cfg, foot="L", forward_axis="up")


def test_each_phone_has_its_own_clock(tmp_path, cfg):
    a = read_sensor_logger(_export(tmp_path, "a", "aaaa1111-x"), cfg)[0]
    b = read_sensor_logger(_export(tmp_path, "b", "bbbb2222-y"), cfg)[0]
    assert {s.clock for s in a} == {"phone:aaaa1111"} and {s.clock for s in b} == {"phone:bbbb2222"}


def _shallow_jumps(position):
    """Standing, then three jumps whose airborne dip is short (30 ms) and only down to
    4.5 m/s^2, as on the 22 Nov foot phones."""
    hz = 100
    t = np.arange(0, 20, 1 / hz)
    z = np.full_like(t, G) + np.random.default_rng(1).normal(0, 0.05, len(t))
    for k in range(3):
        land = 6.0 + 0.53 * k
        z[(t > land - 0.085) & (t < land - 0.055)] = 4.5
        z += 120 * np.exp(-0.5 * ((t - land) / 0.015) ** 2)
    z[t > 9] += 15 * np.sin(2 * np.pi * 2.8 * t[t > 9])                  # running afterwards
    df = pd.DataFrame({"t_s": t, "ax": 0.0, "ay": 0.0, "az": z, "gx": 0.0, "gy": 0.0, "gz": 0.0})
    return Stream(name="x", kind="imu", data=df, units=UNITS, source="phone_pod", device="phone",
                  position=position, role="movement_primary", clock="phone:x", nominal_hz=hz)


def test_foot_jump_settings_find_shallow_airborne_dips(cfg):
    mk = find_marker(_shallow_jumps("left foot (phone in armband)"), cfg, "start")
    assert mk is not None and mk["jumps_t_s"][0] == pytest.approx(6.0, abs=0.02)
    assert find_marker(_shallow_jumps("thigh pocket"), cfg, "start") is None   # body setting unchanged


def test_stride_frequency_takes_one_stride_not_two():
    fs, T = 100, 0.7
    t = np.arange(0, 5, 1 / fs)
    x = np.sin(2 * np.pi * t / T) + 0.2 * np.sin(2 * np.pi * t / (2 * T))   # left-right difference
    assert _stride_freq(x, fs, (0.5, 1.5)) == pytest.approx(1 / T, rel=0.03)


def test_gait_events_at_100_hz_with_sub_sample_timing(cfg):
    df, truth, _ = synthetic_foot_pod(hz=100, run_s=300.0, ct_start_ms=214.0, ct_end_ms=234.0)
    s = Stream(name="pod_left", kind="imu", data=df, units=UNITS, source="phone_pod", device="phone",
               position="left foot (phone in armband)", role="movement_primary", clock="phone:x", nominal_hz=100)
    sync = synchronise([s], cfg)
    zero = sync["markers"]["pod_left"]["start"]["jumps_t_s"][0]
    mask = running_mask(s, cfg)
    seg = segment_run(mask, cadence_series(s, cfg, mask), sync, {}, cfg)
    r = seg["running"]
    steps, info = detect_steps(s, cfg, [(r["t_start_s"], r["t_end_s"])], find_static(s, cfg, t_before=zero))
    assert info["tc_feature"] == "t5" and info["sample_hz"] == pytest.approx(100, abs=0.5)
    assert steps.attrs["sample_hz"] == pytest.approx(100, abs=0.5)
    assert len(steps) >= len(truth) - 2                                   # no strides dropped
    t_ic = truth.t_ic.to_numpy() - zero
    j = np.abs(t_ic[None, :] - steps.t_ic.to_numpy()[:, None]).argmin(axis=1)
    ic_err = (steps.t_ic.to_numpy() - t_ic[j]) * 1000
    assert abs(np.median(ic_err)) <= 5 and np.std(ic_err) <= 1            # off the 10 ms grid
    assert len(np.unique(np.round(steps.contact_ms, 1))) > 20             # not stuck on the grid
    n = len(steps) // 5
    rise = steps.contact_ms.iloc[-n:].mean() - steps.contact_ms.iloc[:n].mean()
    planted = truth.contact_ms.iloc[-n:].mean() - truth.contact_ms.iloc[:n].mean()
    assert rise == pytest.approx(planted, abs=3)                          # change recovered at 100 Hz
