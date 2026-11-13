"""Read one pod run into a Stream.

Accepts either the binary run file (RUNnnnn.BIN, decoded with Firmware's
runpod.decode) or the decoded samples table (.parquet or .csv) with its sibling
.meta.json, as defined in docs/contracts/pod-data-file.md sections 6 and 7.
Units: m/s^2 (gravity included) and rad/s, IMU axes, no calibration applied.

Written by Claude Code (AI), 2026-11-13. See docs/ai-use.md.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

from ..config import Config
from ..streams import Stream

G = 9.80665


def _meta_path(path: Path) -> Path:
    return path.with_name(path.name.rsplit(".", 1)[0] + ".meta.json")


def read_pod(path: str | Path, config: Config, *, pod_id: str | None = None, foot: str | None = None,
             position: str | None = None) -> Stream:
    path = Path(path)
    suffix = path.suffix.lower()
    meta: dict = {}
    if suffix == ".bin":
        from ..decode import decode, summarise
        header, df = decode(path)
        meta = {"header": header, "decode_summary": summarise(header, df), "complete": None,
                "footer": None, "note": "decoded from BIN by runpod.decode; footer not read by this decoder version"}
        df = df.rename(columns={"t_us": "t_device_us"})
        pod_id = pod_id or header.get("pod_id") or path.stem
        foot = foot or header.get("foot")
        t0 = header.get("start_unix") or 0
        t0_ns = int(t0 * 1e9) if t0 else None
        files = [path]
    elif suffix in (".parquet", ".csv"):
        df = pd.read_parquet(path) if suffix == ".parquet" else pd.read_csv(path)
        mp = _meta_path(path)
        files = [path]
        if mp.is_file():
            meta = json.loads(mp.read_text())
            files.append(mp)
        pod_id = pod_id or meta.get("pod_id") or path.stem
        foot = foot or meta.get("foot")
        t0_ns = None
        if meta.get("start_utc"):
            t0_ns = int(pd.Timestamp(meta["start_utc"]).value)
    else:
        raise ValueError(f"{path}: not a pod run file (.BIN, .parquet or .csv)")

    foot = (foot or "U").upper()[:1]
    keep = ["t_s"] + [c for c in ("ax", "ay", "az", "gx", "gy", "gz", "t_device_us") if c in df.columns]
    df = df[keep].sort_values("t_s").reset_index(drop=True)
    side = {"L": "left", "R": "right"}.get(foot, "unknown")
    acc_fs = config["pod"]["accel_full_scale_g"] * G
    gyro_fs = math.radians(config["pod"]["gyro_full_scale_dps"])
    return Stream(
        name=f"pod_{side}" if side != "unknown" else f"pod_{pod_id}", kind="imu", data=df,
        units={**{c: "m/s^2" for c in ("ax", "ay", "az")}, **{c: "rad/s" for c in ("gx", "gy", "gz")}},
        source="pod", device=str(pod_id), position=position or f"{side} shoe, lace area",
        role="movement_primary", clock=f"pod:{pod_id}",
        nominal_hz=float(meta.get("sample_hz") or meta.get("header", {}).get("sample_hz") or 500),
        full_scale={"acc": acc_fs, "gyro": gyro_fs}, t0_utc_ns=t0_ns, files=files, meta=meta)
