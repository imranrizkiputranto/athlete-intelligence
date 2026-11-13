"""Quality checks against planted faults with known answers. Written by Claude Code (AI), 2026-11-13."""

import numpy as np
import pandas as pd

from runpod.quality import check_stream
from runpod.readers import read_pod
from runpod.streams import Stream
from conftest import G, make_pod_bin


def _imu(t, **cols):
    df = pd.DataFrame({"t_s": t, **cols})
    return Stream(name="test_imu", kind="imu", data=df, units={c: "m/s^2" for c in cols}, source="pod",
                  device="test", position="left shoe", role="movement_primary", clock="pod:test",
                  nominal_hz=500, full_scale={"acc": 16 * G})


def test_clean_pod_file_is_ok(tmp_path, cfg):
    s = read_pod(make_pod_bin(tmp_path / "RUN0001.BIN"), cfg, foot="L")
    q = check_stream(s, cfg)
    assert q["status"] == "ok" and q["caveats"] == []
    assert q["measured_hz"] == 500.0 and q["samples_lost"] == 0 and q["samples_kept_pct"] == 100.0


def test_planted_gap_counts_lost_samples(tmp_path, cfg):
    s = read_pod(make_pod_bin(tmp_path / "RUN0002.BIN", drop=slice(1000, 1010)), cfg, foot="R")
    q = check_stream(s, cfg)
    assert q["gaps"]["count"] == 1
    assert q["samples_lost"] == 10
    assert q["gaps"]["longest_s"] == 0.022            # 11 intervals of 2 ms
    assert "gaps_present" in q["caveats"]


def test_clipping_at_full_scale_and_plateau(cfg):
    t = np.arange(1000) / 500
    ax = np.sin(2 * np.pi * 3 * t) * 20.0
    ax[400:405] = 16 * G                               # stuck at full scale for 5 samples
    q = check_stream(_imu(t, ax=ax, ay=np.zeros_like(t) + 0.1 * np.sin(t), az=np.cos(t)), cfg)
    assert q["clipping"]["acc"]["near_full_scale_samples"] == 5
    assert q["clipping"]["acc"]["plateau_samples"] >= 5
    assert "clipping_suspected" in q["caveats"]


def test_quantised_noise_at_rest_is_not_clipping(cfg):
    t = np.arange(2000) / 500
    rng = np.random.default_rng(0)
    q = check_stream(_imu(t, ax=rng.integers(-2, 3, 2000) * 0.0048, az=G + rng.integers(-2, 3, 2000) * 0.0048), cfg)
    assert q["clipping"]["acc"]["plateau_samples"] == 0 and "clipping_suspected" not in q["caveats"]


def test_flatline_detected(cfg):
    t = np.arange(2000) / 500
    ax = np.sin(2 * np.pi * 3 * t)
    ay = np.cos(2 * np.pi * 2 * t)
    ax[500:1100] = ax[500]                             # 1.2 s frozen on every channel
    ay[500:1100] = ay[500]
    q = check_stream(_imu(t, ax=ax, ay=ay), cfg)
    assert q["flatline"]["count"] == 1 and q["flatline"]["total_s"] >= 1.19
    assert "flatline_present" in q["caveats"]


def test_non_increasing_timestamps_counted(cfg):
    t = np.arange(100) / 500
    t[50] = t[49]
    q = check_stream(_imu(t, ax=np.sin(t * 10)), cfg)
    assert q["non_increasing_timestamps"] == 1


def test_hr_out_of_range_and_gap(cfg):
    t = np.concatenate([np.arange(60.0), np.arange(70.0, 100.0)])   # 10 s dropout
    hr = np.full_like(t, 150.0)
    hr[5] = 250.0
    s = Stream(name="hr", kind="hr", data=pd.DataFrame({"t_s": t, "hr_bpm": hr}), units={"hr_bpm": "bpm"},
               source="sensor_logger", device="strap", position="strap", role="hr", clock="phone", nominal_hz=1.0)
    q = check_stream(s, cfg)
    assert q["out_of_range"] == 1 and "hr_out_of_range" in q["caveats"]
    assert q["gaps"]["count"] == 1 and q["samples_lost"] == 10
