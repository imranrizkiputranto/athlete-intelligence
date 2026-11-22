"""Shared fixtures: config, a synthetic Sensor Logger export and a synthetic pod file.

Synthetic data has known answers (units, planted gaps), so the tests check the
code against truth rather than against itself. Real runs are tested only when the
raw folder exists (RUNPOD_RAW, or the default Cowork OS path); they are never in git.

Written by Claude Code (AI), 2026-11-13.
"""

from __future__ import annotations

import os
import struct
import zlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from runpod.config import load_config  # noqa: E402

G = 9.80665
EPOCH_MS = 1_793_084_027_713
RAW_DEFAULT = Path.home() / "Documents/Cowork OS/Masters/Modules/Sensing and IoT/Project/data/raw"


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session")
def raw_dir() -> Path:
    p = Path(os.environ.get("RUNPOD_RAW", RAW_DEFAULT))
    if not p.is_dir():
        pytest.skip("raw Sensor Logger data not available on this machine")
    return p


def make_sensor_logger_export(folder: Path, *, seconds: float = 20.0, hz: float = 100.0,
                              drop: slice | None = None, gravity_in_g: bool = False) -> Path:
    """Write a minimal Sensor Logger export with known units.

    Phone lying still with a 2.8 Hz bounce on z: user acceleration 3 m/s^2 amplitude.
    Gravity along +z. Uncalibrated = (user + gravity) / g, in g. Gyro 2 rad/s on y.
    `drop` removes motion samples to plant a gap.
    """
    folder.mkdir(parents=True, exist_ok=True)
    n = int(seconds * hz)
    t_s = 0.1 + np.arange(n) / hz
    keep = np.ones(n, bool)
    if drop is not None:
        keep[drop] = False
    t_s = t_s[keep]
    time_ns = (EPOCH_MS * 1_000_000 + np.round(t_s * 1e9)).astype(np.int64)
    uz = 3.0 * np.sin(2 * np.pi * 2.8 * t_s)
    zeros = np.zeros_like(t_s)
    grav_z = np.full_like(t_s, 1.0 if gravity_in_g else G)

    def write(name, **cols):
        pd.DataFrame({"time": time_ns, "seconds_elapsed": t_s, **cols}).to_csv(folder / name, index=False)

    # iOS convention: gravity points down (a phone face up reads -1 g on z); the reader flips it
    write("Accelerometer.csv", z=-uz, y=zeros, x=zeros)
    write("Gravity.csv", z=-grav_z, y=zeros, x=zeros)
    write("Gyroscope.csv", z=zeros, y=2.0 * np.cos(2 * np.pi * 1.4 * t_s), x=zeros)
    write("AccelerometerUncalibrated.csv", z=-(uz + G) / G, y=zeros, x=zeros)

    hr_t = 0.5 + np.arange(int(seconds))
    pd.DataFrame({"time": (EPOCH_MS * 1_000_000 + hr_t * 1e9).astype(np.int64), "seconds_elapsed": hr_t,
                  "heartRate_bpm": np.linspace(120, 140, len(hr_t)).round()}).to_csv(
        folder / "bluetooth-data-hrs-aaaa-bbbb.csv", index=False)
    pd.DataFrame({"time": [EPOCH_MS * 1_000_000], "seconds_elapsed": [0.2], "id": ["aaaa-bbbb"],
                  "name": ["COROS HEART RATE 1A2B3C"], "localName": [""], "isConnectable": [1],
                  "serviceUUIDs": ["180d"], "manufacturer": [""], "model": [""]}).to_csv(
        folder / "BluetoothMetadata.csv", index=False)
    (folder / "HeartRate.csv").write_text("")   # empty, as in the real exports
    (folder / "Metadata.csv").write_text(
        "version,device name,recording epoch time,recording time,recording timezone,platform,appVersion,"
        "device id,sensors,sampleRateMs,standardisation,platform version\n"
        f"3,iPhone 13,{EPOCH_MS},2026-10-27_06-53-47,Europe/London,ios,1.68,test-device,"
        "Accelerometer|Gravity|Gyroscope|Heart Rate|AccelerometerUncalibrated,10|10|10|0|10,false,26.6.1\n")
    return folder


def make_pod_bin(path: Path, *, seconds: float = 4.0, hz: int = 500, pod_id: str = "pod1",
                 drop: slice | None = None, start_micros: int = 4_294_000_000, version: int = 2,
                 foot: str = "R", start_unix: int = 0, start_ms: int = 0, footer: bool = True,
                 missed_ticks: int = 0, corrupt_crc: bool = False) -> Path:
    """Write a run file (pod-data-file.md section 4) with a micros() wrap inside.

    version 2: pod_logger v0.1 layout. version 3: foot, clock source and start ms in the
    header, plus (footer=True) a 64-byte footer with counters and the CRC-32 (section 4.3).

    Pod lying flat: +1 g on z (2049 counts at 488 ug/LSB), gyro x 143 counts (10.01 deg/s).
    """
    n = int(seconds * hz)
    t_us = (start_micros + np.arange(n) * (1_000_000 // hz)) % (1 << 32)
    keep = np.ones(n, bool)
    if drop is not None:
        keep[drop] = False
    header = struct.pack("<4sHHHHHHIII", b"RPOD", version, 16, hz, 8330, 488, 7, 70000, start_micros, start_unix)
    header += pod_id.encode().ljust(12, b"\0")
    if version == 3:
        header += foot.encode() + struct.pack("<BHH", 1 if start_unix else 0, 42 if start_unix else 65535, start_ms)
        header += b"pod_logger test".ljust(18, b"\0")
    else:
        header += b"pod_logger test".ljust(24, b"\0")
    assert len(header) == 64
    rec = np.zeros(int(keep.sum()), dtype=[("t_us", "<u4"), ("gx", "<i2"), ("gy", "<i2"), ("gz", "<i2"),
                                            ("ax", "<i2"), ("ay", "<i2"), ("az", "<i2")])
    rng = np.random.default_rng(1)
    rec["t_us"] = t_us[keep]
    rec["gx"] = 143
    rec["az"] = 2049
    rec["ay"] = rng.integers(-3, 4, len(rec))    # sensor noise, as a real IMU at rest has
    rec["gz"] = rng.integers(-2, 3, len(rec))
    body = header + rec.tobytes()
    if version == 3 and footer:
        f = b"RPODEND\0" + struct.pack("<9I", len(rec), missed_ticks, 0, 0, 0, 0, int(seconds * 1000), 0, 6900)
        f += struct.pack("<5H", 256, 4050, 3980, 920, 865) + bytes([1]) + bytes(5)
        crc = zlib.crc32(body) & 0xFFFFFFFF
        f += struct.pack("<I", crc ^ 1 if corrupt_crc else crc)
        assert len(f) == 64
        body += f
    path.write_bytes(body)
    return path


# ---------------------------------------------------------------- synthetic runs for stages 3 to 7
def synthetic_motion(t: np.ndarray, plan: list[tuple[float, float, str, float]], *, start_jumps: float | None,
                     end_jumps: float | None, seed: int = 0) -> np.ndarray:
    """|a|-like vertical acceleration (m/s^2, gravity included) on true time t.

    plan: (from_s, to_s, kind, step_hz) with kind "still", "walk" or "run".
    Jumps: three 70 m/s^2 peaks 0.5 s apart starting at the given time.
    """
    rng = np.random.default_rng(seed)
    z = np.full_like(t, G) + rng.normal(0, 0.2, len(t))
    for a, b, kind, f in plan:
        m = (t >= a) & (t < b)
        amp = {"still": 0.0, "walk": 4.0, "run": 15.0}[kind]
        z[m] += amp * np.sin(2 * np.pi * f * t[m])
    for t0 in (x for x in (start_jumps, end_jumps) if x is not None):
        add_jumps(t, z, t0, 3, flight_before_first=True)
    return z


def add_jumps(t: np.ndarray, z: np.ndarray, t0: float, n: int, *, flight_before_first: bool) -> None:
    """Landing peaks 0.5 s apart from t0; each landing preceded by a 0.25 s flight (|a| about 0.3)
    unless it is the first and flight_before_first is False (a step down, not a jump)."""
    for k in range(n):
        land = t0 + 0.5 * k
        if k > 0 or flight_before_first:
            z[(t > land - 0.28) & (t < land - 0.03)] = 0.3
        z += 60 * np.exp(-0.5 * ((t - land) / 0.02) ** 2)


def imu_stream(name: str, t_clock: np.ndarray, z: np.ndarray, *, source: str, position: str, clock: str,
               role: str, hz: float):
    from runpod.streams import Stream
    df = pd.DataFrame({"t_s": t_clock, "ax": np.zeros_like(z), "ay": np.zeros_like(z), "az": z,
                       "gx": np.zeros_like(z), "gy": np.zeros_like(z), "gz": np.zeros_like(z)})
    units = {c: "m/s^2" for c in ("ax", "ay", "az")} | {c: "rad/s" for c in ("gx", "gy", "gz")}
    return Stream(name=name, kind="imu", data=df, units=units, source=source, device=name, position=position,
                  role=role, clock=clock, nominal_hz=hz)


def hr_stream(t_true: np.ndarray, bpm: np.ndarray):
    from runpod.streams import Stream
    return Stream(name="hr_strap", kind="hr", data=pd.DataFrame({"t_s": t_true, "hr_bpm": bpm}),
                  units={"hr_bpm": "bpm"}, source="sensor_logger", device="strap", position="strap",
                  role="hr", clock="phone", nominal_hz=1.0)


# Interval session on a 1,770 s recording (true time):
# still 0-5, start jumps 6-7, walk 8-15, warm-up 15-315 (2.85 Hz), rep 1 315-915 (2.97 Hz),
# stop 915-935, recovery jog 935-1055 (2.85 Hz), rep 2 1055-1655 (2.97 Hz), walk 1655-1745,
# still 1745-1752, end jumps 1753-1754, still to the end.
SESSION_PLAN = [(0, 6, "still", 0), (8, 15, "walk", 1.9), (15, 315, "run", 2.85), (315, 915, "run", 2.97),
                (915, 935, "still", 0), (935, 1055, "run", 2.85), (1055, 1655, "run", 2.97),
                (1655, 1745, "walk", 1.9), (1745, 1770, "still", 0)]
SESSION_NOTES = {"session_type": "intervals 2x10", "surface": "treadmill", "rpe": 6,
                 "speed_schedule": [
                     {"from_min": 0.0, "to_min": 5.0, "speed_kmh": 7.2, "label": "warm-up"},
                     {"from_min": 5.0, "to_min": 15.0, "speed_kmh": 10.9, "label": "rep 1"},
                     {"from_min": 15.0, "to_min": 17.0, "speed_kmh": 7.2, "label": "recovery jog"},
                     {"from_min": 17.0, "to_min": 27.0, "speed_kmh": 10.9, "label": "rep 2"}]}


def session_hr(t: np.ndarray) -> np.ndarray:
    """Known HR: 140 in warm-up, reps start at 165 and drift +0.5 bpm/min, 150 in recovery."""
    hr = np.full_like(t, 140.0)
    for a, b in ((315, 915), (1055, 1655)):
        m = (t >= a) & (t < b)
        hr[m] = 165 + 0.5 * (t[m] - a) / 60
    hr[(t >= 915) & (t < 1055)] = 150
    return hr


# ---------------------------------------------------------------- synthetic foot pod (stage 5)
def rotation(yaw_deg: float, tilt_deg: float) -> np.ndarray:
    """Mount rotation M: sensor = M @ foot. Yaw about foot Y (up), then tilt about foot X."""
    a, b = np.radians(yaw_deg), np.radians(tilt_deg)
    Ry = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    Rx = np.array([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
    return Rx @ Ry


def synthetic_foot_pod(*, run_s: float = 120.0, stride_s: float = 0.714, ct_start_ms: float = 214.0,
                       ct_end_ms: float = 234.0, mount=(20.0, 10.0), hz: int = 500, seed: int = 3,
                       phase_s: float = 0.0):
    """Foot pod on true time: 6 s standing, start jumps at 6 s, running from 10 s for run_s,
    8 s standing, end jumps, 4 s standing. Pitch rate shaped like Falbriard 2018 Fig. 2:
    +500 deg/s at mid-swing, a dip of -250 deg/s at IC, -30 deg/s in stance, a deep minimum
    of -600 deg/s before TC; vertical acceleration with an impact at IC and a local maximum
    at TC. Contact time rises linearly from ct_start_ms to ct_end_ms.
    Returns (sensor-frame dataframe, truth table on true time, mount matrix)."""
    rng = np.random.default_rng(seed)
    end_run = 10.0 + run_s
    t = np.arange(0, end_run + 14.0, 1 / hz)
    pitch = np.zeros_like(t)
    avert = np.full_like(t, G)
    along = np.zeros_like(t)

    def add(arr, amp, c, sd):
        i0, i1 = np.searchsorted(t, [c - 5 * sd, c + 5 * sd])
        arr[i0:i1] += amp * np.exp(-0.5 * ((t[i0:i1] - c) / sd) ** 2)

    truth = []
    ms = 10.0 + phase_s
    n_cycles = int((run_s - phase_s) / stride_s)
    T = stride_s
    for i in range(n_cycles):
        ct = (ct_start_ms + (ct_end_ms - ct_start_ms) * i / max(1, n_cycles - 1)) / 1000
        ic, tc = ms + 0.25 * T, ms + 0.25 * T + ct
        add(pitch, 500, ms, 0.12 * T)
        add(pitch, -250, ic, 0.02 * T)
        add(pitch, -600, tc - 0.05 * T, 0.05 * T)
        i0, i1 = np.searchsorted(t, [ic, tc])
        pitch[i0:i1] -= 30
        add(avert, 30, ic + 0.01 * T, 0.01 * T)
        add(avert, 8, tc, 0.02 * T)
        add(avert, -6, ms + 0.8 * T, 0.08 * T)
        j0, j1 = np.searchsorted(t, [ms, ms + T])
        along[j0:j1] += 10 * np.sin(2 * np.pi * (t[j0:j1] - ms) / T)
        if i < n_cycles - 1:
            truth.append({"t_ic": ic, "t_tc": tc, "contact_ms": ct * 1000})
        ms += T
    add(pitch, 500, ms, 0.12 * T)
    for t0 in (6.0, end_run + 8.0):
        for k in range(3):
            land = t0 + 0.5 * k
            avert[(t > land - 0.28) & (t < land - 0.03)] = 0.3
            add(avert, 70, land, 0.02)
    foot_acc = np.vstack([along, avert, np.zeros_like(t)]).T + rng.normal(0, 0.05, (len(t), 3))
    foot_gyr = np.vstack([np.zeros_like(t), np.zeros_like(t), np.radians(pitch)]).T + rng.normal(0, 0.01, (len(t), 3))
    M = rotation(*mount)
    acc, gyr = foot_acc @ M.T, foot_gyr @ M.T
    df = pd.DataFrame({"t_s": t, "ax": acc[:, 0], "ay": acc[:, 1], "az": acc[:, 2],
                       "gx": gyr[:, 0], "gy": gyr[:, 1], "gz": gyr[:, 2]})
    return df, pd.DataFrame(truth), M


def write_pod_parquet(df: pd.DataFrame, path: Path, *, pod_id: str, foot: str) -> Path:
    """Samples table plus metadata JSON, as runpod.decode writes them (pod-data-file.md s.6, s.7)."""
    import json
    df.to_parquet(path, index=False)
    path.with_name(path.stem + ".meta.json").write_text(json.dumps(
        {"contract": "pod-data-file v0.1", "pod_id": pod_id, "foot": foot, "sample_hz": 500}))
    return path
