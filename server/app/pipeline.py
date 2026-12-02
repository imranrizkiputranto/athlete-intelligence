"""Adapter between the server and the Pipeline (analysis/runpod), per docs/contracts/analysis-output.md.

PIPELINE_MODE=runpod (default): calls
    runpod.pipeline.analyse_run(pod_files=[{path, pod_id, foot, position}], hr_files=[{path}],
                                run_notes={...}, run_id=..., label=...)
Phone exports (the `hr_files` collection) carry a role (app/roles.py): left and right foot
phones go in pod_files with foot and forward_axis, the HR phone in hr_files. Zips are unpacked
by the Pipeline.

PIPELINE_MODE=fixture: returns server/fixtures/example-analysis.json, an invented,
contract-shaped example used by the tests (no real data).

Runs in a worker thread (blocking, CPU-bound).
"""

import copy
import json
import sys
from pathlib import Path

from .config import REPO_ROOT, SERVER_DIR, settings
from .roles import pipeline_inputs

FIXTURE = SERVER_DIR / "fixtures" / "example-analysis.json"
KNOWN_CONTRACTS = {"analysis-output v0.1"}  # contract section 8: reject versions we do not know
FOOT_NAMES = {"L": "left", "R": "right"}


class UnknownContract(ValueError):
    pass


def run_notes(run: dict) -> dict:
    """Run notes for the Pipeline (contract section 9): entered notes plus the RPE."""
    notes = {k: v for k, v in (run.get("run_notes") or {}).items() if v not in (None, "", [])}
    rpe = run.get("rpe") or {}
    if rpe.get("rpe") is not None:
        notes["rpe"] = rpe["rpe"]
    if rpe.get("note") and not notes.get("notes"):
        notes["notes"] = rpe["note"]
    return notes


def pod_foot(f: dict) -> str | None:
    """Foot from the file header (format v3), else from POD_FEET (e.g. pod1 = R)."""
    foot = (f.get("header") or {}).get("foot") or f.get("foot")
    if foot in FOOT_NAMES:
        return foot
    return settings.pod_foot_map().get(f["pod_id"])


def check_contract(analysis: dict) -> None:
    version = analysis.get("contract")
    if version not in KNOWN_CONTRACTS:
        raise UnknownContract(f"analysis contract {version!r} not supported (known: {sorted(KNOWN_CONTRACTS)})")


def analyse(run: dict, pod_files: list[dict], hr_files: list[dict],
            load_history: dict | None = None) -> tuple[dict, str]:
    """Return (analysis JSON, source label). load_history: {"this_week", "previous_weeks"} in AU
    (services.load_history; Pipeline 0.8.0 high_weekly_load)."""
    notes = run_notes(run)
    if settings.pipeline_mode == "runpod":
        analysis_dir = str(REPO_ROOT / "analysis")
        if analysis_dir not in sys.path:
            sys.path.insert(0, analysis_dir)
        from runpod.pipeline import analyse_run  # type: ignore[import-not-found]

        pods = []
        for f in pod_files:
            foot = pod_foot(f)
            pods.append({"path": str(Path(f["path"])), "pod_id": f["pod_id"], "foot": foot,
                         "position": f"{FOOT_NAMES[foot]} shoe, lace area" if foot else "shoe, side unknown"})
        foot_phones, hr = pipeline_inputs(hr_files)
        result = analyse_run(pod_files=pods + foot_phones, hr_files=hr,
                             run_notes=notes, run_id=run["_id"], label=notes.get("session_type") or "run",
                             load_history=load_history or None)
        check_contract(result)
        return result, "runpod"

    analysis = copy.deepcopy(json.loads(FIXTURE.read_text()))
    analysis["run_id"] = run["_id"]
    analysis["run"]["rpe"] = notes.get("rpe")
    analysis["run"]["session_load_au"] = (round(notes["rpe"] * analysis["run"]["duration_min"])
                                          if notes.get("rpe") is not None else None)
    check_contract(analysis)
    return analysis, "fixture"
