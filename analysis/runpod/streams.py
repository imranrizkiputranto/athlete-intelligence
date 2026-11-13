"""The one internal format every reader produces.

A Stream is a table with a time column `t_s` (seconds on the stream's own clock)
plus value columns, and metadata saying what the values are, in which units,
from which device, worn where, and what the stream is used for.

Written by Claude Code (AI), 2026-11-13. See docs/ai-use.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

ROLES = ("movement_primary", "movement_fallback", "hr", "marker_only")


@dataclass
class Stream:
    name: str                       # e.g. "phone_imu", "hr_strap", "pod_left"
    kind: str                       # "imu" or "hr"
    data: pd.DataFrame              # t_s + value columns
    units: dict[str, str]           # column -> unit, e.g. {"ax": "m/s^2"}
    source: str                     # "sensor_logger" or "pod"
    device: str                     # e.g. "iPhone 13", "COROS HR strap", "pod1"
    position: str                   # body position, free text ("thigh pocket", "left shoe, lace area")
    role: str                       # one of ROLES
    clock: str                      # streams with the same clock share a time base, e.g. "phone"
    nominal_hz: float | None = None
    full_scale: dict[str, float] = field(default_factory=dict)   # column group -> |max| in units
    t0_utc_ns: int | None = None    # UTC time of t_s = 0, if known
    files: list[Path] = field(default_factory=list)
    meta: dict = field(default_factory=dict)                      # reader-specific extras
    checks: dict = field(default_factory=dict)                    # reader-level checks (units etc.)

    def __post_init__(self) -> None:
        if self.role not in ROLES:
            raise ValueError(f"unknown role {self.role!r}")
        if "t_s" not in self.data.columns:
            raise ValueError(f"stream {self.name}: no t_s column")

    @property
    def value_columns(self) -> list[str]:
        return [c for c in self.data.columns if c not in ("t_s", "t_utc_ns")]

    @property
    def is_foot_mounted(self) -> bool:
        p = self.position.lower()
        return "shoe" in p or "foot" in p
