"""Stage 5: gait events from a foot-mounted IMU, after Falbriard et al. (2018).

Falbriard M, Meyer F, Mariani B, Millet GP, Aminian K (2018) Accurate estimation of
running temporal parameters using foot-worn inertial sensors. Front. Physiol. 9:610.
doi:10.3389/fphys.2018.00610. Method summary and claim ledger with page numbers:
docs/analysis-design.md section 7.

1. Foot frame (functional calibration, pp.2 to 3): Y = up, from the accelerometer in a
   static standing spell; Z = principal axis of the running angular velocity in the
   horizontal plane (pitch axis), pointing to the runner's right; X = Y x Z (forward).
   The PCA sign is fixed with our mounting convention (IMU X arrow to the toe).
2. Cycles (p.3): pitch angular velocity, low-passed at 60% of the stride frequency
   (autocorrelation, 5 s windows); its maxima are mid-swing; a cycle runs from one
   mid-swing to the next.
3. Events (pp.3 to 4, Table 1): signals low-passed at 30 Hz; mid-stance = min |omega|
   in 30 to 45% of the cycle; IC = min of pitch rate between its first zero-crossing and
   mid-stance (k1); t1 = min of pitch rate between mid-stance and its last
   zero-crossing; TC = first local max of vertical acceleration after t1 (t5), or t1.
4. Per step: contact time = TC - IC (Eq. 1); stride time = next IC - IC (same foot);
   swing time = next IC - TC.
5. Foot pitch angle by the MSDI method of Falbriard et al. (2020), Front. Bioeng.
   Biotechnol. 8:65 (sagittal-plane simplification, ours): foot-strike angle at IC and the
   pre-activation angle before IC. Their more accurate JCA drift correction is not built.

Filters are zero-phase (forward-backward); the paper does not state this (our choice).

Written by Claude Code (AI), 2026-11-14.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.signal import butter, find_peaks, sosfiltfilt

from .config import Config
from .streams import Stream


# ---------------------------------------------------------------- calibration
def find_static(s: Stream, cfg: Config, t_before: float | None = None) -> tuple[float, float] | None:
    """Window of static standing (low gyro, |a| close to g). With t_before (the start jumps): the
    last such window before it, i.e. the posture just before the run; the first second of a
    recording can be set-up (phones being placed and locked, 24 Nov). Without: the first one."""
    g = cfg["gait"]
    d = s.data
    t = d["t_s"].to_numpy()
    fs = 1 / np.median(np.diff(t))
    n = max(2, int(g["static_window_s"] * fs))
    gyro = np.sqrt(d.gx ** 2 + d.gy ** 2 + d.gz ** 2).to_numpy()
    acc = np.sqrt(d.ax ** 2 + d.ay ** 2 + d.az ** 2).to_numpy()
    limit = len(t) if t_before is None else int(np.searchsorted(t, t_before))
    starts = range(0, max(0, limit - n), max(1, n // 4))
    for i0 in (reversed(starts) if t_before is not None else starts):
        sl = slice(i0, i0 + n)
        if gyro[sl].max() < g["static_gyro_max_rads"] and abs(acc[sl].mean() - 9.80665) < g["static_acc_tol_ms2"]:
            return float(t[i0]), float(t[i0 + n - 1])
    return None


def foot_frame(s: Stream, static: tuple[float, float], running: np.ndarray) -> tuple[np.ndarray, dict]:
    """Rotation R (rows = foot X, Y, Z in sensor axes) and a short report."""
    d = s.data
    st = (d.t_s >= static[0]) & (d.t_s <= static[1])
    up = d.loc[st, ["ax", "ay", "az"]].to_numpy().mean(axis=0)
    y = up / np.linalg.norm(up)           # an accelerometer at rest reads +g upwards (background knowledge)
    w = d.loc[running, ["gx", "gy", "gz"]].to_numpy()
    w_h = w - np.outer(w @ y, y)          # angular velocity in the horizontal plane
    _, _, vt = np.linalg.svd(w_h - w_h.mean(axis=0), full_matrices=False)
    z = vt[0] - (vt[0] @ y) * y
    z /= np.linalg.norm(z)
    x = np.cross(y, z)
    # mounting convention: pods have the IMU X arrow to the toe; a foot phone names its own axis
    # (readers.sensorlogger.read_sensor_logger_pod, e.g. +y when the phone's top points to the toes)
    imu_x = np.array(s.meta.get("forward_axis_vector", [1.0, 0.0, 0.0]), dtype=float)
    if x @ imu_x < 0:
        z, x = -z, -x
    R = np.vstack([x, y, z])
    sv = np.linalg.svd(w_h - w_h.mean(axis=0), compute_uv=False) ** 2
    imu_x_h = imu_x - (imu_x @ y) * y
    yaw = float(np.degrees(np.arctan2(np.cross(x, imu_x_h) @ y, x @ imu_x_h)))
    return R, {"static_t_s": [round(static[0], 2), round(static[1], 2)],
               "up_in_sensor_axes": [round(float(v), 3) for v in y],
               "pitch_axis_variance_pct": round(float(100 * sv[0] / sv.sum()), 1),
               "foot_x_vs_imu_x_deg": round(yaw, 1),
               "mount_forward_axis": s.meta.get("forward_axis", "+x (IMU X to the toe)")}


def _frame_from_up(up: np.ndarray, w: np.ndarray, fwd: np.ndarray) -> np.ndarray:
    """Foot frame from an up vector and angular velocity samples: pitch axis by PCA of the
    horizontal angular velocity, sign from the device's forward axis (as in foot_frame)."""
    y = up / np.linalg.norm(up)
    w_h = w - np.outer(w @ y, y)
    _, _, vt = np.linalg.svd(w_h - w_h.mean(axis=0), full_matrices=False)
    z = vt[0] - (vt[0] @ y) * y
    z /= np.linalg.norm(z)
    x = np.cross(y, z)
    if x @ fwd < 0:
        z, x = -z, -x
    return np.vstack([x, y, z])


def _frame_updates(s: Stream, cfg: Config, spans: list[tuple[float, float]], R0: np.ndarray):
    """Per-chunk foot frames for a phone that may slip: in each chunk of running (about
    frame_update_s long), up = the phone's fused gravity direction at the quietest samples
    (lowest frame_update_quiet_pct of |omega|: the foot flat in stance), pitch axis by PCA in that
    chunk. Checked on 22 Nov (phones laced in): within 2 to 5 deg of the standing calibration and
    steady for 30 min. Our method; returns [(mask, R)] and the tilt of each chunk's up vs R0."""
    g = cfg["gait"]
    d = s.data
    t = d["t_run_s"].to_numpy()
    up_all = d[["upx", "upy", "upz"]].to_numpy()
    w_all = d[["gx", "gy", "gz"]].to_numpy()
    wn = np.linalg.norm(w_all, axis=1)
    fwd = np.array(s.meta.get("forward_axis_vector", [1.0, 0.0, 0.0]), dtype=float)
    step = g.get("frame_update_s", 60.0)
    out, tilts = [], []
    for a, b in spans:
        n = max(1, int(round((b - a) / step)))
        cuts = np.linspace(a, b, n + 1)
        for c0, c1 in zip(cuts[:-1], cuts[1:]):
            m = (t >= c0) & (t < c1) & np.isfinite(up_all).all(axis=1)
            if m.sum() < 200:
                continue
            q = m & (wn <= np.percentile(wn[m], g.get("frame_update_quiet_pct", 5.0)))
            up = np.median(up_all[q], axis=0)
            out.append([m, up / np.linalg.norm(up)])
    # A chunk whose up differs by more than frame_outlier_deg from both neighbours caught a
    # non-running moment (a short pause to fix the phone): use the neighbours' mean up instead.
    lim = np.radians(g.get("frame_outlier_deg", 15.0))
    ang = lambda u, v: float(np.arccos(np.clip(u @ v, -1, 1)))
    ups = [u for _, u in out]
    fixed = 0
    for i in range(len(ups)):
        nb = [ups[j] for j in (i - 1, i + 1) if 0 <= j < len(ups)]
        if nb and all(ang(ups[i], v) > lim for v in nb):
            mean = np.sum(nb, axis=0)
            out[i][1] = mean / np.linalg.norm(mean)
            fixed += 1
    res = []
    for m, up in out:
        R = _frame_from_up(up, w_all[m], fwd)
        res.append((m, R))
        tilts.append(float(np.degrees(np.arccos(np.clip(R[1] @ R0[1], -1, 1)))))
    return res, tilts, fixed


# ---------------------------------------------------------------- helpers
def _lowpass(x: np.ndarray, fc: float, fs: float) -> np.ndarray:
    sos = butter(2, fc / (fs / 2), output="sos")
    return sosfiltfilt(sos, x, axis=0)


def _stride_freq(x: np.ndarray, fs: float, lag_s: tuple[float, float]) -> float | None:
    x = x - x.mean()
    ac = np.correlate(x, x, "full")[len(x) - 1:]
    lo, hi = int(lag_s[0] * fs), min(int(lag_s[1] * fs), len(ac) - 1)
    if hi <= lo or ac[0] <= 0:
        return None
    # Shortest strong lag, not the global maximum: in a 5 s window the two-stride lag can win,
    # which halved the frequency and dropped strides (22 Nov right foot). Our choice.
    pk, _ = find_peaks(ac[lo:hi])
    vals = ac[lo + pk] if len(pk) else np.array([])
    if not len(pk) or vals.max() <= 0:          # no rhythm in this window (standing, fixing a phone)
        k = lo + int(np.argmax(ac[lo:hi]))
    else:
        k = lo + int(pk[np.flatnonzero(vals >= 0.8 * vals.max())[0]])
    return fs / k if ac[k] > 0.3 * ac[0] else None


def _parabolic(y: np.ndarray, k: int) -> float:
    """Sub-sample offset (-0.5..0.5) of the extremum at index k from the parabola through
    y[k-1], y[k], y[k+1] (standard peak interpolation, background knowledge). At 100 Hz it
    keeps event times off the 10 ms grid, so medians and changes are not stuck to it."""
    if k <= 0 or k >= len(y) - 1:
        return 0.0
    a, b, c = float(y[k - 1]), float(y[k]), float(y[k + 1])
    den = a - 2 * b + c
    return float(np.clip(0.5 * (a - c) / den, -0.5, 0.5)) if den != 0 else 0.0


def _zero_cross(x: np.ndarray, sign: str) -> np.ndarray:
    if sign == "down":
        return np.flatnonzero((x[:-1] >= 0) & (x[1:] < 0)) + 1
    return np.flatnonzero((x[:-1] < 0) & (x[1:] >= 0)) + 1


# ---------------------------------------------------------------- foot pitch angle (MSDI)
def msdi_pitch(t: np.ndarray, pitch_rate: np.ndarray, minrot: list[int], max_gap_s: float = 1.5) -> np.ndarray:
    """Foot pitch angle (deg) by the modified strap-down integration of Falbriard et al. (2020),
    Front. Bioeng. Biotechnol. 8:65, pp.3 to 4 (Eqs 1 to 5): between consecutive MinRot points
    (minimum angular-velocity norm in stance, where the foot is assumed flat, angle 0), integrate
    forwards from the first and backwards from the second and blend them linearly with time.
    Simplification (ours): sagittal plane only, integrating the pitch rate as a planar angle
    instead of 3D quaternions. Positive = toes higher than heel (the paper's convention, p.5).
    NaN outside the first and last MinRot."""
    theta = np.full(len(t), np.nan)
    for a, b in zip(minrot[:-1], minrot[1:]):
        if b - a < 2 or t[b] - t[a] > max_gap_s:      # not across a stop
            continue
        seg_t, w = t[a:b + 1], pitch_rate[a:b + 1]
        dt = np.diff(seg_t)
        fwd = np.concatenate([[0.0], np.cumsum(0.5 * (w[1:] + w[:-1]) * dt)])
        bwd = fwd - fwd[-1]                      # integrated backwards from 0 at b
        wgt = (seg_t - seg_t[0]) / (seg_t[-1] - seg_t[0])
        theta[a:b + 1] = np.degrees((1 - wgt) * fwd + wgt * bwd)
    return theta


# ---------------------------------------------------------------- events
def detect_steps(s: Stream, cfg: Config, running_spans: list[tuple[float, float]],
                 static: tuple[float, float] | None = None) -> tuple[pd.DataFrame, dict]:
    """One row per detected stride of this foot: t_ic, t_tc, t_t1 (run clock), contact_ms,
    contact_t1_ms, stride_ms, swing_ms, valid."""
    g = cfg["gait"]
    d = s.data
    t_run = d["t_run_s"].to_numpy()
    fs = 1 / np.median(np.diff(d["t_s"].to_numpy()))
    run_mask = np.zeros(len(d), bool)
    for a, b in running_spans:
        run_mask |= (t_run >= a) & (t_run <= b)
    if static is None:
        return pd.DataFrame(), {"status": "not_computed", "reason": "no static standing spell for calibration"}
    tc_feature = g["tc_feature"]
    if fs < g.get("low_rate_below_hz", 0):
        # Low-rate sensors (100 Hz foot phones) may use another TC feature (config); t5 is kept by
        # default: once the iOS acceleration sign was corrected it was resolved on both feet (22 Nov).
        tc_feature = g.get("tc_feature_low_rate", tc_feature)
    if run_mask.sum() < 10 * fs:
        return pd.DataFrame(), {"status": "not_computed", "reason": "less than 10 s of running"}
    R, calib = foot_frame(s, static, run_mask)
    acc_raw, gyr_raw = d[["ax", "ay", "az"]].to_numpy(), d[["gx", "gy", "gz"]].to_numpy()
    acc_f, gyr_f = acc_raw @ R.T, gyr_raw @ R.T
    if {"upx", "upy", "upz"} <= set(d.columns) and g.get("frame_update_s", 0) > 0:
        # A phone held by an armband can slip during the run (24 Nov: up to about 25 to 34 deg).
        updates, tilts, n_fixed = _frame_updates(s, cfg, running_spans, R)
        for m, Rk in updates:
            acc_f[m], gyr_f[m] = acc_raw[m] @ Rk.T, gyr_raw[m] @ Rk.T
        if tilts:
            calib = dict(calib) | {"frame_updates": len(tilts), "frame_outliers_replaced": n_fixed,
                                   "tilt_vs_start_deg_median": round(float(np.median(tilts)), 1),
                                   "tilt_vs_start_deg_max": round(float(np.max(tilts)), 1)}
    acc = _lowpass(acc_f, g["prefilter_hz"], fs)
    gyr = _lowpass(gyr_f, g["prefilter_hz"], fs)
    pitch = gyr[:, 2]
    a_vert = acc[:, 1]
    w_norm = np.linalg.norm(gyr, axis=1)

    # ---- mid-swing: maxima of pitch rate low-passed at 60% of the stride frequency, per window
    win = int(g["stride_window_s"] * fs)
    ms_idx: list[int] = []
    for a, b in running_spans:
        i_a, i_b = np.searchsorted(t_run, [a, b])
        for c0 in range(i_a, i_b, win):
            c1 = min(c0 + win, i_b)
            if c1 - c0 < win // 2:
                continue
            f = _stride_freq(pitch[c0:c1], fs, tuple(g["stride_lag_s"]))
            if f is None:
                continue
            p0, p1 = max(i_a, c0 - win), min(i_b, c1 + win)
            ctx = _lowpass(pitch[p0:p1], g["midswing_cutoff_frac"] * f, fs)
            pk, _ = find_peaks(ctx, height=0, distance=int(0.6 * fs / f))
            ms_idx += [p0 + k for k in pk if c0 <= p0 + k < c1]
    ms_idx = sorted(set(ms_idx))

    rows = []
    lo_ct, hi_ct = g["contact_ms"]
    lo_st, hi_st = g["stride_s"]
    for i0, i1 in zip(ms_idx[:-1], ms_idx[1:]):
        T = (i1 - i0) / fs
        if not (lo_st <= T <= hi_st):
            continue
        seg = pitch[i0:i1]
        down = _zero_cross(seg, "down")
        up = _zero_cross(seg, "up")
        if not len(down) or not len(up):
            continue
        z_first, z_last = down[0], up[-1]
        m0, m1 = int(g["midstance_frac"][0] * len(seg)), int(g["midstance_frac"][1] * len(seg))
        mid = m0 + int(np.argmin(w_norm[i0 + m0:i0 + m1 + 1]))
        if not (z_first < mid < z_last):
            continue
        k1 = z_first + int(np.argmin(seg[z_first:mid + 1]))
        t1 = mid + int(np.argmin(seg[mid:z_last + 1]))
        av = a_vert[i0 + t1:i0 + z_last + 1]
        pk, _ = find_peaks(av)
        t5 = t1 + int(pk[0]) if len(pk) else None
        tc = t5 if (tc_feature == "t5" and t5 is not None) else t1
        d_ic, d_t1 = _parabolic(seg, k1), _parabolic(seg, t1)
        d_tc = _parabolic(a_vert, i0 + tc) if tc == t5 else d_t1
        rows.append({"i_ic": i0 + k1, "i_tc": i0 + tc, "i_t1": i0 + t1, "i_mid": i0 + mid,
                     "f_ic": i0 + k1 + d_ic, "f_tc": i0 + tc + d_tc, "f_t1": i0 + t1 + d_t1,
                     "tc_feature": "t5" if tc == t5 and tc_feature == "t5" else "t1"})
    if not rows:
        return pd.DataFrame(), {"status": "not_computed", "reason": "no complete gait cycles detected",
                                "calibration": calib}
    st = pd.DataFrame(rows)
    idx = np.arange(len(t_run))
    st["t_ic"] = np.interp(st.f_ic, idx, t_run)        # sub-sample event times
    st["t_tc"] = np.interp(st.f_tc, idx, t_run)
    st["t_t1"] = np.interp(st.f_t1, idx, t_run)
    st["contact_ms"] = (st.t_tc - st.t_ic) * 1000
    st["contact_t1_ms"] = (st.t_t1 - st.t_ic) * 1000
    nxt = st.t_ic.shift(-1)
    st["stride_ms"] = (nxt - st.t_ic) * 1000
    st["swing_ms"] = (nxt - st.t_tc) * 1000
    st.loc[st.stride_ms > hi_st * 1000, ["stride_ms", "swing_ms"]] = np.nan   # gap between cycles
    st["valid"] = st.contact_ms.between(lo_ct, hi_ct)
    # foot-strike angle at IC (mean of +-2 samples, Falbriard 2020 p.5) and pre-activation angle
    # (last local maximum of the pitch angle before IC, p.5), from the MSDI pitch angle
    theta = msdi_pitch(d["t_s"].to_numpy(), pitch, list(st.i_mid))
    strike, preact = [], []
    for ic, prev_mid in zip(st.i_ic, [None] + list(st.i_mid[:-1])):
        win = theta[max(0, ic - 2):ic + 3]
        strike.append(float(np.nanmean(win)) if np.isfinite(win).any() else np.nan)
        if prev_mid is None or not np.isfinite(theta[prev_mid:ic + 1]).all():
            preact.append(np.nan)
            continue
        pk, _ = find_peaks(theta[prev_mid:ic + 1])
        preact.append(float(theta[prev_mid + pk[-1]]) if len(pk) else np.nan)
    st["strike_deg"] = strike
    st["preact_deg"] = preact
    st = st.drop(columns=["i_ic", "i_tc", "i_t1", "i_mid", "f_ic", "f_tc", "f_t1"])
    st.attrs["sample_hz"] = float(fs)
    st.attrs["tilt_max_deg"] = float(calib.get("tilt_vs_start_deg_max", 0.0))
    info = {"status": "ok", "calibration": calib, "steps": int(len(st)), "valid_steps": int(st.valid.sum()),
            "tc_feature": tc_feature, "sample_hz": round(float(fs), 2), "sub_sample_timing": True,
            "mid_swings": len(ms_idx)}
    return st, info
