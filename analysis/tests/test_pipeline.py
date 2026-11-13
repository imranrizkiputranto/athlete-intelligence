"""End to end: analyse_run output follows the contract; real runs when available.

Written by Claude Code (AI), 2026-11-13.
"""

import json

import pytest

from runpod.__main__ import main
from runpod.pipeline import CONTRACT, analyse_run
from conftest import make_pod_bin, make_sensor_logger_export

TOP_KEYS = {"contract", "run_id", "provenance", "run", "sources", "quality", "sync", "segments", "metrics",
            "relationships", "session_impact", "findings", "llm_input", "figures"}


def test_phone_only_run(tmp_path, cfg):
    exp = make_sensor_logger_export(tmp_path / "Threshold_Run_-2026-10-27_06-53-47")
    out = analyse_run(phone_export_dirs=[exp], run_notes={"rpe": 6, "phone_position": "thigh pocket"},
                      label="threshold 2x15", config=cfg)
    assert TOP_KEYS <= set(out) and out["contract"] == CONTRACT
    assert out["run_id"] == "2026-10-27_0653_threshold-2x15"
    assert "phone_not_foot" in out["quality"]["caveats"]
    assert out["run"]["session_load_au"] == round(6 * out["run"]["duration_min"])
    assert out["provenance"]["config_sha256"] == cfg.sha256
    assert all(len(i["sha256"]) == 64 for i in out["provenance"]["inputs"])
    assert out["sync"]["status"] in ("ok", "caveat", "not_computed")
    json.dumps(out)                                     # serialisable


def test_server_style_call_with_pod_and_hr_file(tmp_path, cfg):
    """The server passes HR files; one inside a Sensor Logger export pulls in the whole export."""
    exp = make_sensor_logger_export(tmp_path / "export")
    pod = make_pod_bin(tmp_path / "RUN0001.BIN")
    out = analyse_run(pod_files=[{"path": str(pod), "pod_id": "pod1", "foot": "L"}],
                      hr_files=[{"path": str(exp / "bluetooth-data-hrs-aaaa-bbbb.csv")}], config=cfg)
    roles = {s["stream"]: s["role"] for s in out["sources"]}
    assert roles == {"pod_left": "movement_primary", "phone_imu": "marker_only", "hr_strap": "hr"}
    assert "phone_not_foot" not in out["quality"]["caveats"]
    assert any(i["file"] == "RUN0001.BIN" and "crc32" in i for i in out["provenance"]["inputs"])


def test_cli_writes_json(tmp_path):
    exp = make_sensor_logger_export(tmp_path / "Easy_Run-2026-10-22_20-24-19")
    main(["run", str(exp), "--rpe", "4", "--out", str(tmp_path / "out")])
    files = list((tmp_path / "out").rglob("*.analysis.json"))
    assert len(files) == 1 and json.loads(files[0].read_text())["run"]["rpe"] == 4


@pytest.mark.parametrize("folder, samples, hr", [
    ("Threshold_Run_-_2x15_-2026-10-27_06-53-47", 246279, 2475),
    ("Easy_Run_-_22_Oct_2026-2026-10-22_20-24-19", 334091, None),
])
def test_real_sensor_logger_runs(raw_dir, cfg, folder, samples, hr):
    out = analyse_run(phone_export_dirs=[raw_dir / folder], config=cfg)
    q = out["quality"]["streams"]
    assert q["phone_imu"]["samples"] == samples
    assert q["phone_imu"]["gaps"]["count"] == 0
    assert all(v for v in q["phone_imu"]["reader_checks"].values() if isinstance(v, bool))
    if hr:
        assert q["hr_strap"]["samples"] == hr and q["hr_strap"]["out_of_range"] == 0
    else:
        assert "no_hr" in out["quality"]["caveats"]
    # both runs show three flight->landing cycles after standing still, at the start and the end
    mk = out["sync"]["markers"]["phone_imu"]
    assert mk["start"] is not None and mk["end"] is not None
    assert all(f < 3.0 for f in mk["end"]["flight_min_ms2"])
