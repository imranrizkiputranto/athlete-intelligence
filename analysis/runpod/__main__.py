"""Command line: python -m runpod run <run folder> [options]  (run from analysis/).

<run folder> is a Sensor Logger export (folder with Metadata.csv, or its .zip), or a
folder holding pod files (*.BIN, or *.parquet/*.csv with .meta.json) and/or Sensor
Logger exports (subfolders or .zip files). Raw folders are only read, never written.

Written by Claude Code (AI), 2026-11-13.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from .config import REPO_ROOT, load_config
from .pipeline import analyse_run
from .readers import is_sensor_logger_export


def _find_inputs(folder: Path) -> tuple[list[dict], list[Path]]:
    if folder.is_file() and folder.suffix.lower() == ".zip":
        return [], [folder]
    if is_sensor_logger_export(folder):
        return [], [folder]
    pods, exports = [], []
    for p in sorted(folder.iterdir()):
        if (p.is_dir() and is_sensor_logger_export(p)) or p.suffix.lower() == ".zip":
            exports.append(p)
        elif p.suffix.upper() == ".BIN" or (p.suffix in (".parquet", ".csv")
                                              and p.with_name(p.stem + ".meta.json").is_file()):
            pods.append({"path": str(p)})
    return pods, exports


def _default_label(folder: Path) -> str:
    # "Threshold_Run_-_2x15_-2026-10-27_06-53-47" -> "Threshold_Run_-_2x15"
    name = folder.stem if folder.suffix.lower() == ".zip" else folder.name
    return re.sub(r"[-_]*\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$", "", name) or name


def _summary(result: dict) -> str:
    lines = [f"run_id: {result['run_id']}  ({result['run']['duration_min']} min)"]
    for name, q in result["quality"]["streams"].items():
        bits = [f"{q['samples']} samples"]
        if "measured_hz" in q:
            bits.append(f"{q['measured_hz']} Hz")
        if "gaps" in q:
            bits.append(f"gaps {q['gaps']['count']}")
        if "samples_kept_pct" in q:
            bits.append(f"kept {q['samples_kept_pct']}%")
        bits.append(q["status"] + (f" {q['caveats']}" if q["caveats"] else ""))
        lines.append(f"  {name:10s} " + ", ".join(bits))
    lines.append(f"caveats: {result['quality']['caveats']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m runpod")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="analyse one run folder")
    r.add_argument("folder", type=Path)
    r.add_argument("--notes", type=Path, help="run_notes.json (session_type, surface, rpe, speed_schedule, ...)")
    r.add_argument("--rpe", type=float, help="session RPE (overrides the notes)")
    r.add_argument("--phone-position", help='where the phone was carried, e.g. "thigh pocket (compression tights)"')
    r.add_argument("--run-id")
    r.add_argument("--config", type=Path)
    r.add_argument("--out", type=Path, help="output folder (default from config: data/processed/runs)")
    c = sub.add_parser("compare", help="one row per analysed run (RQ3 summary)")
    c.add_argument("folder", type=Path, nargs="?")
    c.add_argument("--out", type=Path)
    c.add_argument("--exclude", action="append", default=[], help="run ID to leave out (repeatable)")
    args = ap.parse_args(argv)
    if args.cmd == "compare":
        from .compare import summarise, write
        folder = args.folder or (REPO_ROOT / load_config()["output"]["out_dir"])
        df = summarise(folder, tuple(args.exclude))
        csv, md = write(df, args.out or (REPO_ROOT / "data" / "processed" / "summary"))
        print(md.read_text())
        print(f"wrote {csv} and {md}")
        return

    cfg = load_config(args.config)
    notes = json.loads(args.notes.read_text()) if args.notes else {}
    if args.rpe is not None:
        notes["rpe"] = args.rpe
    if args.phone_position:
        notes["phone_position"] = args.phone_position

    folder = args.folder.resolve()
    pods, exports = _find_inputs(folder)
    result = analyse_run(pod_files=pods, phone_export_dirs=exports, run_notes=notes, run_id=args.run_id,
                         label=notes.get("session_type") or _default_label(folder), config=cfg)

    out_root = args.out or (REPO_ROOT / cfg["output"]["out_dir"])
    out_dir = Path(out_root) / result["run_id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{result['run_id']}.analysis.json"
    out_file.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(_summary(result))
    print(f"wrote {out_file}")


if __name__ == "__main__":
    main()
