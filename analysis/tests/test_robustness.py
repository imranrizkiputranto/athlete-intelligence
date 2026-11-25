"""Real-run robustness (24 Nov 2026): set-up time before the start jumps and after the end
jumps, stops to re-strap a phone in the middle of a run, a marker one phone misses, and a phone
that slips on the foot.

Written by Claude Code (AI), 2026-11-24.
"""

import numpy as np
import pandas as pd
import pytest

from runpod.gait import _frame_updates, find_static
from runpod.segments import _subtract, choose_windows
from runpod.streams import Stream
from runpod.sync import synchronise
from conftest import G, add_jumps, imu_stream

UNITS = {c: "m/s^2" for c in ("ax", "ay", "az")} | {c: "rad/s" for c in ("gx", "gy", "gz")}


def test_subtract_cuts_stops_and_resettle():
    assert _subtract([(0, 100)], [(20, 30), (50, 60)]) == [[0, 20], [30, 50], [60, 100]]
    assert _subtract([(0, 100)], [(-5, 10), (90, 120)]) == [[10, 90]]


def test_resettle_scales_with_stop_length(cfg):
    from runpod.segments import clean_settled, resettle_s
    w = cfg["windows"]
    assert resettle_s(15, w) == 75 and resettle_s(30, w) == 90 and resettle_s(82, w) == 120
    # steady 0..1800 s; stops at 600..615 (15 s) and 1000..1082 (82 s); a 20 s sliver is dropped
    pieces = clean_settled(0.0, 1800.0, [(600.0, 615.0), (1000.0, 1082.0), (1300.0, 1310.0)], w)
    assert pieces[0] == [120.0, 600.0] and pieces[1] == [690.0, 1000.0]
    assert [1202.0, 1300.0] in pieces and pieces[-1] == [1380.0, 1785.0]
    assert all(b - a >= 30 for a, b in pieces)


def test_windows_skip_stops_and_the_minutes_after_them(cfg):
    # one steady segment 0..1800 s with a stop at 900..960 s, cut out with 2 min after it (hand-made)
    seg = {"id": "seg02", "label": "steady", "kind": "steady", "t_start_s": 0.0, "t_end_s": 1800.0,
           "pace_ref": {"type": "speed", "value": 10.5, "unit": "km/h"},
           "clean_settled": _subtract([(120.0, 1785.0)], [(900.0, 960.0 + 120.0)]), "stops_inside": 1}
    win, cav = choose_windows([seg], pd.DataFrame(), cfg)
    assert win["early"]["intervals"] == [[120.0, 420.0]]
    assert win["late"]["intervals"] == [[1485.0, 1785.0]]
    # a late window that has to reach back across the stop is split, never crosses it
    seg["clean_settled"] = _subtract([(120.0, 1785.0)], [(1600.0, 1650.0 + 120.0)])
    win, cav = choose_windows([seg], pd.DataFrame(), cfg)
    assert "window_split_by_stops" in cav
    for a, b in win["late"]["intervals"]:
        assert b <= 1600.0 or a >= 1770.0
    assert sum(b - a for a, b in win["late"]["intervals"]) == pytest.approx(300.0)


def test_marker_transferred_from_another_phone(cfg):
    """Phone B's jumps have no airborne dip, so its own detector misses them; it gets the
    marker from phone A by wall-clock time and cross-correlation."""
    hz = 100
    t = np.arange(0, 120, 1 / hz)
    rng = np.random.default_rng(2)

    def body(flight):
        z = np.full_like(t, G) + rng.normal(0, 0.05, len(t))
        add_jumps(t, z, 25.0, 3, flight_before_first=flight)
        if not flight:                                    # remove every dip: B cannot detect it
            z = np.maximum(z, 8.0)
        z[t > 30] += 12 * np.sin(2 * np.pi * 2.8 * t[t > 30])
        return z
    a = imu_stream("pod_left", t, body(True), source="phone_pod", position="left foot", clock="phone:a",
                   role="movement_primary", hz=hz)
    b = imu_stream("pod_right", t - 1.7, body(False), source="phone_pod", position="right foot", clock="phone:b",
                   role="movement_primary", hz=hz)             # B's clock started 1.7 s later
    a.t0_utc_ns, b.t0_utc_ns = 1_000_000_000_000, 1_000_000_000_000 + 1_700_000_000
    out = synchronise([a, b], cfg)
    mb = out["markers"]["pod_right"]["start"]
    assert mb is not None and mb.get("transferred_from") == "pod_left"
    assert mb["jumps_t_run_s"][0] == pytest.approx(0.0, abs=0.02)
    assert "marker_transferred" in out["caveats"]


def test_slipping_phone_frame_follows_and_ignores_a_pause(cfg):
    """Up vector rotates slowly by 20 deg over 10 min; one minute shows a pause (up off by 80 deg):
    it is replaced by its neighbours, and the tilt follows the slow rotation."""
    hz = 100
    t = np.arange(0, 600, 1 / hz)
    tilt = np.radians(20 * t / 600)
    up = np.column_stack([np.sin(tilt), np.cos(tilt), np.zeros_like(t)])
    pause = (t >= 300) & (t < 360)
    up[pause] = [np.sin(np.radians(80)), np.cos(np.radians(80)), 0]
    rng = np.random.default_rng(1)
    w = np.column_stack([rng.normal(0, 0.3, len(t)), rng.normal(0, 0.3, len(t)), 6 * np.sin(2 * np.pi * 1.4 * t)])
    df = pd.DataFrame({"t_s": t, "t_run_s": t, "ax": up[:, 0] * G, "ay": up[:, 1] * G, "az": up[:, 2] * G,
                       "gx": w[:, 0], "gy": w[:, 1], "gz": w[:, 2], "upx": up[:, 0], "upy": up[:, 1], "upz": up[:, 2]})
    s = Stream(name="pod_left", kind="imu", data=df, units=UNITS, source="phone_pod", device="phone",
               position="left foot", role="movement_primary", clock="phone:a", nominal_hz=hz,
               meta={"forward_axis_vector": [1.0, 0.0, 0.0]})
    R0 = np.eye(3)[[0, 1, 2]]
    frames, tilts, fixed = _frame_updates(s, cfg, [(0.0, 600.0)], R0)
    assert fixed == 1 and len(tilts) == 10
    assert max(tilts) < 25 and tilts[-1] == pytest.approx(19, abs=2)


def test_static_spell_is_the_last_before_the_jumps(cfg):
    """Set-up: the phone lies flat (z up) for the first seconds, then is strapped on (y up) and
    stands still before the jumps. Calibration must use the second posture."""
    hz = 100
    t = np.arange(0, 30, 1 / hz)
    a = np.zeros((len(t), 3))
    a[t < 5, 2] = G
    a[(t >= 5) & (t < 10), :] = np.random.default_rng(3).normal(0, 3, (int(((t >= 5) & (t < 10)).sum()), 3))
    a[t >= 10, 1] = G
    df = pd.DataFrame({"t_s": t, "ax": a[:, 0], "ay": a[:, 1], "az": a[:, 2], "gx": 0.0, "gy": 0.0, "gz": 0.0})
    s = Stream(name="pod_left", kind="imu", data=df, units=UNITS, source="phone_pod", device="phone",
               position="left foot", role="movement_primary", clock="phone:a", nominal_hz=hz)
    st = find_static(s, cfg, t_before=25.0)
    assert st is not None and st[0] > 10
