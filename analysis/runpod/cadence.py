"""Step frequency per window, and whether the runner is running.

Spectral method (Lecture 4 s.38 to 39: "think in time and frequency", s.45): for each
window of |total acceleration| (mean removed, Hann taper, zero-padded FFT), cadence =
the dominant frequency in the step band x 60, refined by parabolic interpolation of
the log spectrum. A window counts as running when that peak stands well clear of the
rest of the spectrum and the signal is energetic enough (config [cadence]).

Works on any movement source (thigh phone or foot pod), so it serves segmentation
and the cadence metric before per-step gait events (stage 5) exist. Pilot run 1 found
the same cadence from this method and from stride detection (about 171 steps/min).

Written by Claude Code (AI), 2026-11-13. See docs/ai-use.md.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Config
from .streams import Stream
from .sync import accel_magnitude


def steps_per_cycle(s: Stream) -> int:
    """A thigh or trunk sensor sees every step; a foot pod sees one foot, i.e. one cycle per
    stride (two steps). Foot pods therefore search half the band and double the result.
    Not yet checked on pod data (no pod runs before 17 Nov)."""
    return 2 if s.is_foot_mounted else 1


def running_mask(s: Stream, cfg: Config) -> pd.DataFrame:
    """Fine running mask: one row per mask_hop_s with t_run_s (window centre), freq_hz, std_ms2, running."""
    c = cfg["cadence"]
    t = s.data["t_run_s"].to_numpy()
    x = accel_magnitude(s)
    fs = 1 / np.median(np.diff(s.data["t_s"].to_numpy()))
    spc = steps_per_cycle(s)
    n_win = int(round(c["mask_window_s"] * fs))
    n_fft = 1 << int(np.ceil(np.log2(n_win * 8)))
    f = np.fft.rfftfreq(n_fft, 1 / fs)
    band = (f >= c["mask_band_hz"][0] / spc) & (f <= c["mask_band_hz"][1] / spc)
    taper = np.hanning(n_win)
    idx = np.searchsorted(t, np.arange(t[0], t[-1] - c["mask_window_s"], c["mask_hop_s"]))
    rows = []
    for i0 in idx:
        seg = x[i0:i0 + n_win]
        if len(seg) < n_win:
            break
        P = np.abs(np.fft.rfft((seg - seg.mean()) * taper, n_fft))
        fpk = float(f[band][np.argmax(P[band])])
        sd = float(seg.std())
        rows.append({"t_run_s": float(t[i0] + c["mask_window_s"] / 2), "freq_hz": fpk, "std_ms2": sd,
                     "running": bool(fpk >= c["run_min_hz"] / spc and sd >= c["std_min_ms2"])})
    return pd.DataFrame(rows, columns=["t_run_s", "freq_hz", "std_ms2", "running"])


def cadence_series(s: Stream, cfg: Config, mask: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per window: t_run_s (window centre), cadence_spm, power_ratio, std_ms2,
    running_fraction (from the fine mask), running."""
    c = cfg["cadence"]
    if mask is None:
        mask = running_mask(s, cfg)
    mt, mr = mask["t_run_s"].to_numpy(), mask["running"].to_numpy()
    t = s.data["t_run_s"].to_numpy()
    x = accel_magnitude(s)
    fs = 1 / np.median(np.diff(s.data["t_s"].to_numpy()))
    n_win = int(round(c["window_s"] * fs))
    n_fft = 1 << int(np.ceil(np.log2(n_win * 8)))           # zero-pad: about 0.006 Hz bins
    f = np.fft.rfftfreq(n_fft, 1 / fs)
    spc = steps_per_cycle(s)
    lo, hi = c["band_hz"][0] / spc, c["band_hz"][1] / spc
    band = (f >= lo) & (f <= hi)
    ref = (f >= 0.5) & (f <= 20)
    taper = np.hanning(n_win)
    starts = np.arange(t[0], t[-1] - c["window_s"], c["hop_s"])
    idx = np.searchsorted(t, starts)
    rows = []
    for i0 in idx:
        seg = x[i0:i0 + n_win]
        if len(seg) < n_win:
            break
        sd = float(seg.std())
        P = np.abs(np.fft.rfft((seg - seg.mean()) * taper, n_fft)) ** 2
        k = np.flatnonzero(band)[np.argmax(P[band])]
        ratio = float(P[k] / (np.median(P[ref]) + 1e-12))
        # parabolic interpolation on log power around the peak bin
        if 0 < k < len(P) - 1:
            a, b, g = np.log(P[k - 1] + 1e-12), np.log(P[k] + 1e-12), np.log(P[k + 1] + 1e-12)
            d = 0.5 * (a - g) / (a - 2 * b + g) if (a - 2 * b + g) != 0 else 0.0
        else:
            d = 0.0
        freq = (k + d) * fs / n_fft
        at_edge = freq <= lo + 0.03 or freq >= hi - 0.03
        inside = (mt >= t[i0]) & (mt <= t[i0] + c["window_s"])
        frac = float(mr[inside].mean()) if inside.any() else 0.0
        running = bool(ratio >= c["power_ratio_min"] and sd >= c["std_min_ms2"] and not at_edge
                       and frac >= c["running_fraction_min"])
        rows.append({"t_run_s": float(t[i0] + c["window_s"] / 2), "cadence_spm": freq * 60 * spc,
                     "power_ratio": ratio, "std_ms2": sd, "running_fraction": frac, "running": running})
    return pd.DataFrame(rows, columns=["t_run_s", "cadence_spm", "power_ratio", "std_ms2", "running_fraction", "running"])
