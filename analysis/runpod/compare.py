"""Across-run summary for RQ3: per run, the fatigue markers next to session RPE x minutes.

Reads every <run_id>.analysis.json under a folder and writes one row per run (CSV and a
Markdown table). Descriptive only: with the expected 3 to 5 runs there is no significance
testing (project log S2, RQ3). Usage, from analysis/:
    python3 -m runpod compare [../data/processed/runs] [--out ../data/processed/summary] [--exclude RUN_ID ...]

Written by Claude Code (AI), 2026-11-14.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

COLUMNS = [  # (column, metric id or run field, unit)
    ("date", "run.date_local", ""),
    ("session", "run.session.type", ""),
    ("rpe", "run.rpe", ""),
    ("duration_min", "run.duration_min", "min"),
    ("session_load_au", "run.session_load_au", "AU"),
    ("contact_late_vs_early_left_pct", "contact_time_ms.late_vs_early.left", "%"),
    ("contact_late_vs_early_right_pct", "contact_time_ms.late_vs_early.right", "%"),
    ("asymmetry_change_pp", "contact_time_asymmetry.late_vs_early.both", "pp"),
    ("hr_late_vs_early_bpm", "hr_mean_bpm.late_vs_early.both", "bpm"),
    ("hr_drift_steady_bpm_per_min", "hr_drift_bpm_per_min.steady.both", "bpm/min"),
    ("cadence_late_vs_early_pct", "cadence_spm.late_vs_early.both", "%"),
    ("matched_by", "segmentation.windows.matched_by", ""),
    ("movement_source", "movement", ""),
    ("pipeline_version", "provenance.pipeline_version", ""),
    ("git_commit", "provenance.git_commit", ""),
]


def _get(d: dict, path: str):
    for k in path.split("."):
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def summarise(folder: Path, exclude: tuple[str, ...] = ()) -> pd.DataFrame:
    """One row per run; `exclude` lists run IDs to leave out (e.g. a superseded output kept on disk)."""
    rows = []
    for f in sorted(folder.rglob("*.analysis.json")):
        a = json.loads(f.read_text())
        if a.get("run_id") in exclude:
            continue
        M = {m["id"]: m for m in a.get("metrics", [])}
        row = {"run_id": a.get("run_id")}
        for col, key, _ in COLUMNS:
            if key == "movement":
                srcs = {x.get("source") for x in a.get("sources", []) if isinstance(x, dict)}
                gait = a.get("stages", {}).get("gait") == "done"
                row[col] = ("foot phones" if gait and "phone_pod" in srcs else "foot pods" if gait
                            else "phone")
            elif key in M:
                m = M[key]
                row[col] = m["value"] if m["status"] in ("ok", "caveat") else None
            else:
                row[col] = _get(a, key)
        rows.append(row)
    return pd.DataFrame(rows).sort_values("date") if rows else pd.DataFrame()


def write(df: pd.DataFrame, out: Path) -> tuple[Path, Path]:
    out.mkdir(parents=True, exist_ok=True)
    csv, md = out / "runs_summary.csv", out / "runs_summary.md"
    df.to_csv(csv, index=False)
    units = {c: u for c, _, u in COLUMNS}
    head = "| " + " | ".join(f"{c} ({units[c]})" if units.get(c) else c for c in df.columns) + " |"
    sep = "| " + " | ".join("---" for _ in df.columns) + " |"
    body = ["| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    md.write_text("\n".join([head, sep, *body]) + "\n\nDescriptive only (RQ3): no significance testing.\n")
    return csv, md
