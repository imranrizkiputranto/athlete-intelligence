"""Pseudonymise device and network identifiers in Sensor Logger exports for publishing (CTI-9).

Only identifiers change: phone device IDs, Bluetooth peripheral IDs (contents and file names), the
COROS strap's serial suffix, and the Apple Watch row and its RSSI-only file (dropped). Every sensor
sample, heart rate, timestamp, time zone, run note and RPE is copied unchanged. Originals are only read.

The real-ID mapping lives outside the repo (default Project/data/private/id-map.csv in Cowork) and is
never published. This file contains no real IDs.

Usage (from the repo root):
  uv run --with-requirements analysis/requirements.txt python tools/strip_identifiers.py map       # build the private map once
  uv run --with-requirements analysis/requirements.txt python tools/strip_identifiers.py strip     # clean, check, zip, report
  uv run --with-requirements analysis/requirements.txt python tools/strip_identifiers.py analyse   # Pipeline on original vs cleaned
  ... strip_identifiers.py reproduce <unzipped run folder> <published analysis JSON> <output JSON>   # anyone, from the release
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROJECT = Path.home() / "Documents/Cowork OS/Masters/Modules/Sensing and IoT/Project"
RAW = PROJECT / "data/raw"
MAP = PROJECT / "data/private/id-map.csv"
OUT = REPO / "data/publish"
ZIP_TIME = (2026, 12, 2, 0, 0, 0)          # fixed, so re-running gives the same checksums

# run_id -> (raw folder, relative to RAW). Add later runs here (CTI-21) and run again.
RUNS = {
    "2026-10-22_2024_easy-run-22-oct-2026": "Easy_Run_-_22_Oct_2026-2026-10-22_20-24-19",
    "2026-10-27_0653_threshold-2x15": "Threshold_Run_-_2x15_-2026-10-27_06-53-47",
    "2026-11-22_2008_test-run": "22-11-2026/Test Run",
    "2026-11-22_2014_foot-run": "22-11-2026/Foot Run",
    "2026-11-22_2048_shin-run": "22-11-2026/Shin Run",
    "2026-11-24_2102_steady-run": "24-11-2026",
    "2026-11-28_1523_walk-wifi": "28-11-2026/15-23-30",
    "2026-11-28_1530_walk-mobile-data": "28-11-2026/15-30-33",
    "2026-11-29_1751_tempo-run": "29-11-2026",
}
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
SECRETS = re.compile(rb"authorization|api_key|openrouter|phone_keys|sk-", re.I)
DROP_NAMES = {".DS_Store"}


def short(v: str) -> str:
    return (v[:4] + "…") if v else ""


def role_of(folder: Path) -> str:
    leaf = folder.name.lower()
    return "left_foot" if "left" in leaf else "right_foot" if "right" in leaf else "hr_phone"


def read_csv(p: Path) -> tuple[list[str], list[dict]]:
    with p.open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return r.fieldnames or [], list(r)


def load_map() -> dict[str, dict]:
    _, rows = read_csv(MAP)
    return {r["real_id"]: r for r in rows}


def cmd_map(force: bool) -> None:
    if MAP.exists() and not force:
        sys.exit(f"{MAP} exists; pass --force to rebuild it")
    found: dict[str, tuple[str, str]] = {}
    for rel in RUNS.values():
        for m in (RAW / rel).rglob("Metadata.csv"):
            _, rows = read_csv(m)
            found.setdefault(rows[0]["device id"], (role_of(m.parent), "phone"))
        for b in (RAW / rel).rglob("BluetoothMetadata.csv"):
            for r in read_csv(b)[1]:
                ps = "coros_strap" if "COROS" in r["name"] else "watch" if "Watch" in r["name"] else None
                if ps is None:
                    sys.exit(f"unknown Bluetooth device in {b}: add it to the map by hand")
                found.setdefault(r["id"], (ps, "bluetooth"))
    pseud = [p for p, _ in found.values()]
    if len(set(pseud)) != len(pseud):
        sys.exit("two real IDs would share a pseudonym; check the roles by hand")
    MAP.parent.mkdir(parents=True, exist_ok=True)
    with MAP.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["real_id", "pseudonym", "kind"])
        for real, (p, k) in sorted(found.items(), key=lambda x: x[1]):
            w.writerow([real, p, k])
    print(f"wrote {MAP}: {', '.join(sorted(pseud))}")


def n_lines(b: bytes) -> int:
    return b.count(b"\n") + (1 if b and not b.endswith(b"\n") else 0)


def clean_run(run_id: str, rel: str, idmap: dict[str, dict], manifest: list[dict]) -> Path:
    src, dst = RAW / rel, OUT / "raw" / run_id
    if dst.exists():
        shutil.rmtree(dst)
    watch = {k for k, v in idmap.items() if v["pseudonym"] == "watch"}

    def sub_ids(text: str) -> str:
        for real, v in idmap.items():
            text = text.replace(real, v["pseudonym"])
        return text

    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        relf = f.relative_to(src)
        row = {"run_id": run_id, "file": sub_ids(str(relf)), "action": "copied", "field": "", "old": "", "new": "",
               "rows_before": "", "rows_after": "", "sha256": ""}
        data = f.read_bytes()
        is_csv = f.suffix == ".csv"
        if is_csv:
            row["rows_before"] = n_lines(data) - 1 if data else 0
        if f.name in DROP_NAMES or any(w in f.name for w in watch):
            row["action"] = "dropped"
            row["field"] = "Apple Watch RSSI file" if any(w in f.name for w in watch) else "macOS folder file"
            manifest.append(row)
            continue
        new_name = sub_ids(f.name)
        changes: list[tuple[str, str, str]] = []
        if f.name == "Metadata.csv":
            fields, rows = read_csv(f)
            for r in rows:
                if r["device id"] in idmap:
                    changes.append(("device id", r["device id"], idmap[r["device id"]]["pseudonym"]))
                    r["device id"] = idmap[r["device id"]]["pseudonym"]
                s = sub_ids(r["sensors"])
                for m in UUID.findall(r["sensors"]):
                    changes.append(("sensors (Bluetooth file name)", m, idmap[m]["pseudonym"]))
                r["sensors"] = s
            data = _write_csv(fields, rows, data)
        elif f.name == "BluetoothMetadata.csv":
            fields, rows = read_csv(f)
            kept = []
            for r in rows:
                if r["id"] in watch:
                    changes.append(("row dropped (Apple Watch)", r["id"], ""))
                    continue
                for col in ("name", "localName"):
                    if r.get(col, "").startswith("COROS"):
                        stripped = re.sub(r"\s+[0-9A-F]{6}$", "", r[col])
                        if stripped != r[col]:
                            changes.append((f"{col} (serial suffix)", r[col], stripped))
                            r[col] = stripped
                changes.append(("id", r["id"], idmap[r["id"]]["pseudonym"]))
                r["id"] = idmap[r["id"]]["pseudonym"]
                kept.append(r)
            data = _write_csv(fields, kept, data)
        elif is_csv and UUID.search(data.decode("utf-8", "replace")[:4096]):
            fields, rows = read_csv(f)
            if "id" in fields:
                n = 0
                for r in rows:
                    if r["id"] in idmap:
                        old, r["id"] = r["id"], idmap[r["id"]]["pseudonym"]
                        n += 1
                changes.append((f"id ({n} rows)", old, idmap[old]["pseudonym"]))
                data = _write_csv(fields, rows, data)
        out = dst / relf.parent / new_name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        if is_csv:
            row["rows_after"] = n_lines(data) - 1 if data else 0
        row["sha256"] = hashlib.sha256(data).hexdigest()
        if new_name != f.name:
            manifest.append(row | {"action": "renamed", "field": "file name", "old": short(UUID.search(f.name).group(0)),
                                   "new": str(relf.parent / new_name)})
        for field, old, new in changes:
            manifest.append(row | {"action": "changed", "field": field, "old": short(old), "new": new})
        if new_name == f.name and not changes:
            manifest.append(row)
    return dst


def _write_csv(fields: list[str], rows: list[dict], original: bytes) -> bytes:
    buf = io.StringIO()
    nl = "\r\n" if b"\r\n" in original[:2000] else "\n"
    w = csv.DictWriter(buf, fieldnames=fields, lineterminator=nl)
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def scan(folder: Path, idmap: dict[str, dict]) -> list[str]:
    """Every real ID (full and first 8 characters) in names or contents, the first name, and secret patterns."""
    bad = []
    pats = [k.lower() for k in idmap] + [k[:8].lower() for k in idmap]
    for f in folder.rglob("*"):
        low = str(f.relative_to(folder)).lower()
        if any(p in low for p in pats):
            bad.append(f"real ID in file name: {f.relative_to(folder)}")
        if f.is_file():
            b = f.read_bytes().lower()
            if any(p.encode() in b for p in pats):
                bad.append(f"real ID in {f.relative_to(folder)}")
            if b"imran" in b:
                bad.append(f"first name in {f.relative_to(folder)}")
            if SECRETS.search(b):
                bad.append(f"secret pattern in {f.relative_to(folder)}")
    return bad


def zip_folder(folder: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(p for p in folder.rglob("*") if p.is_file()):
            zi = zipfile.ZipInfo(f"{folder.name}/{f.relative_to(folder)}", ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, f.read_bytes())


def write_sums() -> None:
    rel = OUT / "release"
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted(rel.glob("*.zip"))]
    (rel / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n")


def cmd_strip() -> None:
    idmap = load_map()
    manifest: list[dict] = []
    problems = []
    for run_id, rel in RUNS.items():
        dst = clean_run(run_id, rel, idmap, manifest)
        problems += [f"{run_id}: {p}" for p in scan(dst, idmap)]
        zip_folder(dst, OUT / "release" / f"{run_id}.zip")
        print(f"cleaned {run_id}")
    rel = OUT / "release"
    with (rel / "strip-manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(manifest[0]))
        w.writeheader()
        w.writerows(manifest)
    for m in manifest:     # sample files keep their row counts
        if m["action"] != "dropped" and m["rows_before"] != "" and m["rows_before"] != m["rows_after"] \
                and not m["file"].endswith("BluetoothMetadata.csv"):
            problems.append(f"{m['run_id']}: row count changed in {m['file']}")
    problems += [f"manifest: {p}" for p in scan(rel, idmap) if "strip-manifest" in p]
    write_sums()
    (OUT / "strip-summary.json").write_text(json.dumps({"problems": problems, "runs": list(RUNS)}, indent=1))
    print("problems:", problems or "none")
    write_report()


def cmd_analyse() -> None:
    sys.path.insert(0, str(REPO / "analysis"))
    from runpod.pipeline import analyse_run  # noqa: E402
    idmap = load_map()
    clock = {f"phone:{k[:8]}": f"phone:{v['pseudonym'][:8]}" for k, v in idmap.items()}
    out_dir = OUT / "analysis"
    out_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    for run_id, rel in RUNS.items():
        saved = REPO / f"data/processed/runs/{run_id}/{run_id}.analysis.json"
        old = json.loads(saved.read_text()) if saved.exists() else None
        a = run_args(RAW / rel, old)
        b = run_args(OUT / "raw" / run_id, old)
        ra = analyse_run(run_id=run_id, **a)
        rb = analyse_run(run_id=run_id, **b)
        sa = json.dumps(ra, sort_keys=True, ensure_ascii=False)
        for k, v in clock.items():
            sa = sa.replace(k, v)
        ra = json.loads(sa)
        diffs = [p for p in diff(ra, rb) if not p.startswith((".provenance", ".sources"))]
        same = {k: ra.get(k) == rb.get(k) for k in ("metrics", "findings", "llm_input", "flags")}
        results[run_id] = {"identical": same, "other_differences": diffs[:20], "n_metrics": len(rb.get("metrics") or [])}
        (out_dir / f"{run_id}.analysis.json").write_text(json.dumps(rb, indent=1, ensure_ascii=False))
        print(run_id, same, f"{len(diffs)} other differences")
    problems = scan(out_dir, idmap)
    zip_folder(out_dir, OUT / "release" / "analysis-outputs.zip")
    write_sums()
    (OUT / "analysis-compare.json").write_text(json.dumps({"runs": results, "problems": problems}, indent=1))
    print("problems:", problems or "none")
    write_report()


def write_report() -> None:
    """Fill the generated part of data/STRIPPING.md (between the report markers) from the manifest,
    the Pipeline comparison and the checksums."""
    md = REPO / "data/STRIPPING.md"
    rel = OUT / "release"
    _, man = read_csv(rel / "strip-manifest.csv")
    comp = json.loads((OUT / "analysis-compare.json").read_text()) if (OUT / "analysis-compare.json").exists() else {}
    sums = dict(reversed(l.split("  ")) for l in (rel / "SHA256SUMS.txt").read_text().split("\n") if l)
    lines = []
    for run_id in RUNS:
        rows = [m for m in man if m["run_id"] == run_id]
        z = rel / f"{run_id}.zip"
        lines += [f"### {run_id}", "",
                  f"Source `{RUNS[run_id]}`; zip {z.stat().st_size / 1e6:.1f} MB, SHA-256 `{sums.get(z.name, '?')}`; "
                  f"{sum(m['action'] == 'copied' for m in rows)} files copied byte for byte.", "",
                  "| File | Change | Field | Old | New | Rows before | Rows after |", "| :-- | :-- | :-- | :-- | :-- | --: | --: |"]
        for m in rows:
            if m["action"] != "copied":
                lines.append(f"| `{m['file']}` | {m['action']} | {m['field']} | {m['old']} | {m['new']} | "
                             f"{m['rows_before']} | {m['rows_after']} |")
        c = comp.get("runs", {}).get(run_id)
        if c:
            same = ", ".join(f"{k} {'identical' if v else 'DIFFERENT'}" for k, v in c["identical"].items())
            other = ", ".join(f"`{p}`" for p in c["other_differences"]) or "none"
            lines += ["", f"Pipeline, original vs cleaned: {same}; {c['n_metrics']} metrics. Other differences "
                          f"(besides provenance and sources): {other}."]
        lines.append("")
    a = rel / "analysis-outputs.zip"
    if a.exists():
        lines += [f"**Analysis outputs** (`analysis-outputs.zip`, from the cleaned copies): {a.stat().st_size / 1e6:.2f} MB, "
                  f"SHA-256 `{sums.get(a.name, '?')}`.", ""]
    text = md.read_text()
    start, end = "<!-- report:start -->", "<!-- report:end -->"
    md.write_text(text[:text.index(start) + len(start)] + "\n\n" + "\n".join(lines) + "\n" + text[text.index(end):])


def run_args(root: Path, old: dict | None) -> dict:
    notes = {}
    if old:
        r = old["run"]
        notes = {"session_type": r["session"]["type"], "surface": r["session"]["surface"],
                 "speed_schedule": r["session"]["speed_schedule"], "notes": r["notes"], "rpe": r["rpe"]}
        ph = next((s for s in old["sources"] if s["stream"] == "phone_imu"), None)
        if ph:
            notes["phone_position"] = ph["position"]
        notes = {k: v for k, v in notes.items() if v not in (None, "", [])}
    subs = {role_of(d): d for d in root.iterdir() if d.is_dir()}
    if not {"left_foot", "right_foot"} <= set(subs):
        return {"phone_export_dirs": [root], "run_notes": notes}
    pods = []
    for side, key in (("left", "left_foot"), ("right", "right_foot")):
        src = next((s for s in (old or {}).get("sources", []) if s["stream"] == f"pod_{side}"), {})
        axis = ((old or {}).get("gait", {}).get(side, {}).get("calibration", {}).get("mount_forward_axis")) or "+y"
        pods.append({"path": str(subs[key]), "foot": side[0].upper(), "pod_id": f"phone{side[0].upper()}",
                     "forward_axis": axis, "position": src.get("position", "foot")})
    return {"pod_files": pods, "hr_files": [{"path": str(subs["hr_phone"])}], "run_notes": notes}


def diff(x, y, p=""):
    if isinstance(x, dict) and isinstance(y, dict):
        for k in sorted(set(x) | set(y)):
            yield from diff(x.get(k), y.get(k), f"{p}.{k}")
    elif isinstance(x, list) and isinstance(y, list) and len(x) == len(y):
        for i, (u, v) in enumerate(zip(x, y)):
            yield from diff(u, v, f"{p}[{i}]")
    elif x != y:
        yield p


def cmd_reproduce(folder: str, published: str, out: str) -> None:
    """Re-run the Pipeline on one unzipped run with the set-up recorded in its published analysis JSON
    (run notes, RPE, which folder is which foot, the foot phones' forward axis)."""
    sys.path.insert(0, str(REPO / "analysis"))
    from runpod.pipeline import analyse_run  # noqa: E402
    old = json.loads(Path(published).read_text())
    new = analyse_run(run_id=old["run_id"], **run_args(Path(folder), old))
    Path(out).write_text(json.dumps(new, indent=1, ensure_ascii=False))
    same = {k: old.get(k) == new.get(k) for k in ("metrics", "findings", "llm_input", "flags")}
    print(f"wrote {out}; same as published: {same}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["map", "strip", "analyse", "reproduce"])
    ap.add_argument("args", nargs="*", help="reproduce: <run folder> <published analysis JSON> <output JSON>")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.command == "reproduce":
        cmd_reproduce(*a.args)
    else:
        {"map": lambda: cmd_map(a.force), "strip": cmd_strip, "analyse": cmd_analyse}[a.command]()
