"""Unpack a zipped Sensor Logger export safely, for reading.

The server stores the dashboard upload as it arrives (.zip or .csv; upload.md).
Safety (the file comes from an upload): members with absolute paths or `..` are
refused, and the total uncompressed size is capped (max_unzipped_mb in the config),
so a malformed or hostile archive cannot write outside the temporary folder or fill
the disk. The archive itself is never modified.

Written by Claude Code (AI), 2026-11-13. See docs/ai-use.md.
"""

from __future__ import annotations

import zipfile
from pathlib import Path, PurePosixPath


class UnsafeArchive(ValueError):
    pass


def extract_export(zip_path: str | Path, dest: Path, max_bytes: int) -> Path:
    """Extract into dest and return the folder that holds Metadata.csv."""
    with zipfile.ZipFile(zip_path) as z:
        members = [m for m in z.infolist() if not m.is_dir()]
        total = sum(m.file_size for m in members)
        if total > max_bytes:
            raise UnsafeArchive(f"{zip_path}: unzips to {total / 1e6:.0f} MB, above the {max_bytes / 1e6:.0f} MB limit")
        for m in members:
            p = PurePosixPath(m.filename)
            if p.is_absolute() or ".." in p.parts or m.filename.startswith(("/", "\\")):
                raise UnsafeArchive(f"{zip_path}: unsafe member path {m.filename!r}")
        root = dest.resolve()
        for m in members:
            target = (dest / m.filename).resolve()
            if root not in target.parents:
                raise UnsafeArchive(f"{zip_path}: member escapes the folder: {m.filename!r}")
            # skip macOS resource forks that some zip tools add
            if "__MACOSX" in PurePosixPath(m.filename).parts:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as src, open(target, "wb") as out:
                out.write(src.read())
    found = sorted(p.parent for p in dest.rglob("Metadata.csv"))
    if not found:
        raise ValueError(f"{zip_path}: no Metadata.csv inside, not a Sensor Logger export")
    if len(found) > 1:
        raise ValueError(f"{zip_path}: contains {len(found)} Sensor Logger exports; upload one run per file")
    return found[0]
