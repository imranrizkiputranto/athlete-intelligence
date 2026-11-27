"""Phone roles in a three-phone run, and how each becomes a Pipeline input.

Design since 23 Nov: two iPhones on the feet (armbands laced in, top edge towards the toes)
and one phone in the right thigh pocket recording the heart-rate strap. Every phone's
Sensor Logger export is stored in the `hr_files` collection with a `role`:

    left   -> analyse_run(pod_files=[{..., foot "L", forward_axis "+y"}])
    right  -> analyse_run(pod_files=[{..., foot "R", forward_axis "+y"}])
    hr     -> analyse_run(hr_files=[...])   (also the only role before 26 Nov: no role = hr)

The same mapping serves the manual three-slot upload (CTI-7) and, later, the device-to-role
registry for streamed runs (CTI-18). Pipeline convention: analysis/README.md and the
analysis-output contract change log, 22 Nov.
"""

from pathlib import Path

from .config import settings

ROLES = ("left", "right", "hr")
# Where a "foot" phone was worn. The Pipeline's gait method (Falbriard 2018) needs the foot; on
# the shin it is skipped (22 Nov Shin Run: phones on the front shins, pointing down).
MOUNTS = {"foot": "{side} foot (phone in armband)", "shin": "{side} front shin (phone pointing down)"}
FOOT = {"left": "L", "right": "R"}
LABEL = {"left": "Left foot", "right": "Right foot", "hr": "HR phone"}


def role_of(f: dict) -> str:
    return f.get("role") or "hr"


def foot_phone_input(f: dict) -> dict:
    side = role_of(f)
    return {"path": str(Path(f["path"])), "foot": FOOT[side], "pod_id": f"phone{FOOT[side]}",
            "forward_axis": settings.foot_phone_forward_axis,
            "position": MOUNTS[f.get("mount") or "foot"].format(side=side)}


def pipeline_inputs(phone_files: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split stored phone exports into (foot-phone pod_files, hr_files) for analyse_run."""
    pods = [foot_phone_input(f) for f in phone_files if role_of(f) in FOOT]
    pods.sort(key=lambda p: p["foot"])                      # L before R, stable across runs
    hr = [{"path": str(Path(f["path"]))} for f in phone_files if role_of(f) == "hr"]
    return pods, hr
