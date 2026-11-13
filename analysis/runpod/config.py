"""Load the pipeline configuration (analysis/config/pipeline.toml) and its hash.

Written by Claude Code (AI), 2026-11-13. See docs/ai-use.md.
"""

from __future__ import annotations

import hashlib
import tomllib
from dataclasses import dataclass
from pathlib import Path

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = ANALYSIS_DIR.parent
DEFAULT_CONFIG = ANALYSIS_DIR / "config" / "pipeline.toml"


@dataclass(frozen=True)
class Config:
    path: Path
    sha256: str
    values: dict

    def __getitem__(self, key: str) -> dict:
        return self.values[key]


def load_config(path: str | Path | None = None) -> Config:
    p = Path(path) if path else DEFAULT_CONFIG
    raw = p.read_bytes()
    return Config(path=p, sha256=hashlib.sha256(raw).hexdigest(), values=tomllib.loads(raw.decode("utf-8")))
