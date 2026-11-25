"""Read a Sensor Logger (iOS) export folder into Streams.

Role of Sensor Logger in the project (Imran, 13 Nov 2026): the permanent source of
run heart rate (COROS strap paired to the phone), and a fallback movement source
if a pod fails. Until the pods work, its phone motion is the placeholder movement
data. Its accelerometer also carries the three-jump marker that times the HR.

Units, established from the data (threshold run, 27 Oct; worklog 13 Nov), still to
confirm against Sensor Logger's documentation, and re-checked on every file:
- Accelerometer.csv: acceleration with gravity removed, m/s^2
- Gravity.csv: gravity vector, m/s^2 (median magnitude 9.807)
- AccelerometerUncalibrated.csv: total acceleration, g
  (Accelerometer + Gravity matched 9.81 x Uncalibrated, r 0.98 to 0.9997 per axis)
- Gyroscope.csv: angular rate, rad/s (assumed; plausibility-checked below)
- bluetooth-data-hrs-<id>.csv: heartRate_bpm, bpm, about 1 Hz
Time: `time` is UTC nanoseconds; t_s is seconds from the recording start in
Metadata.csv (equal to Sensor Logger's own `seconds_elapsed`).

Written by Claude Code (AI), 2026-11-13.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import Config
from ..streams import Stream

G = 9.80665


def is_sensor_logger_export(folder: str | Path) -> bool:
    return (Path(folder) / "Metadata.csv").is_file()


def _read_csv(path: Path) -> pd.DataFrame | None:
    """Return the table, or None if the file is missing or has no rows."""
    if not path.is_file() or path.stat().st_size == 0:
        return None
    try:
        df = pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return None
    return df if len(df) else None


def read_metadata(folder: Path) -> dict:
    m = pd.read_csv(folder / "Metadata.csv").iloc[0]
    sensors = str(m["sensors"]).split("|")
    rates = str(m["sampleRateMs"]).split("|")
    rate_ms = {}
    for s, r in zip(sensors, rates):
        try:
            rate_ms[s] = float(r) if r not in ("", "nan") else None
        except ValueError:
            rate_ms[s] = None
    return {
        "app": "Sensor Logger",
        "app_version": str(m["appVersion"]),
        "format_version": int(m["version"]),
        "device": str(m["device name"]),
        "platform": f'{m["platform"]} {m["platform version"]}',
        "recording_epoch_ms": int(m["recording epoch time"]),
        "recording_time_local": str(m["recording time"]),
        "timezone": str(m["recording timezone"]),
        "standardisation": str(m["standardisation"]),
        "sample_rate_ms": rate_ms,
        "device_id": str(m.get("device id", "") or ""),
    }


def inventory(folder: Path) -> list[dict]:
    """Every CSV in the export with its row count (for the sources section)."""
    out = []
    for p in sorted(folder.glob("*.csv")):
        df = _read_csv(p)
        out.append({"file": p.name, "rows": 0 if df is None else len(df)})
    return out


def _strap_name(folder: Path, device_id: str) -> str:
    """Model name of a Bluetooth device from BluetoothMetadata.csv, serial suffix removed."""
    meta = _read_csv(folder / "BluetoothMetadata.csv")
    if meta is not None and "id" in meta:
        row = meta[meta["id"] == device_id]
        if len(row):
            name = str(row.iloc[0]["name"])
            return re.sub(r"\s+[0-9A-F]{4,}$", "", name).strip() or "Bluetooth HR strap"
    return "Bluetooth HR strap"


def read_sensor_logger(folder: str | Path, config: Config, *, position: str = "unknown",
                       motion_role: str = "movement_fallback") -> tuple[list[Stream], dict]:
    """Read one export. Returns (streams, export metadata incl. file inventory)."""
    folder = Path(folder)
    meta = read_metadata(folder)
    meta["files"] = inventory(folder)
    t0_ns = meta["recording_epoch_ms"] * 1_000_000
    # One clock per phone: several exports (two foot phones and an HR phone) must not share one.
    clock = f"phone:{meta['device_id'][:8]}" if meta.get("device_id") else "phone"
    streams: list[Stream] = []

    # ---- Phone motion: total acceleration (gravity included, like the pod), user acceleration, gyro.
    acc = _read_csv(folder / "Accelerometer.csv")
    grav = _read_csv(folder / "Gravity.csv")
    gyro = _read_csv(folder / "Gyroscope.csv")
    if acc is not None:
        df = acc.rename(columns={"x": "ux", "y": "uy", "z": "uz"})[["time", "ux", "uy", "uz"]]
        units = {"ux": "m/s^2", "uy": "m/s^2", "uz": "m/s^2"}
        files = [folder / "Accelerometer.csv"]
        checks: dict = {}
        if grav is not None:
            g = grav.rename(columns={"x": "grx", "y": "gry", "z": "grz"})[["time", "grx", "gry", "grz"]]
            df = df.merge(g, on="time", how="inner")
            for k in "xyz":
                df[f"a{k}"] = df[f"u{k}"] + df[f"gr{k}"]
            gmag = np.sqrt(df.grx**2 + df.gry**2 + df.grz**2)
            gmed = float(np.median(gmag))
            tol = config["units_check"]["gravity_tolerance_ms2"]
            checks["gravity_median_ms2"] = round(gmed, 3)
            checks["gravity_in_ms2"] = abs(gmed - config["units_check"]["gravity_ms2"]) <= tol
            gnorm = np.sqrt(df.grx**2 + df.gry**2 + df.grz**2).replace(0, np.nan)
            units |= {"ax": "m/s^2", "ay": "m/s^2", "az": "m/s^2"}
            files.append(folder / "Gravity.csv")
            unc = _read_csv(folder / "AccelerometerUncalibrated.csv")
            if unc is not None:
                # Compare magnitudes at matching times (nearest uncalibrated sample).
                tu = (unc["time"].to_numpy() - t0_ns) / 1e9
                ta = (df["time"].to_numpy() - t0_ns) / 1e9
                umag = np.sqrt(unc.x**2 + unc.y**2 + unc.z**2).to_numpy()
                umag_at = np.interp(ta, tu, umag)
                amag = np.sqrt(df.ax**2 + df.ay**2 + df.az**2).to_numpy()
                ok = umag_at > 0.5            # skip near-free-fall samples
                ratio = float(np.median(amag[ok] / umag_at[ok])) if ok.any() else float("nan")
                checks["total_over_uncalibrated_ratio"] = round(ratio, 3)
                checks["accelerometer_in_ms2_uncalibrated_in_g"] = bool(
                    abs(ratio - G) / G * 100 <= config["units_check"]["ratio_tolerance_pct"])
        if gyro is not None:
            gy = gyro.rename(columns={"x": "gx", "y": "gy", "z": "gz"})[["time", "gx", "gy", "gz"]]
            df = df.merge(gy, on="time", how="inner")
            units |= {"gx": "rad/s", "gy": "rad/s", "gz": "rad/s"}
            files.append(folder / "Gyroscope.csv")
            # Plausibility: running in rad/s gives p99 |w| of a few to ~20 rad/s;
            # deg/s would be ~57x larger.
            p99 = float(np.percentile(np.sqrt(df.gx**2 + df.gy**2 + df.gz**2), 99))
            checks["gyro_p99_magnitude"] = round(p99, 2)
            checks["gyro_plausibly_rad_s"] = 0.5 < p99 < 40
        if meta["platform"].lower().startswith("ios"):
            # iOS reports acceleration with gravity pointing down (a phone lying face up reads about
            # -1 g on z; 22 Nov foot phones standing still: z = -0.91 g with the screen up). Pods, and
            # the gait method, use the opposite convention (+g on the axis pointing up), so flip the
            # sign. Magnitudes (sync, cadence, quality) are unchanged. Android not checked.
            for c in ("ax", "ay", "az", "ux", "uy", "uz"):
                if c in df:
                    df[c] = -df[c]
            checks["acceleration_sign"] = "negated: iOS gravity-down convention to pod convention (+g up)"
            if "grx" in df:
                # The phone's own fused estimate of which way is up (unit vector, phone axes). The gait
                # stage uses it to follow a phone that slips on the foot (24 Nov).
                for k in "xyz":
                    df[f"up{k}"] = -df[f"gr{k}"] / gnorm
                units |= {"upx": "1", "upy": "1", "upz": "1"}
        df = df.drop(columns=[c for c in ("grx", "gry", "grz") if c in df])
        df = df.sort_values("time").reset_index(drop=True)
        df.insert(0, "t_s", (df["time"] - t0_ns) / 1e9)
        df = df.rename(columns={"time": "t_utc_ns"})
        rate_ms = meta["sample_rate_ms"].get("Accelerometer")
        streams.append(Stream(
            name="phone_imu", kind="imu", data=df, units=units, source="sensor_logger",
            device=meta["device"], position=position, role=motion_role, clock=clock,
            nominal_hz=1000 / rate_ms if rate_ms else None, t0_utc_ns=t0_ns, files=files, checks=checks,
            meta={"note": "ax..az = Accelerometer + Gravity (gravity included); ux..uz = gravity removed"}))

    # ---- Heart rate from Bluetooth straps (one file per strap).
    for p in sorted(folder.glob("bluetooth-data-hrs-*.csv")):
        hr = _read_csv(p)
        if hr is None or "heartRate_bpm" not in hr:
            continue
        dev_id = p.stem.removeprefix("bluetooth-data-hrs-")
        df = pd.DataFrame({"t_s": (hr["time"] - t0_ns) / 1e9, "t_utc_ns": hr["time"],
                           "hr_bpm": hr["heartRate_bpm"].astype(float)}).sort_values("t_s").reset_index(drop=True)
        streams.append(Stream(
            name="hr_strap", kind="hr", data=df, units={"hr_bpm": "bpm"}, source="sensor_logger",
            device=_strap_name(folder, dev_id), position="strap (as worn)", role="hr", clock=clock,
            nominal_hz=1.0, t0_utc_ns=t0_ns, files=[p],
            meta={"timing": "phone receive time; Bluetooth latency unknown"}))

    # ---- Apple Watch heart rate (HeartRate.csv), if Sensor Logger recorded any.
    w = _read_csv(folder / "HeartRate.csv")
    if w is not None:
        col = next((c for c in w.columns if "bpm" in c.lower() or c.lower() in ("heartrate", "hr")), None)
        if col:
            df = pd.DataFrame({"t_s": (w["time"] - t0_ns) / 1e9, "t_utc_ns": w["time"],
                               "hr_bpm": w[col].astype(float)}).sort_values("t_s").reset_index(drop=True)
            streams.append(Stream(
                name="hr_watch", kind="hr", data=df, units={"hr_bpm": "bpm"}, source="sensor_logger",
                device="Apple Watch", position="wrist", role="hr", clock=clock, nominal_hz=None,
                t0_utc_ns=t0_ns, files=[folder / "HeartRate.csv"]))

    return streams, meta


FORWARD_AXES = {"+x": (1.0, 0.0, 0.0), "-x": (-1.0, 0.0, 0.0), "+y": (0.0, 1.0, 0.0),
                "-y": (0.0, -1.0, 0.0), "+z": (0.0, 0.0, 1.0), "-z": (0.0, 0.0, -1.0)}


def read_sensor_logger_pod(folder: str | Path, config: Config, *, foot: str, pod_id: str | None = None,
                           forward_axis: str = "+y", position: str | None = None) -> Stream:
    """A Sensor Logger export from a phone worn on the foot, read as a foot pod (fallback for the
    ESP32 pods, 22 Nov runs). Same columns and units as a pod: ax..az total acceleration (m/s^2),
    gx..gz (rad/s), phone axes. `forward_axis` is the phone axis that points to the toes (the
    pods' rule "IMU X to the toe" does not hold for a phone; on an iPhone +y runs towards the top
    edge, so "phone top to the toes" is "+y"); the gait stage uses it to fix the sign of the foot
    frame. Heart-rate streams in the same export, if any, are ignored here."""
    side = {"L": "left", "R": "right"}.get((foot or "U").upper()[:1], "unknown")
    streams, meta = read_sensor_logger(folder, config, position=position or f"{side} foot (phone in armband)",
                                       motion_role="movement_primary")
    s = next((x for x in streams if x.kind == "imu"), None)
    if s is None or not {"ax", "gx"} <= set(s.data.columns):
        raise ValueError(f"{folder}: a foot phone needs Accelerometer, Gravity and Gyroscope")
    key = forward_axis.lower().strip()
    if key not in FORWARD_AXES:
        raise ValueError(f"forward_axis must be one of {sorted(FORWARD_AXES)}")
    s.name = f"pod_{side}" if side != "unknown" else f"pod_{pod_id or 'phone'}"
    s.source = "phone_pod"
    s.device = f"{meta['device']} ({pod_id or meta.get('device_id', '')[:8]})"
    s.meta = dict(s.meta) | {"foot": side, "pod_id": pod_id, "forward_axis": key,
                             "forward_axis_vector": list(FORWARD_AXES[key]), "export": meta}
    return s

def read_hr_csv(path: str | Path) -> Stream:
    """A lone Sensor Logger HR file (bluetooth-data-hrs-*.csv) without its export folder.

    No phone motion comes with it, so it cannot be timed by the jump marker; it keeps
    its own UTC time (from `time`) and is aligned to other clocks by UTC only."""
    p = Path(path)
    hr = _read_csv(p)
    if hr is None or "heartRate_bpm" not in hr or "time" not in hr:
        raise ValueError(f"{p}: not a Sensor Logger heart-rate file (needs time and heartRate_bpm)")
    t0 = int(hr["time"].min())
    df = pd.DataFrame({"t_s": (hr["time"] - t0) / 1e9, "t_utc_ns": hr["time"],
                       "hr_bpm": hr["heartRate_bpm"].astype(float)}).sort_values("t_s").reset_index(drop=True)
    return Stream(name="hr_strap", kind="hr", data=df, units={"hr_bpm": "bpm"}, source="sensor_logger",
                  device="Bluetooth HR strap", position="strap (as worn)", role="hr", clock="hr_file",
                  nominal_hz=1.0, t0_utc_ns=t0, files=[p],
                  meta={"timing": "own UTC clock only (no export folder, no jump marker)"})
