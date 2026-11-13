# Analysis pipeline: design note

| | |
| :--- | :--- |
| **Status** | DRAFT v0.1, 13 Nov 2026, for Imran's review before coding |
| **Owner** | Pipeline thread (Claude Code, `analysis/`) |
| **Output contract** | `docs/contracts/analysis-output.md` (draft v0.1) |
| **Inputs** | `docs/contracts/pod-data-file.md` (Firmware, draft v0.1); Sensor Logger export folder (HR, and phone motion as fallback) |

Written by Claude Code (AI) for Imran; see `docs/ai-use.md`. Lecture 4 citations are slide numbers (s.) and transcript lines (L) from `Week 5/SIOT_Lecture4_DataAnalytics.pdf` and its captions file. Literature citations come from the project log's page-cited scan; I have not yet read those papers myself, so I'll read them in full before I implement the gait-event step (stage 5).

## 1. What it does

It turns one run's raw files into one JSON (`<run_id>.analysis.json`) that the dashboard shows and the LLM narrates. All the numbers are computed here, and the LLM only explains them (scope v0.4). Stages are separate modules, so each result can be traced back to its input, its code version and its config:

```mermaid
flowchart LR
  R["1 Readers<br/>pod table, Sensor Logger"] --> Q["2 Quality<br/>rate, gaps, clipping"]
  Q --> S["3 Sync<br/>jump markers, drift"]
  S --> G["4 Segments<br/>run, stops, steady,<br/>early vs late"]
  G --> M["5 Gait<br/>steps, cadence,<br/>contact time, asymmetry"]
  M --> F["6 Fatigue and load<br/>RQ2, RQ3"]
  F --> O["7 Output JSON<br/>metrics, findings,<br/>figure data"]
```

CLI: `python -m runpod run <run folder> [--rpe 7] [--config ...]`, inside the existing `analysis/runpod/` package. Firmware's `decode.py` stays theirs, and I read the pod through its samples table.

## 2. Sources and their roles

| Source | Role now | Role once the pod works | Units after reading |
| :--- | :--- | :--- | :--- |
| Pod samples table (`decode.py`, 500 Hz) | none yet (synthetic test data only) | **Primary movement source** (left and right) | m/s² (gravity included), rad/s, IMU axes |
| Sensor Logger `bluetooth-data-hrs-*.csv` (COROS strap, about 1 Hz) | HR | **HR, permanent** | bpm |
| Sensor Logger phone motion (100 Hz) | Placeholder movement source for plumbing, cadence, segmenting | **Fallback** if a pod fails; also carries the jump marker that times the HR | m/s² |

All the streams are read into one internal form: a time column in seconds on the stream's own clock, value columns whose units are named, and a metadata record (device, body position, nominal rate, role). The Sensor Logger units come from my own check on the threshold run. `Accelerometer.csv` plus `Gravity.csv` matched `AccelerometerUncalibrated.csv` × about 10 (r 0.98 to 0.9997 per axis). So `Accelerometer.csv` is gravity-removed acceleration in m/s², `Gravity.csv` is m/s², and the uncalibrated file is total acceleration in g. I still need to confirm this against Sensor Logger's documentation, and the reader will re-check it on every file (the median of |gravity| should be 9.81).

**Placement rule.** Every stream carries its body position. Contact time and foot-strike angle are only computed from a foot-mounted source. From the phone (thigh pocket, compression tights, on both phone runs) they're marked `not_valid`, not estimated (log, pilot run 1; Bailey and Harle 2015 p.32 via the log: algorithms may be position-specific).

## 3. Methods, and where Lecture 4 applies

| Stage | Method | Lecture 4 link |
| :--- | :--- | :--- |
| Sampling | No resampling of the pod data. 500 Hz gives 2 ms resolution for events lasting tens of ms. The pilot showed about 2% of phone acceleration power in 40 to 50 Hz at 100 Hz, so phone event timing is only coarse | Nyquist, fs > 2fa; impact "tens of milliseconds max" (s.16; L236 to 248) |
| Quality | Per stream: achieved rate and jitter, gaps (interval over 1.5 × nominal), samples lost (expected vs present; pod footer counters), clipping (samples within 1% of ±16 g or ±2000 dps), flat-lines, HR outside 30 to 220 bpm. Reported, never silently fixed | Veracity; the debugging-data story (s.20, s.22; L330 to 376) |
| Cleaning | Only explicit, logged steps: drop a partial final record, mark gaps as missing (no interpolation across gaps), exclude stops from the steady segments. Every exclusion is counted in the output. Outliers are flagged, not dropped | "Explain what you've done"; no dropping outliers for convenience (L870 to 882) |
| Sync | Find the three jumps after at least 2 s standing still: three peaks in |acceleration| above a threshold, 0.4 to 1.5 s apart, at the start and end. The pod-to-phone offset is taken at both markers, and the difference gives clock drift in ppm, corrected linearly. HR is timed by the phone clock it shares with the phone's motion data | Cross-correlation as a sliding dot product (s.31), used to refine the offset around the marker |
| Segmentation | Running vs not running from step rate (energy in the 2 to 4 Hz step band). Stops are not-running spells of 5 s or more. Warm-up and cool-down come from the runner's planned session (e.g. "2 × 15") where given, otherwise from the HR rise and cadence. Steady segments exclude the first 60 s after any stop | Trend and stationarity (s.26) |
| Early vs late | Compare the first vs the last 10 min of steady running (config), only at matched pace (see open question 1). For interval sessions also compare rep 1 vs the last rep | Start simple: descriptives first (s.45) |
| Distributions | Per segment: median, IQR and skew of per-step contact time and stride time. If skew > 1 (config), use medians and say so. Early-vs-late difference with a bootstrap 95% CI over steps | CLT, skewed data needs more samples (s.17, s.50; L256 to 268) |
| Gait (pod only) | Step events from gyroscope pitch angular rate (Falbriard 2018 p.1, via the log; to read in full first): initial contact and toe-off, then contact time, stride time and cadence. Foot-strike angle is secondary and corrected for the standing offset (Falbriard 2020 Table 1 p.8 via the log). Asymmetry between left and right medians; formula **not yet sourced** (log "still to source") | Think in time and frequency (s.45) |
| HR drift | HR slope over steady running (bpm/min), and the early-vs-late mean HR at matched pace. The definition is background knowledge, flagged in the output until it is sourced | |
| Relationship (RQ2) | Per-minute series of contact time, asymmetry and HR. Cross-correlation at lags of ±5 min, after removing a linear trend from each, with the lag and r reported plus a note that per-minute series are autocorrelated, so the effective n is small. Reported as exploratory. If the result isn't meaningful (fewer than 15 steady minutes, or no peak beyond the ACF band), the output says "not computed" and why | Cross-correlation "interpret, not just compute" (L604 to 610); ACF and confidence band (s.32 to 35); non-linear blind spots (s.31); sane claims, Granger only predictive (s.36 to 37; L656 to 680) |
| Session impact (RQ3) | Per run: late-vs-early change in contact time, asymmetry and HR drift, next to session RPE × minutes. Across runs only a table and a scatter, with no significance testing (3 to 5 runs) | "Not asking for significant claims", but reason about the distribution (L256) |

## 4. Reproducibility

- **One config file**, `analysis/config/pipeline.toml`, holds every threshold, window and filter setting. Its SHA-256 is written into each output.
- Each output records: pipeline version, git commit (with a flag if the working tree is dirty), config hash, input file names with sizes and SHA-256 (CRC-32 for pod files), and Python and library versions.
- Tests (pytest): readers on both Sensor Logger runs; synthetic pod-format files with planted gaps, clipping, jump markers, a known clock drift and known step events, so every metric is checked against a known answer.
- Results that go in the report are produced by `python -m runpod ...`, never by hand.

## 5. Assumptions and open questions (for Imran)

1. **Matched pace needs speed.** Neither the pod nor the HR file measures it. **Decided (Imran, 13 Nov):** runs are mainly on the treadmill, so speed comes from a speed schedule in the run notes. Location (GPS) is switched on in Sensor Logger for outdoor runs. Without either, "matched pace" falls back to "matched cadence ±3%", with a caveat in the output.
2. **HR has no jump marker of its own.** The strap is too slow (about 1 Hz) to show jumps, so HR is timed through the phone, and the phone must record its accelerometer on every run. **Decided (Imran, 13 Nov):** the App uploads the whole Sensor Logger export. Bluetooth delivery latency is unknown, so I'll state it as a limitation.
2a. **A missing end marker is handled, not assumed away.** The 27 Oct threshold run has jumps at the start only. With one marker, the pipeline aligns streams at the start, reports drift as `not_computed` (caveat `marker_missing_end`), and records the drift a pod clock could build up over the run as a stated limitation. Phone-only runs need no drift correction, because phone motion and HR share the phone clock.
3. **No independent reference for contact time** since the 10 Nov "no slow-motion video" decision. RQ1 v0.4 still names 240 fps video. This doesn't block the pipeline.
4. **Asymmetry index and HR-drift definitions** need sources before the report uses them.
5. **Pod open questions 3 and 5** (`pod-data-file.md`): Parquet is fine; rotation into a foot frame and calibration belong in the Pipeline.
6. **Privacy:** the output JSON holds per-minute HR. It stays out of the public repo unless Imran decides otherwise, and the App sends only the `llm_input` block to the LLM (contract section 5).
