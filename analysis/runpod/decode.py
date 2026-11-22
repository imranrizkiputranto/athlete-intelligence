"""Decode pod run files (RUNnnnn.BIN) into tables.

File layout (firmware/pod_logger/log_format.h, docs/contracts/pod-data-file.md
section 4): a 64-byte header, then 16-byte records, then (format v3) a 64-byte
footer with the run's counters and a CRC-32. Little-endian. Versions 1
(firmware/bench_test) and 2 (pod_logger v0.1) are also read.

Record: uint32 t_us (micros(), wraps every 2**32 us = about 71.6 min),
        int16 gyro x y z, int16 accel x y z (raw counts).

Units out: time in seconds from the first sample; acceleration in m/s^2
(raw x accelUgPerLsb x 1e-6 x 9.80665); angular rate in rad/s
(raw x gyroUdpsPerLsb x 1e-6 x pi/180). Axes are the IMU's own axes, as
printed on the breakout; no calibration or rotation is applied here.

Command line (from the analysis/ folder):
  uv run --with-requirements requirements.txt python -m runpod.decode ../data/raw/pods/pod1/RUN0001.BIN
      prints header, footer and summary, and writes the contract outputs
      (samples table + metadata JSON, section 6 and 7) to
      ../data/interim/pods/<pod_id>/<pod_id>_RUN0001.parquet and .meta.json
  ... --csv            samples table as CSV instead of Parquet
  ... --out-dir DIR    another output folder;  --no-write  print only

Written by Claude Code (AI), 2026-11-08; v0.2 (format v3, contract outputs) 2026-11-15.
"""

from __future__ import annotations

import argparse
import json
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

DECODER_VERSION = "runpod.decode v0.2"
CONTRACT = "pod-data-file v0.1"
G = 9.80665  # standard gravity, m/s^2
HEADER_BYTES = 64
FOOTER_BYTES = 64
FOOTER_MAGIC = b"RPODEND\0"
STOP_REASONS = {1: "button", 2: "low_battery", 3: "sd_write_error", 4: "max_duration", 5: "serial", 6: "sleep"}
RECORD_DTYPE = np.dtype([("t_us", "<u4"), ("gx", "<i2"), ("gy", "<i2"), ("gz", "<i2"),
                         ("ax", "<i2"), ("ay", "<i2"), ("az", "<i2")])
assert RECORD_DTYPE.itemsize == 16


def _cstr(b: bytes) -> str:
    return b.split(b"\0", 1)[0].decode("ascii", errors="replace")


def parse_header(raw: bytes, name: str = "file") -> dict:
    """Header fields from the first 64 bytes of a run file."""
    if len(raw) < HEADER_BYTES or raw[:4] != b"RPOD":
        raise ValueError(f"{name}: not a pod run file (bad magic)")
    version = struct.unpack_from("<H", raw, 4)[0]
    if version == 1:
        (_, version, record_bytes, sample_hz, odr_x10, accel_ug, _r0, gyro_udps,
         start_us) = struct.unpack_from("<4sHHHHHHII", raw, 0)
        return dict(version=1, record_bytes=record_bytes, sample_hz=sample_hz, imu_odr_hz=odr_x10 / 10,
                    accel_ug_per_lsb=accel_ug, gyro_udps_per_lsb=gyro_udps, start_micros=start_us,
                    run_number=None, start_unix=0, pod_id="", firmware=_cstr(raw[24:64]),
                    foot="U", clock_source=0, ntp_age_s=None, start_unix_ms=0)
    if version not in (2, 3):
        raise ValueError(f"{name}: unknown header version {version}")
    (_, version, record_bytes, sample_hz, odr_x10, accel_ug, run_number, gyro_udps,
     start_us, start_unix) = struct.unpack_from("<4sHHHHHHIII", raw, 0)
    h = dict(version=version, record_bytes=record_bytes, sample_hz=sample_hz, imu_odr_hz=odr_x10 / 10,
             accel_ug_per_lsb=accel_ug, gyro_udps_per_lsb=gyro_udps, start_micros=start_us,
             run_number=run_number, start_unix=start_unix, pod_id=_cstr(raw[28:40]))
    if version == 2:
        h.update(firmware=_cstr(raw[40:64]), foot="U", clock_source=1 if start_unix else 0,
                 ntp_age_s=None, start_unix_ms=0)
    else:
        foot = chr(raw[40]) if raw[40] in b"RLU" else "U"
        clock_source, ntp_age, start_ms = struct.unpack_from("<BHH", raw, 41)
        h.update(foot=foot, clock_source=clock_source, ntp_age_s=None if ntp_age == 65535 else ntp_age,
                 start_unix_ms=start_ms, firmware=_cstr(raw[46:64]))
    return h


def read_header(path: str | Path) -> dict:
    """Return the header fields of a run file as a dict."""
    return parse_header(Path(path).read_bytes()[:HEADER_BYTES], str(path))


def parse_footer(data: bytes) -> dict | None:
    """Footer (format v3) if the file ends with a valid one, else None.

    Valid = magic present, sample count equal to the records between header and
    footer, and CRC-32 of every byte before the footer matching.
    """
    if len(data) < HEADER_BYTES + FOOTER_BYTES or data[-FOOTER_BYTES:-FOOTER_BYTES + 8] != FOOTER_MAGIC:
        return None
    f = data[-FOOTER_BYTES:]
    (samples, missed, overflows, i2c, write_err, stale, dur_ms, end_us, max_write_us) = struct.unpack_from("<9I", f, 8)
    (high_water, vb0, vb1, soc0, soc1) = struct.unpack_from("<5H", f, 44)
    reason = f[54]
    crc = struct.unpack_from("<I", f, 60)[0]
    body = len(data) - HEADER_BYTES - FOOTER_BYTES
    crc_ok = (zlib.crc32(data[:-FOOTER_BYTES]) & 0xFFFFFFFF) == crc
    return dict(samples=samples, missed_ticks=missed, ring_overflows=overflows, i2c_errors=i2c,
                write_errors=write_err, stale_reads=stale, duration_ms=dur_ms, end_micros=end_us,
                max_write_ms=round(max_write_us / 1000, 3), ring_high_water=high_water,
                vbat_start_v=vb0 / 1000 if vb0 else None, vbat_end_v=vb1 / 1000 if vb1 else None,
                soc_start_pct=soc0 / 10, soc_end_pct=soc1 / 10,
                stop_reason=STOP_REASONS.get(reason, f"code_{reason}"), crc32=f"{crc:08x}",
                crc_ok=crc_ok, samples_match=(body % 16 == 0 and body // 16 == samples))


def decode(path: str | Path) -> tuple[dict, pd.DataFrame]:
    """Decode a run file. Returns (header, table with t_s, ax..az [m/s^2], gx..gz [rad/s], t_us).

    The header dict also carries file_crc32, partial_record_bytes, footer (dict or
    None) and complete (True only for a v3 file with a valid footer).
    """
    raw = Path(path).read_bytes()
    header = parse_header(raw[:HEADER_BYTES], str(path))
    if header["record_bytes"] != 16:
        raise ValueError(f"{path}: unexpected record size {header['record_bytes']}")
    footer = parse_footer(raw) if header["version"] >= 3 else None
    end = len(raw) - FOOTER_BYTES if footer else len(raw)
    data = raw[HEADER_BYTES:end]
    usable = len(data) - len(data) % 16          # a cut-off final record is ignored
    rec = np.frombuffer(data[:usable], dtype=RECORD_DTYPE)
    header.update(
        file_bytes=len(raw), file_crc32=f"{zlib.crc32(raw) & 0xFFFFFFFF:08x}",
        partial_record_bytes=len(data) % 16, footer=footer,
        # complete: footer present, its CRC matches and its sample count equals the records found
        complete=bool(footer and footer["crc_ok"] and footer["samples_match"]),
    )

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


def samples_table(header: dict, df: pd.DataFrame) -> pd.DataFrame:
    """Samples table as in the contract (section 6)."""
    out = pd.DataFrame({"sample_index": np.arange(len(df), dtype=np.int64), "t_s": df["t_s"],
                        "t_device_us": df["t_us"].astype(np.int64)})
    start_us = utc_start_us(header, df)
    if start_us is not None:
        rel_us = df["t_us"].to_numpy(np.int64) - int(df["t_us"].iloc[0])     # exact integers
        ts = pd.to_datetime((start_us + rel_us) * 1000, unit="ns", utc=True)
        out["t_utc"] = ts.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    else:
        out["t_utc"] = pd.Series([None] * len(df), dtype="object")
    for c in ("ax", "ay", "az", "gx", "gy", "gz"):
        out[c] = df[c]
    return out


def utc_start_us(header: dict, df: pd.DataFrame) -> int | None:
    """UTC time of the first sample in integer microseconds, or None when the clock was not set."""
    if not header.get("start_unix") or not header.get("clock_source") or not len(df):
        return None
    first = int(df["t_us"].iloc[0]) & 0xFFFFFFFF
    delta_us = (first - header["start_micros"]) & 0xFFFFFFFF     # first sample after the header time
    return header["start_unix"] * 1_000_000 + header.get("start_unix_ms", 0) * 1000 + delta_us


def metadata(path: Path, header: dict, df: pd.DataFrame) -> dict:
    """Metadata JSON as in the contract (section 7)."""
    s = summarise(header, df)
    f = header.get("footer")
    start = utc_start_us(header, df)
    start_iso = (datetime.fromtimestamp(start // 1_000_000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
                 + f".{start % 1_000_000:06d}Z" if start is not None else None)   # first sample
    footer = None
    if header.get("complete"):
        footer = {k: f[k] for k in ("missed_ticks", "ring_overflows", "i2c_errors", "write_errors",
                                    "stale_reads", "max_write_ms", "ring_high_water", "vbat_start_v",
                                    "vbat_end_v", "soc_start_pct", "soc_end_pct", "stop_reason")}
    lost = (f["missed_ticks"] + f["ring_overflows"] + f["i2c_errors"]) if header.get("complete") else None
    return {
        "contract": CONTRACT,
        "source_file": path.name,
        "file_crc32": header["file_crc32"],
        "format_version": header["version"],
        "pod_id": header["pod_id"],
        "foot": header["foot"],
        "run_number": header["run_number"],
        "firmware": header["firmware"],
        "sample_hz": header["sample_hz"],
        "imu_odr_hz": header["imu_odr_hz"],
        # nominal full scale for the LSM6DSOX sensitivities in the header (datasheet values)
        "accel_range_g": {61: 2, 122: 4, 244: 8, 488: 16}.get(header["accel_ug_per_lsb"]),
        "gyro_range_dps": {8750: 250, 17500: 500, 35000: 1000, 70000: 2000}.get(header["gyro_udps_per_lsb"]),
        "clock_source": "ntp" if start is not None else "none",
        "ntp_age_s": header.get("ntp_age_s"),
        "start_utc": start_iso,
        "samples": s["samples"],
        "duration_s": s["duration_s"],
        "rate_hz_measured": s["rate_hz"],
        "interval_ms_min": s["interval_ms_min"],
        "interval_ms_max": s["interval_ms_max"],
        "gaps_over_3ms": s["gaps_over_ms"],
        # contract s.8: kept % = samples / (samples + lost); from the timestamps when there is no footer
        "samples_kept_pct": (round(100 * s["samples"] / (s["samples"] + lost), 3) if lost is not None and s["samples"]
                             else s["samples_kept_pct"]),
        "partial_record_bytes": header["partial_record_bytes"],
        "complete": header["complete"],
        "footer": footer,
        "decoder": DECODER_VERSION,
    }


def write_outputs(path: Path, out_dir: Path, header: dict, df: pd.DataFrame, csv: bool = False) -> tuple[Path, Path]:
    """Write <pod_id>_RUNnnnn.parquet (or .csv) and .meta.json into out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{header['pod_id'] or 'pod'}_{path.stem}"
    table = samples_table(header, df)
    if csv:
        tpath = out_dir / f"{stem}.csv"
        table.to_csv(tpath, index=False, float_format="%.6f")
    else:
        tpath = out_dir / f"{stem}.parquet"
        table.to_parquet(tpath, index=False)
    mpath = out_dir / f"{stem}.meta.json"
    mpath.write_text(json.dumps(metadata(path, header, df), indent=2) + "\n")
    return tpath, mpath


def main() -> None:
    ap = argparse.ArgumentParser(description="Decode a pod run file.")
    ap.add_argument("file", type=Path)
    ap.add_argument("--out-dir", type=Path, help="output folder (default: data/interim/pods/<pod_id>/ in the repo)")
    ap.add_argument("--csv", nargs="?", const=True, default=False,
                    help="samples table as CSV instead of Parquet (an optional path writes the old-style table there)")
    ap.add_argument("--parquet", type=Path, help="old-style: write the decoded table to this Parquet path")
    ap.add_argument("--no-write", action="store_true", help="print only")
    args = ap.parse_args()

    header, df = decode(args.file)
    footer = header.pop("footer")
    print("Header:", header)
    print("Footer:", footer if footer else "none (v1/v2 file, or the run did not stop normally)")
    print("Summary:", summarise(header, df))
    header["footer"] = footer
    if header["partial_record_bytes"]:
        print(f"Note: {header['partial_record_bytes']} bytes of a cut-off last record were ignored")
    if isinstance(args.csv, str) or args.parquet:          # old-style explicit paths
        if isinstance(args.csv, str):
            df.to_csv(args.csv, index=False); print(f"Wrote {args.csv}")
        if args.parquet:
            df.to_parquet(args.parquet, index=False); print(f"Wrote {args.parquet}")
        return
    if args.no_write:
        return
    repo = Path(__file__).resolve().parents[2]
    out_dir = args.out_dir or repo / "data" / "interim" / "pods" / (header["pod_id"] or "pod")
    tpath, mpath = write_outputs(args.file, out_dir, header, df, csv=bool(args.csv))
    print(f"Wrote {tpath}\nWrote {mpath}")


if __name__ == "__main__":
    main()
