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
    assert imu.nominal_hz == 100 and imu.clock == "phone:test-dev" and imu.role == "movement_fallback"
    hr = by["hr_strap"]
    assert hr.device == "COROS HEART RATE" and hr.clock == imu.clock   # serial suffix removed; shares the phone clock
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



def test_pod_v3_footer_reaches_quality(tmp_path, cfg):
    """Format v3 (pod-data-file v0.2): complete, footer counters and first-sample UTC time."""
    from runpod.quality import check_stream
    p = make_pod_bin(tmp_path / "RUN0003.BIN", version=3, foot="L", start_unix=1_794_643_200,
                     start_ms=125, missed_ticks=3)
    s = read_pod(p, cfg)
    assert s.name == "pod_left" and s.meta["complete"] is True
    assert s.meta["footer"]["stop_reason"] == "button" and s.meta["footer"]["vbat_start_v"] == 4.05
    # first sample is at start_micros, so its UTC time is start_unix + start_ms exactly
    assert s.t0_utc_ns == 1_794_643_200 * 10**9 + 125 * 10**6
    q = check_stream(s, cfg)
    assert q["pod_complete"] is True and q["samples_lost_firmware"] == 3


def test_pod_v3_incomplete_or_corrupt_is_usable_but_flagged(tmp_path, cfg):
    for kw in ({"footer": False}, {"corrupt_crc": True}):
        p = make_pod_bin(tmp_path / f"RUN{len(kw)}{list(kw)[0]}.BIN", version=3, **kw)
        s = read_pod(p, cfg)
        assert s.meta["complete"] is False and s.meta["footer"] is None
        assert len(s.data) == 2000 and s.t0_utc_ns is None          # clock not set: align by jumps


def test_pod_bin_and_decoded_parquet_agree(tmp_path, cfg):
    """Reading the BIN directly or the decoder's Parquet + meta.json gives the same stream."""
    from runpod.decode import decode, write_outputs
    p = make_pod_bin(tmp_path / "RUN0004.BIN", version=3, foot="R", start_unix=1_794_643_200, start_ms=7)
    header, df = decode(p)
    tpath, _ = write_outputs(p, tmp_path / "interim", header, df)
    a, b = read_pod(p, cfg), read_pod(tpath, cfg)
    assert a.meta == b.meta and a.t0_utc_ns == b.t0_utc_ns and a.name == b.name == "pod_right"
    cols = ["t_s", "ax", "ay", "az", "gx", "gy", "gz"]
    assert np.allclose(a.data[cols].to_numpy(), b.data[cols].to_numpy())

def test_pod_rejects_unknown_file(tmp_path, cfg):
    p = tmp_path / "notes.txt"
    p.write_text("x")
    with pytest.raises(ValueError):
        read_pod(p, cfg)
