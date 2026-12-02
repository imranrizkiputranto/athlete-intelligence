"""Run the pipeline on one run and build the analysis JSON (docs/contracts/analysis-output.md).

Stages: 1 readers, 2 quality, 3 sync, 4 segments, 6 cadence and heart-rate metrics,
7 findings and llm_input. Not built yet: 5 gait events (contact time, asymmetry,
foot-strike angle; need pod data) and the contact-time vs HR cross-correlation.
Missing parts appear with status "not_computed" so the structure is stable.

Entry point used by the server (server/app/pipeline.py):
    analyse_run(pod_files=[{"path", "pod_id", "foot"}...], hr_files=[{"path"}...])
Extended (proposed in analysis-output.md, open question 2):
    analyse_run(..., phone_export_dirs=[path...], run_notes={...})
An hr_files path inside a Sensor Logger export is read as the whole export.
"""

from __future__ import annotations

import hashlib
import platform
import re
import subprocess
import tempfile
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__
from .config import REPO_ROOT, Config, load_config
from .cadence import cadence_series, running_mask
from .findings import build_findings, build_llm_input
from .flags import build_flags
from .gait import detect_steps, find_static
from .relationships import contact_vs_hr
from .metrics import compute_metrics
from .quality import check_stream
from .segments import segment_run
from .sync import synchronise
from .readers import is_sensor_logger_export, read_pod, read_sensor_logger, read_sensor_logger_pod
from .readers.archive import extract_export
from .readers.sensorlogger import read_hr_csv
from .streams import Stream

CONTRACT = "analysis-output v0.1"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _crc32(path: Path) -> str:
    c = 0
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            c = zlib.crc32(block, c)
    return f"{c & 0xFFFFFFFF:08x}"


def _git() -> dict:
    try:
        commit = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"],
                                capture_output=True, text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "-C", str(REPO_ROOT), "status", "--porcelain", "--", "analysis"],
                                    capture_output=True, text=True, check=True).stdout.strip())
        return {"git_commit": commit, "git_dirty": dirty}
    except (OSError, subprocess.CalledProcessError):
        return {"git_commit": None, "git_dirty": None}


def _provenance(config: Config, files: list[Path]) -> dict:
    import scipy  # noqa: F401  (version recorded; used by later stages)
    inputs = []
    for p in sorted(set(files)):
        entry = {"file": p.name, "bytes": p.stat().st_size, "sha256": _sha256(p)}
        if p.suffix.lower() == ".bin":
            entry["crc32"] = _crc32(p)
        inputs.append(entry)
    try:
        cfg_rel = str(config.path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        cfg_rel = str(config.path)
    return {
        "pipeline_version": f"runpod {__version__}",
        **_git(),
        "config_file": cfg_rel,
        "config_sha256": config.sha256,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inputs": inputs,
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "pandas": pd.__version__, "scipy": scipy.__version__},
    }


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def local_run_id(export_meta: dict | None, label: str) -> str:
    """<YYYY-MM-DD>_<HHMM>_<label> from the Sensor Logger recording time (local)."""
    if export_meta:
        m = re.match(r"(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})", export_meta["recording_time_local"])
        if m:
            return f"{m.group(1)}_{m.group(2)}{m.group(3)}_{_slug(label)}"
    return _slug(label)


def _source_entry(s: Stream) -> dict:
    return {"stream": s.name, "source": s.source, "device": s.device, "role": s.role,
            "position": s.position, "clock": s.clock, "nominal_hz": s.nominal_hz,
            "units": s.units, "foot_mounted": s.is_foot_mounted, "used": True,
            "files": [p.name for p in s.files], **({"note": s.meta["note"]} if "note" in s.meta else {})}


def analyse_run(pod_files: list[dict] | None = None, hr_files: list[dict] | None = None, *,
                phone_export_dirs: list[str | Path] | None = None, run_notes: dict | None = None,
                run_id: str | None = None, label: str | None = None,
                config: Config | str | Path | None = None, load_history: dict | None = None) -> dict:
    """Read every input, check quality, return the analysis JSON as a dict.

    load_history: weekly load history for the high_weekly_load flag (optional, contract section 4.11):
    {"this_week": [AU of earlier runs this week], "previous_weeks": [AU per complete week, oldest first]}.

    hr_files may be a Sensor Logger export folder, a file inside one, a zipped export
    (as the server stores dashboard uploads), or a lone HR CSV. Zips are unpacked into a
    temporary folder that is removed when the analysis is done."""
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="runpod_") as tmp:
        out = _analyse_run(Path(tmp), pod_files, hr_files, phone_export_dirs=phone_export_dirs,
                            run_notes=run_notes, run_id=run_id, label=label, config=config,
                            load_history=load_history)
    out["provenance"]["processing_s"] = round(time.perf_counter() - t0, 2)
    return out


def _analyse_run(_tmp: Path, pod_files: list[dict] | None = None, hr_files: list[dict] | None = None, *,
                phone_export_dirs: list[str | Path] | None = None, run_notes: dict | None = None,
                run_id: str | None = None, label: str | None = None,
                config: Config | str | Path | None = None, load_history: dict | None = None) -> dict:
    cfg = config if isinstance(config, Config) else load_config(config)
    notes = dict(run_notes or {})
    pod_files = pod_files or []

    # Sensor Logger exports: given directly, or found from an HR file inside one.
    exports: list[Path] = []
    archives: list[Path] = []
    loose_hr: list[Path] = []
    max_bytes = int(cfg["input"]["max_unzipped_mb"] * 1e6)
    for f in [*(phone_export_dirs or []), *(hr_files or [])]:
        p = Path(f["path"] if isinstance(f, dict) else f)
        if p.suffix.lower() == ".zip":
            archives.append(p)
            exports.append(extract_export(p, _tmp / f"zip{len(archives)}", max_bytes))
        elif p.is_dir() and is_sensor_logger_export(p):
            exports.append(p)
        elif is_sensor_logger_export(p.parent):
            exports.append(p.parent)
        else:
            loose_hr.append(p)
    exports = list(dict.fromkeys(e.resolve() for e in exports))

    streams: list[Stream] = []
    pods = []
    for i, f in enumerate(pod_files):
        p = Path(f["path"])
        if p.suffix.lower() == ".zip":            # a zipped Sensor Logger export from a foot phone
            archives.append(p)
            p = extract_export(p, _tmp / f"podzip{i}", max_bytes)
        if p.is_dir() and is_sensor_logger_export(p):
            pods.append(read_sensor_logger_pod(p, cfg, foot=f.get("foot") or "U", pod_id=f.get("pod_id"),
                                               forward_axis=f.get("forward_axis", "+y"),
                                               position=f.get("position")))
        else:
            pods.append(read_pod(p, cfg, pod_id=f.get("pod_id"), foot=f.get("foot"), position=f.get("position")))
    streams += pods
    motion_role = "marker_only" if pods else "movement_fallback"
    export_meta = None
    for e in exports:
        s_list, export_meta = read_sensor_logger(e, cfg, position=notes.get("phone_position", "unknown"),
                                                 motion_role=motion_role)
        streams += s_list
    for p in loose_hr:
        streams.append(read_hr_csv(p))
    if not streams:
        raise ValueError("no input streams")

    files = [p for s in streams for p in s.files] + archives
    if export_meta:
        for e in exports:
            files.append(e / "Metadata.csv")

    quality = {s.name: check_stream(s, cfg) for s in streams}

    # ---- stage 3: sync (adds t_run_s to every stream)
    sync = synchronise(streams, cfg)

    movement = [s for s in streams if s.kind == "imu" and s.role in ("movement_primary", "movement_fallback")]
    move = next((s for s in movement if s.name == "pod_left"), movement[0] if movement else None)
    hr_stream = next((s for s in streams if s.name == "hr_strap"), next((s for s in streams if s.kind == "hr"), None))
    hr_df = hr_stream.data[["t_run_s", "hr_bpm"]].dropna() if hr_stream is not None else None

    # ---- stage 4: running mask, cadence, segments
    seg = {"status": "not_computed", "reason": "no movement stream", "segments": [], "windows": {}}
    cad = None
    if move is not None:
        mask = running_mask(move, cfg)
        cad = cadence_series(move, cfg, mask)
        seg = segment_run(mask, cad, sync, notes, cfg)

    # ---- stage 5: gait events on every foot-mounted pod
    gait_info: dict = {}
    steps: dict = {}
    if seg.get("running"):
        r = seg["running"]
        edges = [r["t_start_s"]] + [x for st_ in r["stops"] for x in st_] + [r["t_end_s"]]
        spans = [(edges[i], edges[i + 1]) for i in range(0, len(edges), 2)]
        for s in streams:
            if s.kind != "imu" or not s.is_foot_mounted:
                continue
            side = {"pod_left": "left", "pod_right": "right"}.get(s.name, s.name)
            mk = ((sync.get("markers") or {}).get(s.name) or {}).get("start")
            static = find_static(s, cfg, t_before=mk["jumps_t_s"][0] if mk else None)
            st_df, info = detect_steps(s, cfg, spans, static)
            gait_info[side] = info
            if not st_df.empty:
                steps[side] = st_df

    # ---- stage 6: metrics from cadence, HR and gait events
    metrics_list: list[dict] = []
    if cad is not None and seg.get("status") != "not_computed":
        metrics_list = compute_metrics(seg, cad, hr_df, foot_mounted=move.is_foot_mounted,
                                       movement_desc=f"{move.device}, {move.position}", cfg=cfg, steps=steps)

    duration_min = sync.get("duration_marker_to_marker_min")
    duration_basis = "start marker to end marker"
    if duration_min is None and move is not None:
        duration_min = round(quality[move.name].get("duration_s", 0) / 60, 1)
        duration_basis = "recording length of the movement stream (no end marker)"
    rpe = notes.get("rpe")
    load = round(rpe * duration_min) if (rpe is not None and duration_min) else None

    rid = run_id or local_run_id(export_meta, label or notes.get("session_type") or "run")
    run = {
        "date_local": export_meta["recording_time_local"][:10] if export_meta else None,
        "start_utc": None,
        "timezone": export_meta["timezone"] if export_meta else None,
        "duration_min": duration_min,
        "duration_basis": duration_basis,
        "session": {"type": notes.get("session_type"), "surface": notes.get("surface"),
                    "speed_schedule": notes.get("speed_schedule")},
        "rpe": rpe,
        "session_load_au": load,
        "notes": notes.get("notes"),
    }
    t0 = next((s.t0_utc_ns for s in streams if s.t0_utc_ns), None)
    if t0:
        run["start_utc"] = pd.Timestamp(t0, unit="ns", tz="UTC").strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z"

    sources = [_source_entry(s) for s in streams]
    if export_meta:
        sources_meta = {k: export_meta[k] for k in ("app", "app_version", "platform", "timezone", "files")}
    else:
        sources_meta = None

    caveats = sorted({c for q in quality.values() for c in q["caveats"]})
    if movement and not any(s.is_foot_mounted for s in movement):
        caveats.append("phone_not_foot")
    if not any(s.kind == "hr" for s in streams):
        caveats.append("no_hr")

    # ---- exclusions: everything not used for running metrics, stated explicitly
    exclusions = []
    if seg.get("running"):
        r = seg["running"]
        exclusions.append({"step": "before_running", "seconds": round(r["t_start_s"] - (move.data.t_run_s.iloc[0]), 1),
                           "reason": "standing, start marker and walking before running starts"})
        exclusions.append({"step": "after_running", "seconds": round(move.data.t_run_s.iloc[-1] - r["t_end_s"], 1),
                           "reason": "after running ends (end marker, stopping the recording)"})
        for a, b in r["stops"]:
            exclusions.append({"step": "stop_excluded", "seconds": round(b - a, 1), "t_run_s": [a, b],
                               "reason": "not running for at least stop_min_s"})

    # ---- findings and llm_input
    windows = seg.get("windows") or {}
    all_caveats = sorted(set(caveats) | set(sync.get("caveats", [])) | set(seg.get("caveats", [])))
    findings = build_findings(metrics_list, windows, seg.get("segments", []), cfg) if metrics_list else []
    relationship = contact_vs_hr(steps, hr_df, seg, cfg)
    flags = build_flags(metrics_list, run, windows, all_caveats, relationship, cfg, load_history) if metrics_list else []
    llm_input = (build_llm_input(run, windows, findings, metrics_list, all_caveats, cfg, flags=flags)
                 if metrics_list else None)

    impact_ids = [m["id"] for m in metrics_list if ".late_vs_early." in m["id"] or m["id"].startswith("hr_drift")]
    stage = lambda ok: "done" if ok else "not_computed"  # noqa: E731
    return {
        "contract": CONTRACT,
        "run_id": rid,
        "provenance": _provenance(cfg, files),
        "run": run,
        "sources": sources,
        "sensor_logger_export": sources_meta,
        "quality": {"streams": quality, "exclusions": exclusions, "caveats": caveats},
        "sync": sync,
        "gait": gait_info or {"status": "not_computed", "reason": "no foot-mounted pod in this run"},
        "segments": seg.get("segments", []),
        "segmentation": {k: v for k, v in seg.items() if k != "segments"},
        "metrics": metrics_list,
        "relationships": [relationship],
        "session_impact": {"rpe": rpe, "duration_min": duration_min, "session_load_au": load, "metric_ids": impact_ids},
        "findings": findings,
        "flags": flags,
        "llm_input": llm_input,
        "figures": build_figures(cad, hr_df, seg, sync, steps),
        "caveats": all_caveats,
        "stages": {"readers": "done", "quality": "done", "sync": stage(sync.get("status") != "not_computed"),
                   "segments": stage(seg.get("status") != "not_computed"), "gait": stage(bool(steps)),
                   "fatigue": ("done" if steps else "partial: cadence and heart rate only") if metrics_list
                   else "not_computed",
                   "findings": stage(bool(findings))},
    }


def _series(t: np.ndarray, v: np.ndarray, unit: str, max_points: int = 2000) -> dict:
    step = max(1, int(np.ceil(len(t) / max_points)))
    vv = [None if not np.isfinite(x) else round(float(x), 1) for x in v[::step]]
    return {"t_s": [round(float(x), 1) for x in t[::step]], "values": vv, "unit": unit}


def build_figures(cad, hr_df, seg, sync, steps=None) -> dict:
    fig: dict = {}
    per_10s = {}
    for side, st in (steps or {}).items():
        v = st[st.valid]
        if len(v):
            b = (v.t_ic // 10) * 10
            g = v.groupby(b).contact_ms.median()
            per_10s[side] = g
            fig[f"contact_time_ms_{side}"] = _series(g.index.to_numpy() + 5, g.to_numpy(), "ms")
    if {"left", "right"} <= set(per_10s):
        # 0.7.1 (App, CTI-15): symmetry index per 10 s bin, same bins and sign as the metrics:
        # (right - left) / mean(left, right) x 100 (Siebers et al. 2021 Eq. 1); null where a foot has no steps.
        lr = pd.concat({"left": per_10s["left"], "right": per_10s["right"]}, axis=1).sort_index()
        si = (lr["right"] - lr["left"]) / ((lr["right"] + lr["left"]) / 2) * 100
        fig["contact_time_asymmetry_pct"] = _series(lr.index.to_numpy() + 5, si.to_numpy(dtype=float), "%")
    if hr_df is not None and len(hr_df):
        b = (hr_df.t_run_s // 5) * 5
        g = hr_df.groupby(b).hr_bpm.mean()
        fig["hr_bpm"] = _series(g.index.to_numpy() + 2.5, g.to_numpy(), "bpm")
    if cad is not None and len(cad):
        v = np.where(cad.running, cad.cadence_spm, np.nan)
        fig["cadence_spm"] = _series(cad.t_run_s.to_numpy(), v, "steps/min")
    fig["segments"] = [{k: s[k] for k in ("id", "kind", "label", "t_start_s", "t_end_s")} for s in seg.get("segments", [])]
    w = seg.get("windows") or {}
    fig["windows"] = {k: [w[k]["t_start_s"], w[k]["t_end_s"]] for k in ("early", "late") if k in w}
    fig["markers"] = sync.get("markers", {})
    return fig
