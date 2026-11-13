"""Zipped Sensor Logger exports and lone HR files, as the server stores uploads.

Written by Claude Code (AI), 2026-11-13. See docs/ai-use.md.
"""

import zipfile

import pytest

from runpod.pipeline import analyse_run
from runpod.readers.archive import UnsafeArchive, extract_export
from conftest import make_sensor_logger_export


def _zip(folder, zpath, prefix=""):
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for p in folder.iterdir():
            z.write(p, f"{prefix}{p.name}")
    return zpath


@pytest.mark.parametrize("prefix", ["", "Threshold_Run-2026-10-27_06-53-47/"])
def test_zipped_export_flat_or_in_a_folder(tmp_path, cfg, prefix):
    exp = make_sensor_logger_export(tmp_path / "export")
    z = _zip(exp, tmp_path / "upload.zip", prefix)
    out = analyse_run(hr_files=[{"path": str(z)}], config=cfg)       # the server's call
    names = {s["stream"] for s in out["sources"]}
    assert names == {"phone_imu", "hr_strap"}
    assert any(i["file"] == "upload.zip" for i in out["provenance"]["inputs"])
    assert out["quality"]["streams"]["hr_strap"]["samples"] == 20


def test_zip_with_path_escape_is_refused(tmp_path):
    z = tmp_path / "bad.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../escape.csv", "x")
        zf.writestr("Metadata.csv", "x")
    with pytest.raises(UnsafeArchive):
        extract_export(z, tmp_path / "out", 10_000_000)
    assert not (tmp_path / "escape.csv").exists()


def test_zip_over_size_limit_is_refused(tmp_path):
    z = tmp_path / "big.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Metadata.csv", "0" * 2_000_000)                  # compresses to almost nothing
    with pytest.raises(UnsafeArchive):
        extract_export(z, tmp_path / "out", 1_000_000)


def test_zip_without_metadata_is_refused(tmp_path):
    z = tmp_path / "other.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("notes.txt", "hello")
    with pytest.raises(ValueError, match="Metadata.csv"):
        extract_export(z, tmp_path / "out", 1_000_000)


def test_lone_hr_csv(tmp_path, cfg):
    exp = make_sensor_logger_export(tmp_path / "export")
    lone = tmp_path / "hr_only.csv"
    lone.write_bytes((exp / "bluetooth-data-hrs-aaaa-bbbb.csv").read_bytes())
    out = analyse_run(hr_files=[{"path": str(lone)}], config=cfg)
    assert [s["stream"] for s in out["sources"]] == ["hr_strap"]
    assert out["sync"]["status"] == "not_computed"                     # nothing carries a marker
    assert out["quality"]["streams"]["hr_strap"]["samples"] == 20
