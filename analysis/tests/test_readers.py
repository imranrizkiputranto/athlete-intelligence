"""Readers: units, time base, empty files, roles. Written by Claude Code (AI), 2026-11-13."""

import numpy as np
import pytest

from runpod.readers import read_pod, read_sensor_logger
from conftest import G, make_pod_bin, make_sensor_logger_export


def test_sensor_logger_units_and_time(tmp_path, cfg):
    exp = make_sensor_logger_export(tmp_path / "export")
    streams, meta = read_sensor_logger(exp, cfg, position="thigh pocket")
    by = {s.name: s for s in streams}
    assert set(by) == {"phone_imu", "hr_strap"}            # empty HeartRate.csv ignored
    imu = by["phone_imu"]
    assert imu.units["ax"] == "m/s^2" and imu.units["gx"] == "rad/s"
    # total acceleration = user + gravity, so z is centred on g
    assert imu.data["az"].mean() == pytest.approx(G, abs=0.05)
    assert imu.checks["gravity_in_ms2"] and imu.checks["accelerometer_in_ms2_uncalibrated_in_g"]
    assert imu.data["t_s"].iloc[0] == pytest.approx(0.1, abs=1e-6)  # seconds from recording start
    assert imu.nominal_hz == 100 and imu.clock == "phone" and imu.role == "movement_fallback"
    hr = by["hr_strap"]
    assert hr.device == "COROS HEART RATE" and hr.clock == "phone"   # serial suffix removed
    assert hr.data["t_s"].iloc[0] == pytest.approx(0.5)
    assert {f["file"]: f["rows"] for f in meta["files"]}["HeartRate.csv"] == 0


def test_sensor_logger_unit_check_catches_wrong_units(tmp_path, cfg):
    exp = make_sensor_logger_export(tmp_path / "export", gravity_in_g=True)
    streams, _ = read_sensor_logger(exp, cfg)
    imu = next(s for s in streams if s.name == "phone_imu")
    assert imu.checks["gravity_in_ms2"] is False


def test_pod_bin_units_and_wrap(tmp_path, cfg):
    p = make_pod_bin(tmp_path / "RUN0007.BIN", seconds=4.0)
    s = read_pod(p, cfg, foot="L")
    assert s.name == "pod_left" and s.is_foot_mounted and s.role == "movement_primary"
    assert len(s.data) == 2000
    assert np.all(np.diff(s.data["t_s"]) > 0)                       # micros() wrap unwrapped
    assert s.data["t_s"].iloc[-1] == pytest.approx(3.998, abs=1e-6)
    assert s.data["az"].iloc[0] == pytest.approx(9.806, abs=0.01)   # 2049 counts -> 1 g
    assert np.degrees(s.data["gx"].iloc[0]) == pytest.approx(10.01, abs=0.01)
    assert s.full_scale["acc"] == pytest.approx(16 * G)


def test_pod_rejects_unknown_file(tmp_path, cfg):
    p = tmp_path / "notes.txt"
    p.write_text("x")
    with pytest.raises(ValueError):
        read_pod(p, cfg)
