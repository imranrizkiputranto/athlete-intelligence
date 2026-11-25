"""Stage 4: split the run into segments and choose the early and late comparison windows.

1. Running vs not running from the fine mask (cadence.running_mask); not-running spells
   of at least stop_min_s are stops. Running starts with the first running block of at
   least run_block_min_s after the start marker and ends with the last such block.
2. With a speed schedule in the run notes: its times are taken as minutes from the
   start of running (the 27 Oct check showed the recording starts about half a minute
   before running). Each inner boundary is then refined from the data within
   +- boundary_search_s: snapped to a stop if one lies there, else placed at the best
   single change point in cadence (least squares); if the cadence shift is smaller than
   boundary_min_shift_spm, the notes' time is kept and flagged.
   Without a schedule: each running block between stops is one steady segment.
3. Windows: steady segments at matched pace (same treadmill speed; else cadence within
   +- cadence_match_pct of their median). Early = window_min starting settle_min into the
   first matched segment; late = the last window_min of the last matched segment.

Written by Claude Code (AI), 2026-11-13.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Config


def _spans(t: np.ndarray, flag: np.ndarray) -> list[tuple[float, float]]:
    """(start, end) of each run of True in flag, on time grid t."""
    out, start = [], None
    for ti, fi in zip(t, flag):
        if fi and start is None:
            start = ti
        if not fi and start is not None:
            out.append((float(start), float(ti)))
            start = None
    if start is not None:
        out.append((float(start), float(t[-1])))
    return out


def _subtract(spans: list[tuple[float, float]], cuts: list[tuple[float, float]]) -> list[list[float]]:
    """Parts of `spans` not covered by any of `cuts`."""
    out = [list(x) for x in spans]
    for c0, c1 in cuts:
        nxt = []
        for a, b in out:
            if c1 <= a or c0 >= b:
                nxt.append([a, b])
                continue
            if c0 > a:
                nxt.append([a, c0])
            if c1 < b:
                nxt.append([c1, b])
        out = nxt
    return [[round(a, 1), round(b, 1)] for a, b in out if b - a > 1e-6]


def resettle_s(stop_s: float, wcfg) -> float:
    """Seconds of heart-rate re-settling left out after a stop: resettle_base_min plus the stop's
    own length, at most resettle_max_min. Ours, tuned on the five stops of 24 Nov: back within
    3 bpm of the pre-stop level after 26 to 35 s (12 to 23 s stops), 75 s (15 s stop) and
    123 s (82 s stop). A flat 1 min would have counted recovery as running after the long stop."""
    base = wcfg.get("resettle_base_min", 1.0) * 60
    cap = wcfg.get("resettle_max_min", 2.0) * 60
    return float(min(cap, base + max(0.0, stop_s)))


def clean_settled(t0: float, t1: float, stops: list[tuple[float, float]], wcfg) -> list[list[float]]:
    """Clean time of a steady segment [t0, t1]: after settle_min, before edge_trim_s, minus each
    stop and its re-settle time; pieces shorter than min_clean_piece_s are dropped."""
    out = _subtract([(t0 + wcfg["settle_min"] * 60, t1 - wcfg["edge_trim_s"])],
                    [(a, b + resettle_s(b - a, wcfg)) for a, b in stops])
    return [p for p in out if p[1] - p[0] >= wcfg.get("min_clean_piece_s", 0.0)]


def _length(spans) -> float:
    return float(sum(b - a for a, b in spans))


def _kind(label: str) -> str:
    low = (label or "").lower()
    if "warm" in low:
        return "warmup"
    if "recov" in low or "rest" in low:
        return "recovery"
    if "cool" in low:
        return "cooldown"
    return "steady"


def _change_point(cad: pd.DataFrame, centre: float, half: float, min_pts: int = 3) -> tuple[float | None, float]:
    w = cad[(cad.t_run_s >= centre - half) & (cad.t_run_s <= centre + half) & cad.running]
    y, t = w.cadence_spm.to_numpy(), w.t_run_s.to_numpy()
    if len(y) < 2 * min_pts:
        return None, 0.0
    best, best_k = np.inf, None
    for k in range(min_pts, len(y) - min_pts + 1):
        sse = ((y[:k] - y[:k].mean()) ** 2).sum() + ((y[k:] - y[k:].mean()) ** 2).sum()
        if sse < best:
            best, best_k = sse, k
    shift = float(abs(y[best_k:].mean() - y[:best_k].mean()))
    return float((t[best_k - 1] + t[best_k]) / 2), shift


def segment_run(mask: pd.DataFrame, cad: pd.DataFrame, sync: dict, notes: dict, cfg: Config) -> dict:
    c = cfg["segments"]
    hop = cfg["cadence"]["mask_hop_s"]
    caveats: list[str] = []
    if mask.empty or cad.empty:
        return {"status": "not_computed", "reason": "recording too short for the running mask",
                "segments": [], "windows": {}}
    t = mask.t_run_s.to_numpy()
    run = mask.running.to_numpy()

    # ---- stops and running extent
    # Set-up time: only what lies between the start and end jumps is the run (24 Nov: 20 to 30 s of
    # placing and locking phones before the start jumps and after the end jumps). Without a marker,
    # the first or last setup_trim_s of the recording is treated as set-up instead.
    mk = ((sync.get("markers") or {}).get(sync.get("reference_stream") or "") or {})
    lo = (mk["start"]["jumps_t_run_s"][-1] if mk.get("start") and "jumps_t_run_s" in mk["start"]
          else float(t[0]) + c.get("setup_trim_s", 0.0))
    hi = (mk["end"]["jumps_t_run_s"][0] if mk.get("end") and "jumps_t_run_s" in mk["end"]
          else float(t[-1]) - c.get("setup_trim_s", 0.0))
    if not (mk.get("start") and mk.get("end")):
        caveats.append("setup_trimmed_by_time")
    not_run = [(a, b) for a, b in _spans(t, ~run) if b - a >= c["stop_min_s"]]
    blocks = [(max(a, lo), min(b, hi)) for a, b in _spans(t, run) if b - a >= c["run_block_min_s"] and b > lo and a < hi]
    blocks = [(a, b) for a, b in blocks if b - a >= c["run_block_min_s"]]
    if not blocks:
        return {"status": "not_computed", "reason": "no running block found", "segments": [], "windows": {}}
    run_start, run_end = blocks[0][0], blocks[-1][1]
    stops = [(a, b) for a, b in not_run if a > run_start and b < run_end]

    segs: list[dict] = []
    schedule = notes.get("speed_schedule") or []
    if schedule:
        bounds = [run_start + e["from_min"] * 60 for e in schedule] + [run_end]
        boundary_info = []
        # each stop may serve only the inner boundary it is closest to
        inner = bounds[1:len(schedule)]
        owner = {}
        for s in stops:
            mid = (s[0] + s[1]) / 2
            j = int(np.argmin([abs(mid - b) for b in inner])) if inner else None
            if j is not None and abs(mid - inner[j]) <= c["boundary_search_s"]:
                owner.setdefault(j + 1, s)
        for i in range(1, len(schedule)):
            expected = bounds[i]
            near = [owner[i]] if i in owner else []
            if near:
                s = near[0]
                boundary_info.append({"expected_t_run_s": round(expected, 1), "method": "stop",
                                      "stop": [round(s[0], 1), round(s[1], 1)]})
                bounds[i] = (s[0], s[1])
                continue
            cp, shift = _change_point(cad, expected, c["boundary_search_s"])
            if cp is not None and shift >= c["boundary_min_shift_spm"]:
                bounds[i] = cp
                boundary_info.append({"expected_t_run_s": round(expected, 1), "method": "cadence_change",
                                      "t_run_s": round(cp, 1), "cadence_shift_spm": round(shift, 1)})
            else:
                boundary_info.append({"expected_t_run_s": round(expected, 1), "method": "run_notes",
                                      "cadence_shift_spm": round(shift, 1)})
                caveats.append("boundary_from_notes")
        for i, e in enumerate(schedule):
            a = bounds[i][1] if isinstance(bounds[i], tuple) else bounds[i]
            b = bounds[i + 1][0] if isinstance(bounds[i + 1], tuple) else bounds[i + 1]
            speed = e.get("speed_kmh")
            segs.append({"label": e.get("label") or f"part {i + 1}", "kind": _kind(e.get("label", "")),
                         "t_start_s": a, "t_end_s": b,
                         "pace_ref": ({"type": "speed", "value": speed, "unit": "km/h", "source": "run notes"}
                                      if speed is not None else None)})
    else:
        boundary_info = []
        edges = [run_start] + [x for s in stops for x in s] + [run_end]
        for i in range(0, len(edges), 2):
            a, b = edges[i], edges[i + 1]
            if b - a >= c["run_block_min_s"]:
                segs.append({"label": f"running block {len(segs) + 1}", "kind": "steady",
                             "t_start_s": a, "t_end_s": b, "pace_ref": None})
        caveats.append("no_run_notes")

    for a, b in stops:
        segs.append({"label": "stop", "kind": "stop", "t_start_s": a, "t_end_s": b, "pace_ref": None})
    for name, mk in (sync.get("markers") or {}).items():
        for where in ("start", "end"):
            m = (mk or {}).get(where)
            if m and "jumps_t_run_s" in m:
                segs.append({"label": f"{where} marker", "kind": "marker", "t_start_s": m["jumps_t_run_s"][0] - 0.5,
                             "t_end_s": m["jumps_t_run_s"][-1] + 0.5, "pace_ref": None})
        break  # markers of the reference stream only

    segs.sort(key=lambda s: s["t_start_s"])
    for i, s in enumerate(segs, 1):
        s["id"] = f"seg{i:02d}"
        s["duration_min"] = round((s["t_end_s"] - s["t_start_s"]) / 60, 2)
        r = cad[(cad.t_run_s >= s["t_start_s"]) & (cad.t_run_s <= s["t_end_s"]) & cad.running]
        if s["pace_ref"] is None and s["kind"] in ("steady", "warmup", "recovery", "cooldown") and len(r):
            s["pace_ref"] = {"type": "cadence", "value": round(float(r.cadence_spm.median()), 1), "unit": "steps/min"}
        s["t_start_s"] = round(s["t_start_s"], 1)
        s["t_end_s"] = round(s["t_end_s"], 1)

    # Clean running: each segment minus the stops inside it; for steady segments also minus the
    # first settle_min and the last edge_trim_s, and minus a re-settle time after every stop inside
    # it (HR dips while standing and needs time to come back; 24 Nov: 5 stops to re-strap phones).
    wcfg = cfg["windows"]
    for s in segs:
        if s["kind"] in ("marker", "stop"):
            continue
        inside = [(a, b) for a, b in stops if a >= s["t_start_s"] - 1 and b <= s["t_end_s"] + 1]
        s["clean"] = _subtract([(s["t_start_s"], s["t_end_s"])], inside)
        if s["kind"] == "steady":
            s["clean_settled"] = clean_settled(s["t_start_s"], s["t_end_s"], inside, wcfg)
            s["stops_inside"] = len(inside)
    windows, wcav = choose_windows(segs, cad, cfg)
    caveats += wcav
    return {"status": "caveat" if caveats else "ok", "caveats": sorted(set(caveats)), "segments": segs,
            "windows": windows, "running": {"t_start_s": round(run_start, 1), "t_end_s": round(run_end, 1),
                                            "stops": [[round(a, 1), round(b, 1)] for a, b in stops]},
            "boundaries": boundary_info, "mask_hop_s": hop}


def choose_windows(segs: list[dict], cad: pd.DataFrame, cfg: Config) -> tuple[dict, list[str]]:
    w = cfg["windows"]
    steady = [s for s in segs if s["kind"] == "steady"]
    caveats: list[str] = []
    if not steady:
        return {}, ["no_steady_segment"]
    speeds = [s["pace_ref"]["value"] for s in steady if s["pace_ref"] and s["pace_ref"]["type"] == "speed"]
    if speeds:
        vals, counts = np.unique(speeds, return_counts=True)
        target = float(vals[np.argmax(counts)])
        matched = [s for s in steady if s["pace_ref"] and s["pace_ref"]["type"] == "speed"
                   and s["pace_ref"]["value"] == target]
        matched_by = "speed"
        caveats.append("speed_from_run_notes")
    else:
        meds = [s["pace_ref"]["value"] for s in steady if s["pace_ref"]]
        target = float(np.median(meds)) if meds else None
        tol = cfg["segments"]["cadence_match_pct"] / 100
        matched = [s for s in steady if s["pace_ref"] and target and abs(s["pace_ref"]["value"] - target) <= tol * target]
        matched_by = "cadence"
        caveats.append("no_speed_matched_by_cadence")
    if not matched:
        return {}, caveats + ["no_pace_match"]
    first, last = matched[0], matched[-1]
    settle, win = w["settle_min"] * 60, w["window_min"] * 60
    trim = w["edge_trim_s"]

    def take(spans, need, from_end):
        """The first (or last) `need` seconds of clean time, possibly in pieces (stops cut out)."""
        out, left = [], need
        min_piece = w.get("min_clean_piece_s", 0.0)
        for a, b in (reversed(spans) if from_end else spans):
            if left <= 0:
                break
            d = min(b - a, left)
            if d < min_piece and out:        # no slivers: accept a window a few seconds short
                break
            out.append([b - d, b] if from_end else [a, a + d])
            left -= d
        return sorted(out), need - left
    fspans = first.get("clean_settled") or [[first["t_start_s"] + settle, first["t_end_s"] - trim]]
    lspans = last.get("clean_settled") or [[last["t_start_s"] + settle, last["t_end_s"] - trim]]
    e_iv, e_len = take(fspans, win, False)
    l_iv, l_len = take(lspans, win, True)
    tol = max(1.0, w.get("min_clean_piece_s", 0.0))
    if e_len < win - tol or l_len < win - tol or (first is last and e_iv[-1][1] > l_iv[0][0]):
        caveats.append("short_window")
        return {}, caveats
    if len(e_iv) > 1 or len(l_iv) > 1:
        caveats.append("window_split_by_stops")
    early = (e_iv[0][0], e_iv[-1][1])
    late = (l_iv[0][0], l_iv[-1][1])
    out = {
        "matched_by": matched_by,
        "matched_value": target,
        "matched_unit": "km/h" if matched_by == "speed" else "steps/min",
        "matched_segments": [s["id"] for s in matched],
        "early": {"label": "early", "segment": first["id"], "segment_label": first["label"],
                  "t_start_s": round(early[0], 1), "t_end_s": round(early[1], 1), "intervals": e_iv,
                  "description": (f"{w['window_min']:g} min starting {w['settle_min']:g} min into {first['label']}"
                                  f"{' (stops and the settling time after them left out)' if len(e_iv) > 1 else ''}")},
        "late": {"label": "late", "segment": last["id"], "segment_label": last["label"],
                 "t_start_s": round(late[0], 1), "t_end_s": round(late[1], 1), "intervals": l_iv,
                 "description": (f"last {w['window_min']:g} min of {last['label']} (final {trim:g} s left out"
                                 f"{'; stops and the settling time after them left out' if len(l_iv) > 1 else ''})")},
    }
    return out, caveats
