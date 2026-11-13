"""Adapter between the server and the Pipeline (analysis/runpod).

PIPELINE_MODE=fixture: returns server/fixtures/example-analysis.json (marked as a
fixture) so the upload, storage and dashboard path can be tested before the
Pipeline exists.

PIPELINE_MODE=runpod: calls the Pipeline. Proposed interface, to agree with the
Pipeline thread in docs/contracts/analysis-output.md:

    from runpod.pipeline import analyse_run
    analysis: dict = analyse_run(pod_files=[{"path", "pod_id", "foot"}...],
                                 hr_files=[{"path"}...])

Runs in a worker thread (blocking, CPU-bound).
"""

import copy
import json
import sys
from pathlib import Path

from .config import REPO_ROOT, SERVER_DIR, settings

FIXTURE = SERVER_DIR / "fixtures" / "example-analysis.json"


def analyse(run: dict, pod_files: list[dict], hr_files: list[dict]) -> tuple[dict, str]:
    """Return (analysis JSON, source label)."""
    if settings.pipeline_mode == "runpod":
        analysis_dir = str(REPO_ROOT / "analysis")
        if analysis_dir not in sys.path:
            sys.path.insert(0, analysis_dir)
        from runpod.pipeline import analyse_run  # type: ignore[import-not-found]

        result = analyse_run(
            pod_files=[{"path": str(Path(f["path"])), "pod_id": f["pod_id"], "foot": f.get("foot")} for f in pod_files],
            hr_files=[{"path": str(Path(f["path"]))} for f in hr_files],
        )
        return result, "runpod"

    analysis = copy.deepcopy(json.loads(FIXTURE.read_text()))
    analysis.setdefault("run", {})["pods"] = sorted({f["pod_id"] for f in pod_files})
    analysis["run"]["hr_files"] = len(hr_files)
    return analysis, "fixture"
