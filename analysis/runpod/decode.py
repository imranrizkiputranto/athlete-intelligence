"""Decode pod run files (RUNnnnn.BIN) into tables.

File layout (firmware/pod_logger/log_format.h): a 64-byte header, then 16-byte
records, little-endian. Version 1 headers (firmware/bench_test, e.g. T3LOG.BIN)
are also read.

Record: uint32 t_us (micros(), wraps every 2**32 us = about 71.6 min),
        int16 gyro x y z, int16 accel x y z (raw counts).

Units out: time in seconds from the first sample; acceleration in m/s^2
(raw x accelUgPerLsb x 1e-6 x 9.80665); angular rate in rad/s
(raw x gyroUdpsPerLsb x 1e-6 x pi/180). Axes are the IMU's own axes, as
printed on the breakout; no calibration or rotation is applied here.

Command line (from the analysis/ folder):
  python3 -m runpod.decode ../data/raw/pods/pod1-left/RUN0001.BIN
  python3 -m runpod.decode RUN0001.BIN --csv run1.csv
  python3 -m runpod.decode RUN0001.BIN --parquet run1.parquet

Written by Claude Code (AI), 2026-11-08. See docs/ai-use.md.
"""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

import numpy as np
import pandas as pd

G = 9.80665  # standard gravity, m/s^2
HEADER_BYTES = 64
RECORD_DTYPE = np.dtype([("t_us", "<u4"), ("gx", "<i2"), ("gy", "<i2"), ("gz", "<i2"),
                         ("ax", "<i2"), ("ay", "<i2"), ("az", "<i2")])
assert RECORD_DTYPE.itemsize == 16


def _cstr(b: bytes) -> str:
    return b.split(b"\0", 1)[0].decode("ascii", errors="replace")


def read_header(path: str | Path) -> dict:
    """Return the header fields of a run file as a dict."""
    raw = Path(path).read_bytes()[:HEADER_BYTES]
    if len(raw) < HEADER_BYTES or raw[:4] != b"RPOD":
        raise ValueError(f"{path}: not a pod run file (bad magic)")
    version = struct.unpack_from("<H", raw, 4)[0]
    if version == 1:
        (_, version, record_bytes, sample_hz, odr_x10, accel_ug, _r0, gyro_udps,
         start_us) = struct.unpack_from("<4sHHHHHHII", raw, 0)
        return dict(version=1, record_bytes=record_bytes, sample_hz=sample_hz, imu_odr_hz=odr_x10 / 10,
                    accel_ug_per_lsb=accel_ug, gyro_udps_per_lsb=gyro_udps, start_micros=start_us,
                    run_number=None, start_unix=0, pod_id="", firmware=_cstr(raw[24:64]))
    if version == 2:
        (_, version, record_bytes, sample_hz, odr_x10, accel_ug, run_number, gyro_udps,
         start_us, start_unix) = struct.unpack_from("<4sHHHHHHIII", raw, 0)
        return dict(version=2, record_bytes=record_bytes, sample_hz=sample_hz, imu_odr_hz=odr_x10 / 10,
                    accel_ug_per_lsb=accel_ug, gyro_udps_per_lsb=gyro_udps, start_micros=start_us,
                    run_number=run_number, start_unix=start_unix, pod_id=_cstr(raw[28:40]),
                    firmware=_cstr(raw[40:64]))
    raise ValueError(f"{path}: unknown header version {version}")


def decode(path: str | Path) -> tuple[dict, pd.DataFrame]:
    """Decode a run file. Returns (header, table with t_s, ax..az [m/s^2], gx..gz [rad/s], t_us)."""
    header = read_header(path)
    if header["record_bytes"] != 16:
        raise ValueError(f"{path}: unexpected record size {header['record_bytes']}")
    data = Path(path).read_bytes()[HEADER_BYTES:]
    usable = len(data) - len(data) % 16          # a cut-off final record is ignored
    rec = np.frombuffer(data[:usable], dtype=RECORD_DTYPE)

    # Unwrap the 32-bit microsecond counter: add 2**32 after every backwards step.
    t = rec["t_us"].astype(np.int64)
    wraps = np.concatenate([[0], np.cumsum(np.diff(t) < 0)])
    t_unwrapped = t + wraps * (1 << 32)

    a = header["accel_ug_per_lsb"] * 1e-6 * G
    g = header["gyro_udps_per_lsb"] * 1e-6 * np.pi / 180
    df = pd.DataFrame({
        "t_s": (t_unwrapped - (t_unwrapped[0] if len(t_unwrapped) else 0)) / 1e6,
        "ax": rec["ax"] * a, "ay": rec["ay"] * a, "az": rec["az"] * a,
        "gx": rec["gx"] * g, "gy": rec["gy"] * g, "gz": rec["gz"] * g,
        "t_us": t_unwrapped,
    })
    return header, df


def summarise(header: dict, df: pd.DataFrame, gap_ms: float = 3.0) -> dict:
    """Sample count, duration, achieved rate and gaps: the per-run R1 check."""
    n = len(df)
    dt_ms = np.diff(df["t_us"].to_numpy()) / 1000 if n > 1 else np.array([])
    duration = df["t_s"].iloc[-1] if n else 0.0
    expected = duration * header["sample_hz"] + 1 if n else 0
    return dict(samples=n, duration_s=round(float(duration), 3),
                rate_hz=round((n - 1) / duration, 3) if duration else 0.0,
                interval_ms_min=float(dt_ms.min()) if len(dt_ms) else None,
                interval_ms_max=float(dt_ms.max()) if len(dt_ms) else None,
                gaps_over_ms=int((dt_ms > gap_ms).sum()),
                samples_kept_pct=round(100 * n / expected, 3) if expected else None,
                accel_magnitude_median=round(float(np.median(np.sqrt(df.ax**2 + df.ay**2 + df.az**2))), 3) if n else None)


def main() -> None:
    ap = argparse.ArgumentParser(description="Decode a pod run file.")
    ap.add_argument("file", type=Path)
    ap.add_argument("--csv", type=Path, help="write the decoded table as CSV")
    ap.add_argument("--parquet", type=Path, help="write the decoded table as Parquet (smaller, faster)")
    args = ap.parse_args()

    header, df = decode(args.file)
    print("Header:", header)
    print("Summary:", summarise(header, df))
    if args.csv:
        df.to_csv(args.csv, index=False)
        print(f"Wrote {args.csv}")
    if args.parquet:
        df.to_parquet(args.parquet, index=False)
        print(f"Wrote {args.parquet}")


if __name__ == "__main__":
    main()
