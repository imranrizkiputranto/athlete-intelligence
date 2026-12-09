# Report notes: data analysis pipeline

*17 Nov 2026; updated 22 Nov 2026 for pipeline 0.5.0 (foot phones), 23 Nov for the design change and 25 Nov for pipeline 0.6.0 (set-up time, stops, slipping phones; 24 Nov run) and 26 Nov for pipeline 0.7.0 (recommendation flags, CTI-8). Read with the full files listed in section 7; this summary is an index, not a substitute.*

## What's new for the report

*Newest first; one line per finished change that affects the report.*

- 9 Dec · CTI-22, CTI-88 · 29 Nov tempo run from the phones' local recordings at 0.8.0 (`data/processed/runs/2026-11-29_1751_tempo-run/`, commit `5d3f442`, config `b2f7c2d20831`, run notes and RPE 7 as stored on the server): every reported number matches the streamed analysis to the decimal shown, except left-foot valid strides (2,577 of 2,579 local vs 2,557 of 2,561 streamed), cadence change (+2.8% vs +2.7%) and r at lag 0 (0.32 vs 0.31). Streaming lost 992 left-foot samples (0.50%, 11 gaps, 9.61 s); the other phones differ by 0.01 to 0.05%. Local files also have no foot end jumps, so drift stays uncorrected and `low_confidence` still applies. Added to the data release (nine runs; the eight earlier zips unchanged). RQ3 table for the two laced-in runs in section 4 · see section 4 "29 Nov tempo run"
- 2 Dec · housekeeping · One version for the report: every saved output is `runpod` 0.8.0 (`971b278`; 27 Oct re-saved at `127d11a`, same `analysis/` code), config `b2f7c2d20831`; all metric values unchanged since 0.6.1. Processing times updated to the 0.8.0 outputs (22 Oct 4.06 s, 27 Oct 4.25 s, 22 Nov Foot 10.41 s, Shin 3.36 s, 24 Nov 10.89 s); tests 65. Explainer and methods page restamped · see section 1 "Version" and section 4
- 2 Dec · CTI-9 · Raw data prepared for a GitHub Release, with data minimisation (for the security and privacy section): all health and running data published unchanged (Imran's decision, 2 Dec); only device and network identifiers changed: three phone device IDs and two Bluetooth IDs replaced by role pseudonyms (`left_foot`, `right_foot`, `hr_phone`, `coros_strap`, `watch`), the strap's serial suffix removed, the Apple Watch's row and signal-strength file dropped (its name held the runner's first name). Eight runs (22 Oct to 28 Nov), every sample file byte for byte with row counts unchanged; Pipeline on original vs cleaned copies: metrics, findings, flags and `llm_input` identical on all eight. No real ID in the repo, its git history or the release folder. Mapping kept privately, outside the repo. Tool `tools/strip_identifiers.py`; report and spot-check guide `data/STRIPPING.md`; awaiting Imran's spot-check and a re-run after the last CTI-21 run · see `data/README.md`
- 2 Dec · App request (Imran's decision) · Pipeline 0.8.0: `high_session_load` replaced by `high_weekly_load`: this week's load so far (Monday to Sunday, Europe/London, RPE × minutes summed, this run included) above the median of the previous 4 complete weeks (empty weeks count as 0; not evaluated with fewer than 2). Our own rule, no source. The server builds the weekly totals; no saved run has an RPE, so it is not evaluated on any saved output · see section 4 "Recommendation flags"
- 1 Dec · CTI-15 (Pipeline part) · Pipeline 0.7.1: new figure `contact_time_asymmetry_pct`, the symmetry index per 10 s through the run (sign (right − left) / mean × 100, negative = left contact longer), for the dashboard and a possible report figure; median over the run −6.3% on 22 Nov and −0.5% on 24 Nov; no metric changed · see section 5
- 27 Nov · CTI-8 · Pipeline 0.7.0 (commit `c90c0e6`; all six saved outputs re-run at that commit, config SHA-256 starting `72f7078ca365`): seven next-session recommendation flags with thresholds approved by Imran: `hr_drift` late/early HR ≥ 1.025 (Smyth 2022), `hard_session` RPE ≥ 7 (Foster 2001), `asymmetry_high` |SI| ≥ 15% (Glassbrook 2018), and our own `high_session_load`, `contact_time_rose`, `asymmetry_grew`, `low_confidence`; asymmetry change now has a 95% CI (22 Nov +0.3 points, CI −0.6 to 1.4; 24 Nov +2.2, CI 0.8 to 3.3). 22 Nov raises `hr_drift` (1.033), `contact_time_rose`, `low_confidence`; 24 Nov raises `contact_time_rose`, `asymmetry_grew`, `low_confidence`. Files: `analysis/runpod/flags.py`, `pipeline.toml` `[flags]`, contract section 4.11 · see section 4 "Recommendation flags" and section 8 (sources, limits, how to write it up)
- 26 Nov · CTI-18 · File layout the reader needs from streamed data, given to the App thread via the main thread: one Sensor Logger-style folder per phone (`Metadata.csv` plus `Accelerometer.csv`, `Gravity.csv`, `Gyroscope.csv` for a foot phone; `bluetooth-data-hrs-<id>.csv` for the HR phone); `time` kept as integer UTC nanoseconds; a distinct `device id` per phone · see section 2 "Input file layout"
- 26 Nov · CTI-9 · Identifiers in the raw exports listed, and cleaned copies checked: on the 22 Nov Foot Run and the 24 Nov run every metric, finding and `llm_input` is identical after replacing device and Bluetooth IDs with pseudonyms and dropping the Apple Watch row (only the clock names change) · see section 4 "Publishing the raw data"

> **Read first: the main design changed (Imran, 23 Nov).** The movement sensors are now **two iPhone 16 Pro phones strapped on top of the feet** (Sensor Logger, Accelerometer + Gravity + Gyroscope at about 100 Hz). Heart rate is a COROS strap recorded by a **third phone (iPhone 13) in a thigh pocket**. The three phones are aligned by the three-jump markers at the start and end of each run. The **ESP32 pods are future work**: their firmware, decoder, enclosure and contracts stay in the repo as the planned next step, not as the system that produced the results. Why: pod soldering stalled, and the 22 Nov two-phone runs went through every pipeline stage (section 4). Main consequences for the report: 100 Hz rather than 500 Hz (contact time compared within a run, not as an absolute value, caveat `ct_low_rate`); phone mass on the foot may change gait (judgement, not measured); foot placement chosen over the shin because the validated method is for the foot. Decision row: project log Decisions, 23 Nov. Sections below that mention pods describe the pod path that is now future work.

## 1. Scope and status

- **Owns:** `analysis/` (the `runpod` Python package, its config and tests), the output contract `docs/contracts/analysis-output.md`, the method record `docs/analysis-design.md`, and the two pipeline pages `docs/pipeline-explainer.html` and `docs/pipeline-methods.html`. Firmware owns `analysis/runpod/decode.py` and `docs/contracts/pod-data-file.md`; the App owns storage, the dashboard and the LLM call.
- **Version (2 Dec; the report's version unless CTI-22 finds a bug before the 3 Dec freeze):** `runpod` **0.8.0**, commit `971b278`, config SHA-256 starting `b2f7c2d20831`. All six saved outputs were re-run at 0.8.0 (the 27 Oct output was re-saved later the same day at `127d11a`, after its run note was reworded; `analysis/` is identical at both commits, `git_dirty` false). Since 0.6.1 only additions changed the outputs: recommendation flags and the asymmetry-change CI (0.7.0, `c90c0e6`; one 24 Nov finding's confidence went from low to moderate), the asymmetry figure (0.7.1, `4db509d`) and the weekly load flag (0.8.0); every metric value below is unchanged since 0.6.1. Processing times differ between re-runs (machine load), so the values below are from the 0.8.0 outputs. **History:** 0.6.1 `eb4a558` (25 Nov, re-settle time); 0.6.0 `33055f0`; 0.5.0 `f1dec9a`. Not pushed.
- **Real runs analysed:** 22 Oct and 27 Oct (thigh phone only); 22 Nov Test, Foot and Shin runs (two foot phones); 24 Nov steady run at 10.5 km/h (two foot phones, armbands not laced in, five stops). **Every saved output is at pipeline 0.8.0 (see Version), so all numbers below come from one version; the metric values were set by the 0.6.1 re-run of 25 Nov (`eb4a558`) and have not changed since.** At 0.6.1, against their earlier outputs: October identical; 22 Nov Shin Run identical; 22 Nov Foot and Test runs moved by under 0.5 percentage points (set-up trim of the last minute without end jumps, per-minute frame refresh, marker transfer on the Test Run). The superseded folder `data/processed/runs/2026-10-27_0653_threshold-run-2x15` (13 Nov, early detector) is kept on disk but excluded: do not use it (`compare --exclude`). **29 Nov** tempo run at 10.5 km/h (laced in, RPE 7), streamed to the server and re-run at 0.8.0 from the phones' local recordings (9 Dec).
- **Stages built:** 1 readers, 2 quality, 3 sync, 4 running mask, cadence and segments, 5 gait events and foot angles, 6 metrics, 6c contact time vs HR cross-correlation, 7 findings and `llm_input`; plus `python -m runpod compare` (across-run table). Entry point for the App: `runpod.pipeline.analyse_run(pod_files, hr_files, ...)`.
- **Runs on phone data today (Sensor Logger, phone in a thigh pocket):** stages 1 to 4, 6 (cadence, heart rate, HR drift, session load) and 7, on two real runs (22 Oct easy, 27 Oct threshold).
- **Runs on foot phones (main design since 23 Nov):** two iPhone 16 Pro in armbands on the feet, read as left and right pods, plus the HR phone in a thigh pocket. All stages run, including gait events, foot angles, asymmetry and the RQ2 cross-correlation (section 4).
- **Pods (future work):** checks of stage 5 on the 500 Hz pods themselves (pod landing threshold, calibration, footer counters on a real run). Pod stage 5 so far: synthetic data and foot phones. Pod 1's first real format-v3 files (RUN0003 to RUN0006, 15 Nov) are bench recordings of 0.2 to 32 s with no running; they have been read and quality-checked, not analysed (section 4).

## 2. Method summary

All settings live in `analysis/config/pipeline.toml`; its SHA-256 is written into every output (`provenance.config_sha256`). Equations and every setting: `docs/pipeline-methods.html`. Code locations in section 7.

| Stage | Method | Key parameters (`pipeline.toml`) |
| :--- | :--- | :--- |
| 1 Readers | Sensor Logger export (zip or folder) → phone IMU stream (user acceleration + gravity = total acceleration, m/s²; on iOS the sign is flipped to the pod convention, +g up) and HR stream, one clock per phone (`phone:<device id>`); a Sensor Logger export can also be a foot pod (`read_sensor_logger_pod`, with the phone axis that points to the toes); pod `.BIN` (via `decode()`) or decoded Parquet + `.meta.json`. Units checked from the data: median \|gravity\| ≈ 9.81 m/s², and (user + gravity) / uncalibrated ≈ g. Pod v3: `complete`, footer counters and first-sample `start_utc` taken from the decoder | `[units_check]` gravity ± 0.2 m/s², ratio ± 15%; `[input]` max_unzipped_mb 1000 |
| 2 Quality | Measured rate vs nominal, interval spread, gaps and samples lost, clipping (full scale or plateaus at large extremes), flat-lines, HR range; pod footer counters (lost = missed ticks + buffer overflows + I²C errors). Reported, never changes the data | `[quality]` gap_factor 1.5, hr_gap_s 3, rate_tolerance_pct 2, clip 0.99 of full scale, plateau ≥ 3 samples at ≥ 4 g or ≥ 8.7 rad/s, flatline 1 s, HR 30 to 220 bpm |
| 3 Sync | Three-jump marker at start and end: jump = flight (\|a\| < 5 m/s² on the body; < 6 m/s² for at least 0.02 s on a foot) then landing peak; three landings 0.30 to 0.80 s apart after a quiet spell; offset refined by cross-correlation; a phone that misses a set of jumps takes it from a phone that found it (wall clock, then cross-correlation, r ≥ 0.5); linear drift (ppm) corrected when both markers exist; HR timed through the phone clock. `t_run_s` = 0 at the first start landing | `[sync]` search_s 120, spacing 0.30 to 0.80 s, quiet_s 1.5, flight_max 5 m/s² (foot 6, min 0.02 s), landing ≥ 25 m/s² phone / 40 m/s² pod (placeholder), xcorr ±1 s, r ≥ 0.5 |
| 4 Cadence | Spectral: 20 s windows every 5 s, Hann taper, zero-padded FFT of \|a\|, peak in the step band refined by parabolic interpolation; foot pods search half the band and double the result. Fine running mask: 4 s windows every 1 s | `[cadence]` window 20 s, hop 5 s, band 2.3 to 4 Hz, power ratio ≥ 8, σ ≥ 3 m/s², running fraction ≥ 0.8 |
| 4 Segmentation | Only the time between the start and end jumps is the run (set-up before and after is never used; without a marker the first or last 60 s are treated as set-up); stops = 10 s or more without the running rhythm on the reference foot (not orientation); steady segments carry clean intervals (each stop plus a re-settle time of 1 min plus its length, at most 2 min, cut out; pieces under 30 s dropped) for HR and windows, and windows may be pieced together around stops; run-notes speed schedule (minutes from start of running) refined to the nearest stop or a least-squares cadence change point; early window 5 min starting 2 min into the first matched segment, late window the last 5 min of the last matched segment ending 15 s early | `[segments]` setup_trim_s 60, stop_min_s 10, run_block_min_s 30, boundary_search_s 120, min shift 2 steps/min, cadence match ±3%; `[windows]` settle 2 min, resettle_base_min 1, resettle_max_min 2, min_clean_piece_s 30, window 5 min, edge trim 15 s |
| 5 Gait events | After Falbriard et al. 2018: functional calibration (up from standing, pitch axis by PCA, sign from the device's forward axis: pod IMU X, or the phone's `forward_axis`); 30 Hz zero-phase low-pass; cycles mid-swing to mid-swing (pitch rate low-passed at 60% of stride frequency); mid-stance = min \|ω\| in 30 to 45% of cycle; IC = k1 (pitch-rate minimum), TC = t5 (first local max of vertical acceleration after t1); event times interpolated between samples (parabola, background knowledge); stride frequency from the shortest strong autocorrelation lag; calibration from the last still spell before the jumps; for phones, the frame is refreshed every ~60 s of running from the phone's fused gravity at its quietest samples (pauses replaced by neighbours; caveat `sensor_moved` above 10° of tilt) | `[gait]` prefilter 30 Hz, stride window 5 s, mid-swing 0.6, mid-stance 0.30 to 0.45, tc_feature t5 (also below 200 Hz, caveat `ct_low_rate`), frame_update_s 60, frame_outlier_deg 15, moved_caveat_deg 10, contact 100 to 450 ms, stride 0.5 to 1.5 s, validated 10 to 20 km/h |
| 5 Contact time | CT = TC − IC per foot; stride = next IC − IC; swing = next IC − TC; medians per segment and window; late-vs-early % change | as above; caveat `ct_known_bias` (about −15 ms, Falbriard 2018 Table 3) |
| 6 Asymmetry index | Symmetry index (right − left) / mean × 100 (Siebers et al. 2021 Eq. 1) on window medians of contact time; change in percentage points (\|late\| − \|early\|) with a block-bootstrap 95% CI since 0.7.0 (each foot and window resampled) | none; the 15% threshold is used only by the `asymmetry_high` flag |
| 5 Foot angles | MSDI pitch angle (Falbriard et al. 2020), sagittal-plane simplification: flat at each mid-stance, forward and backward integration blended linearly; foot-strike angle at IC (mean ±2 samples), pre-activation angle (last local max before IC); no strike classification | `[gait]` angle_validated_speed_kmh 8 to 16; caveat `msdi_method` |
| 6 HR drift | Least-squares slope of HR vs time per steady segment after settle and before edge trim, each stop and its re-settle time left out (bpm/min), block-bootstrap CI; run value = sample-weighted mean. Idea from Takayama and Aoyagi 2025; slope is the project's own measure | `[windows]`; `[stats]` 2,000 resamples, 60 s blocks, seed 20261113, skew limit 1; caveat `drift_measure_ours` |
| 6 Statistics | Skew check per window (median if \|skew\| > 1); moving-block bootstrap 95% CIs because within-run samples are autocorrelated | `[stats]` |
| 6c Contact time vs HR | Per-minute median CT and mean HR in the longest unbroken clean stretch of a matched segment, linear detrend, Pearson r at lags ±5 min, band 1.96 / √n_eff with n_eff from lag-1 autocorrelations; reported as association only | `[relationships]` max_lag_min 5, min_minutes 15 |
| Across runs (RQ3) | `python -m runpod compare` writes one row per analysis JSON: RPE, session load (RPE × minutes, marker to marker), late-vs-early changes; descriptive, no significance tests | output `data/processed/summary/runs_summary.{csv,md}` |
| 7b Flags (0.7.0) | Seven yes/no recommendation flags from metrics already computed: `hr_drift` (late/early HR ≥ 1.025, Smyth 2022), `hard_session` (RPE ≥ 7, Foster 2001), `high_weekly_load` (week so far above the median of the previous 4 weeks, ours, 0.8.0), `contact_time_rose` (CI above 0, ours), `asymmetry_high` (\|SI\| ≥ 15%, Glassbrook 2018), `asymmetry_grew` (CI above 0, ours), `low_confidence` (slip, missing marker, ≥ 3 stops, < 15 min steady, ours); in the JSON and `llm_input`; the LLM may not re-decide them | `[flags]` |
| 7 Findings | Rule-written sentences from usable metrics (contact, asymmetry, HR, HR drift, cadence; at most 8), "about the same" below 1 bpm or 0.1%; `llm_input` = findings, cited metrics, caveat texts, not-measured list, rules; number-traceability check (`unmatched_numbers`) | `[findings]` max_findings 8 |

**Input file layout (CTI-18, 26 Nov).** What `read_sensor_logger_pod` (`analysis/runpod/readers/sensorlogger.py`) needs from any route, including the App's streamed HTTP Push data reassembled into files. One folder per phone:
- `Metadata.csv`, one row: `version`, `device name`, `recording epoch time` (ms), `recording time`, `recording timezone`, `platform`, `platform version`, `appVersion`, `device id`, `sensors` and `sampleRateMs` (`|`-separated, aligned), `standardisation`.
- Foot phone: `Accelerometer.csv` (gravity removed, m/s²), `Gravity.csv` (m/s²), `Gyroscope.csv` (rad/s), each with `time,x,y,z`; `AccelerometerUncalibrated.csv` (g) optional (units check only).
- HR phone: the same `Metadata.csv`, `Accelerometer.csv` and `Gravity.csv` (the jump marker), and `bluetooth-data-hrs-<id>.csv` with `time,heartRate_bpm`; `BluetoothMetadata.csv` optional (strap name only).
- `time` must be integer UTC nanoseconds (a float or JavaScript number loses precision), and the three motion files are joined on exactly equal `time` values, so timestamps must not be rounded.
- Each phone needs its own `device id`: clocks are named `phone:<first 8 characters>`, and both foot phones report the same device name.
- Source: the reader code and the 24 Nov raw exports (`Project/data/raw/24-11-2026/`); worklog 26 Nov.

## 3. Decisions with reasons (chronological)

| Date | Decision | Reason | Alternatives rejected | Recorded in |
| :--- | :--- | :--- | :--- | :--- |
| 13 Nov | Classical signal processing and descriptive statistics, no machine learning; one config file whose hash goes in every output | Traceable, reproducible numbers; depth of time-series analysis | ML models (few runs, nothing to train on) | Project log Decisions 13 Nov; `analysis-design.md` s.3 to 4 |
| 13 Nov | Matched pace from a treadmill speed schedule in the run notes (Imran) | Most runs are on the treadmill; neither pod nor HR measures speed | GPS (outdoor only, switched on for outdoor runs); cadence matching (kept as fallback with a caveat) | Project log Decisions 13 Nov; contract s.9 |
| 13 Nov | App uploads the whole Sensor Logger export (Imran) | HR has no jump marker; it is timed through the phone clock it shares with phone motion | HR file alone | Project log Decisions 13 Nov |
| 13 Nov | Pipeline writes the findings; the LLM refines wording only, no new or changed numbers or causes (Imran) | Keeps every number traceable for RQ4 | LLM writes findings from metrics | Project log Decisions 13 Nov; contract s.5 |
| 13 Nov | Thigh-phone runs give contact time and other foot metrics as `not_valid` | A pocket phone cannot time foot contact | Estimating contact time from thigh data | `analysis-design.md` s.5; contract s.3 |
| 13 Nov | Jump marker detected as flight→landing cycles, each search in its own half of the recording | Peak picking mistook a strong push-off for a landing at the end of both phone runs and missed a soft third landing (34 m/s²); a raw-CSV check confirmed end jumps on both runs | Three highest peaks | Worklog 13 Nov (later); project log Tests rows 13 Nov (two corrections); `pipeline.toml` comments |
| 13 Nov | Segment boundaries snap to the nearest stop (one boundary per stop) or a cadence change point; 15 s edge trim | Run-notes times are approximate; boundaries are uncertain by about half a cadence window | Using run-notes times as given | Worklog 13 Nov; `segments.py` docstring |
| 13 Nov | Moving-block bootstrap CIs, median when skewed | Within-run samples are autocorrelated; per-step data may be skewed (Lecture 4) | Independent-sample CIs | `analysis-design.md` s.3; `metrics.py` docstring |
| 14 Nov | Gait events after Falbriard et al. 2018 with IC = k1, TC = t5; no bias correction | (k1, t5) bias varies less with speed than (k1, t1) (pp.7 to 8); correction coefficients not printed (p.8) | t1 for toe-off; a linear correction | `analysis-design.md` s.7 |
| 14 Nov | Zero-phase (forward-backward) filtering | No filter delay shifts event times; the paper does not state its choice | Causal filtering | `analysis-design.md` s.7 |
| 14 Nov | Foot angle by MSDI, not JCA | JCA needs 3D orientation and a joint-centre optimisation that cannot be checked without motion capture; only early-vs-late changes are used | JCA; strike-type classification (the paper advises against it for MSDI, p.9) | `analysis-design.md` s.8 |
| 14 Nov | Contact time vs HR cross-correlation needs ≥ 15 usable minutes, detrended, n_eff band | Short autocorrelated series give spurious correlation (Lecture 4) | Raw correlation of trending series | `relationships.py` docstring; `analysis-design.md` s.3 |
| 14 Nov | Asymmetry = symmetry index of Siebers et al. 2021, no threshold | Formula already used matched Eq. 1; the 15% threshold comes from a paper not read | Symmetry angle (Glassbrook et al. 2018: same ranking, smaller values) | `analysis-design.md` s.9; worklog 0.4.1 |
| 14 Nov | HR drift = slope, caveat `drift_measure_ours`; 2 min settle kept | Takayama and Aoyagi define the idea but give no formula; Ferri Marini's 7.5 min exclusion served a different purpose | Unflagged definition; 7.5 min settle | `analysis-design.md` s.9 |
| 14 Nov | Output contract v0.1 treated as in force as built (Imran); changes need Imran's OK and a dated note | App and server already validate against it | Separate approval step | Project log Decisions 14 Nov; contract change log |
| 15 Nov | Pod reader takes metadata from the decoder's `metadata()`; Pipeline answers to pod contract open questions 3 (Parquet default, CSV on request) and 5 (calibration in the Pipeline, decoder raw), awaiting Imran | BIN and decoded Parquet reach the Pipeline identically; raw decoding lets calibration be redone later | Calibration in the decoder | `pod-data-file.md` s.11; worklog 0.4.2 |

| 22 Nov | Foot phones as a pod fallback: Sensor Logger exports read as left and right pods with a forward axis; one clock per phone (Imran agreed the plan) | Pod soldering delayed; three phones must not share one clock | Converting exports to the pod file format by hand; shin placement (the foot method does not apply to the shin) | Worklog 22 Nov; contract change log 0.5.0; `analysis/README.md` |
| 22 Nov | Foot jump settings (flight below 6 m/s² for 0.02 s); body threshold 3 → 5 m/s² | On the feet airborne dips last 20 to 50 ms and rarely go below 3 m/s²; the HR phone in a pocket dipped to about 4 m/s². October markers unchanged | Peak picking | `pipeline.toml` comments; worklog 22 Nov |
| 22 Nov | Event times interpolated between samples; contact times from phones flagged `ct_low_rate` | At 100 Hz medians stuck on the 10 ms grid (169.8, 170.3, 180.3 ms), so changes read as exactly 0 | Means instead of medians only | `gait.py`; worklog 22 Nov |
| 22 Nov | iOS acceleration flipped to the pod convention in the reader | iOS reports gravity downwards (phones at rest, screen up: z = −0.91 g); unconverted, the foot frame came out upside down and the pitch rate changed sign, which first looked like an odd right-foot gait and led to a wrong "t5 not resolved at 100 Hz" conclusion (corrected the same day) | Switching toe-off to t1 at low rates (tried, then reverted) | Worklog 22 Nov (correction entry); HANDOVER 22 Nov |
| 24 Nov | Set-up time: only between the jumps counts; 60 s fallback without a marker (Imran's suggestion); calibration from the last still spell before the jumps | 20 to 30 s of placing and locking phones at each end; the first still second of the recording was set-up, not the run posture | Fixed trim of the first and last minute in every run (kept only as the fallback) | Worklog 24 Nov; `pipeline.toml` |
| 24 Nov | Stops: cut out of HR means, HR drift and windows, plus a re-settle time (2 min in 0.6.0; since 25 Nov, at Imran's request, 1 min plus the stop's length, at most 2 min, tuned on the five 24 Nov stops: recovery took 26 to 123 s); windows may be split; contact time vs HR needs one unbroken stretch | HR dips while standing; with stops included, drift read −0.07 bpm/min and a finding contradicted itself | Splitting the run into separate bouts (too short for windows) | Worklog 24 Nov; `segments.py`, `metrics.py` |
| 24 Nov | Marker transfer between phones | The foot rule missed the right foot's start jumps and the left foot's end jumps although the landings were clear | Loosening the foot thresholds further | Worklog 24 Nov; `sync.py` |
| 26 Nov | Recommendation flags with thresholds sourced where a paper gives one, otherwise our choice (Imran approved the list, 26 Nov); asymmetry change given a CI | Recommendation back in scope (25 Nov); the Pipeline decides, the LLM words; every threshold traceable in config | Thresholds invented without a source; the LLM deciding the recommendation; ACWR, monotony and strain (need weeks of daily loads, including gym) | Contract change log 26 Nov; `pipeline-methods.html` Stage 7b; section 8 |
| 24 Nov | Phone frame refreshed every ~60 s from iOS fused gravity at the quietest samples; pause chunks replaced; caveat `sensor_moved` | Armband phones slipped gradually (right to about 27°, left to 35°); one fixed frame moved late-vs-early contact time by 1 to 3 points | Up from the accelerometer's quietest samples (10 to 60° off: includes the top of the swing); one frame per bout between stops (slip is gradual, not only at stops) | Worklog 24 Nov; `gait.py` |

**Lecture 4 methods applied** (notes `Masters/Modules/Sensing and IoT/Week 5/SIoT Wk5 Data and Analytics.md`; slides `SIOT_Lecture4_DataAnalytics.pdf`; transcript `Lecture 4_ Data _ Analytics_Captions_English (United Kingdom).md`, line numbers L):

| Lecture 4 point | Where | Applied as |
| :--- | :--- | :--- |
| Nyquist: sample above twice the frequency of interest | s.15 to 16; L236 to 248 | No resampling; pods at 500 Hz for events of tens of ms; phone 100 Hz enough for a ~3 Hz step rate |
| Check the distribution; skewed data needs care | s.17, s.50; L256 to 268 | Skew check per window, median when \|skew\| > 1 |
| Veracity; debugging data | s.20, s.22; L330 to 376 | Stage 2 quality checks; units checked from the data |
| Explain any cleaning; do not drop outliers for convenience | L870 to 882 | Checks report, never change data; outliers flagged; exclusions counted |
| Trends and stationarity | s.26; L522 to 532 | Linear detrend before cross-correlation; steady segments |
| Cross-correlation as a sliding dot product; interpret, don't just compute | s.31; L598 to 626 (L604 to 610) | Sync offset refinement; RQ2 lagged cross-correlation |
| ACF and confidence band | s.32 to 35; L626 to 642 | n_eff band; moving-block bootstrap |
| Sane claims; Granger is predictive only | s.36 to 37; L656 to 680 | "Association, not cause" wording; lag direction reported as order only |
| Spectral methods, Fourier | s.38 to 39; L722 to 754 | Spectral cadence and running mask |
| Start simple; no significance claims expected | s.45 to 46, L860 to 864; L256 | Descriptives first; RQ3 table without significance tests |

## 4. Numbers

All phone-run values are from the analysis JSONs written by `runpod 0.8.0` (commit `971b278`, 27 Oct re-saved at `127d11a` with identical `analysis/`; config SHA-256 starting `b2f7c2d20831`; metrics identical to 0.6.1 and to the earlier 0.4.1 outputs): `data/processed/runs/2026-10-27_0653_threshold-2x15/2026-10-27_0653_threshold-2x15.analysis.json` (threshold) and `data/processed/runs/2026-10-22_2024_easy-run-22-oct-2026/2026-10-22_2024_easy-run-22-oct-2026.analysis.json` (easy). Phone in a thigh pocket on both; the 22 Oct export has no HR.

**Quality and sync**

| Quantity | Threshold 27 Oct | Easy 22 Oct | Where in JSON |
| :--- | :--- | :--- | :--- |
| Phone IMU rate (nominal 100 Hz) | 99.422 Hz (−0.58%), 0 gaps, 100% kept | 99.418 Hz (−0.58%), 0 gaps, 100% kept | `quality.streams.phone_imu` |
| HR strap rate (nominal 1 Hz) | 1.001 Hz, 0 gaps, 100% kept | no HR | `quality.streams.hr_strap` |
| Start marker landings | 15.890, 16.372, 16.865 s; spacing 0.483, 0.493 s; peaks 72.1, 70.6, 61.5 m/s² | 18.517, 18.990, 19.453 s; spacing 0.473, 0.463 s | `sync.markers.phone_imu.start` |
| End marker landings | 2475.206, 2475.659, 2476.131 s; peaks 79.4, 99.8, 33.8 m/s² | 3356.488, 3356.960, 3357.473 s | `sync.markers.phone_imu.end` |
| Duration, marker to marker | 41.0 min | 55.6 min | `run.duration_min` |
| Clock drift | not applicable (phone and HR share one clock; caveat `hr_shared_clock`) | not applicable | `sync.clocks` |
| Processing time | 4.25 s | 4.06 s | `provenance.processing_s` (0.8.0 outputs) |

**Segments, cadence and heart rate (threshold run, RPE 6, session load 246 AU)**

| Segment | Duration | Cadence (median) | HR mean | HR drift (95% CI) |
| :--- | :--- | :--- | :--- | :--- |
| Warm-up (7.2 km/h) | 7.61 min | 170.8 steps/min | 142 bpm | |
| Rep 1 (10.9 km/h) | 15.24 min | 175.5 steps/min | 168 bpm | 0.28 bpm/min (0.13 to 0.57) |
| Stop | 0.62 min (37 s, 1381.3 to 1418.3 s) | | | |
| Recovery (7.2 km/h) | 2.56 min | 172.6 steps/min | 148 bpm | |
| Rep 2 (10.9 km/h) | 14.46 min | 176.4 steps/min | 167 bpm | 0.19 bpm/min (0.06 to 0.37) |

- Boundaries: warm-up/rep 1 and recovery/rep 2 placed at cadence change points (shifts 2.8 and 4.7 steps/min); rep 1/recovery at the stop (`segmentation.boundaries`).
- Whole run: running 39.9 min, 1 stop, cadence 175.6 steps/min, HR mean 162 bpm, max 178 bpm; steady-segment HR drift 0.24 bpm/min.
- Late vs early at 10.9 km/h: HR +0.4 bpm (CI −0.8 to 1.2); cadence +0.8% (CI 0.6 to 1.0). Rep 2 vs rep 1 (after settle): HR −1.3 bpm (CI −2.4 to −0.2); cadence +0.4% (CI 0.1 to 0.6).
- Contact time vs HR cross-correlation: `not_computed`, "contact time needs a foot pod" (`relationships`).
- Five findings generated, every number traced to `llm_input` (`findings`).

**Easy run (no run notes):** running 55.0 min, 1 stop (20 s); cadence 171.3 steps/min; late vs early matched by cadence (171.4 steps/min): cadence +0.7% (CI 0.2 to 1.3). One finding.

**Across runs:** `data/processed/summary/runs_summary.csv` (and `.md`) has three rows; the third, `2026-10-27_0653_threshold-run-2x15`, is a stale older output of the same threshold run (Imran to delete the folder; values 41.3 min and 248 AU are from the earlier detector).

**Real pod files (pod 1, format v3, bench recordings, 15 Nov):** `data/interim/pods/pod1/pod1_RUN000{3,4,5,6}.meta.json` (decoded by Firmware's `runpod.decode` v0.2).

| File | Samples | Duration | Measured rate | Gaps over 3 ms | Kept | Complete | Stop |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| RUN0003 | 112 | 0.222 s | 500.009 Hz | 0 | 100% | true | button |
| RUN0004 | 6,482 | 12.962 s | 500.0 Hz | 0 | 100% | true | button |
| RUN0005 | 15,905 | 31.808 s | 500.0 Hz | 0 | 100% | true | button |
| RUN0006 | 4,983 | 9.964 s | 500.0 Hz | 0 | 100% | true | sleep |

Read through the Pipeline's `read_pod` and `check_stream` on 17 Nov: all four `pod_right`, `pod_complete` true, firmware samples lost 0, no quality caveats (worklog 17 Nov). Clock not set (`clock_source` none). Not analysed further: no running in them.

**Tests:** `analysis/tests/`, 65 of 65 pass (`uv run --with-requirements requirements.txt python -m pytest`, 2 Dec, pipeline 0.8.0; 64 on 26 Nov; 54 on 25 Nov; 48 on 22 Nov; 43 on 17 Nov). Known-answer results (project log Tests rows 13 and 14 Nov; worklog):

| Test | Planted | Result |
| :--- | :--- | :--- |
| Clock drift | known offset and drift, jumps at both ends | recovered within 30 ppm |
| HR drift | 0.5 bpm/min in two segments | recovered within ±0.05 bpm/min |
| Gait events | synthetic foot pods, two mounting angles | IC within 5 ms, contact time within 6 ms, mounting yaw within 2° |
| Contact-time rise | 214 → 234 ms (left), 214 → 244 ms (right) over 13 min | +4.1% and +6.0%, 95% CIs above zero |
| MSDI angle | 20° sinusoidal pitch with 3 °/s gyro bias | within 0.5° |
| Cross-correlation | 2 min lag | lag found |
| Pod v3 reader | complete, no footer, bad CRC; BIN vs Parquet | flags correct, first-sample UTC exact, identical metadata |
| Findings | one invented number | caught by `unmatched_numbers` |
| 100 Hz gait (0.5.0) | synthetic foot sensor at 100 Hz, contact rising 214 → 234 ms | no strides dropped; landing-time spread 0.2 ms; rise recovered within 3 ms |
| Foot jumps (0.5.0) | 30 ms airborne dip to 4.5 m/s² | found on a foot sensor, not on a thigh sensor |
| Windows around stops (0.6.0) | stop near the end of a steady segment | late window pieced together, never crossing the stop or the 2 min after it |
| Marker transfer (0.6.0) | second phone with no airborne dips, clock 1.7 s later | marker transferred within 20 ms |
| Slipping phone (0.6.0) | up vector turning 20° over 10 min with one 80° pause minute | pause replaced; tilt ends at 19° ± 2 |
| Set-up posture (0.6.0) | phone flat during set-up, then strapped on | calibration uses the strapped-on posture |

Independent check: a script reading the raw phone CSVs without pipeline code reproduced the quality numbers exactly and confirmed both runs' end markers (worklog 13 Nov, later; project log Tests 13 Nov).

End-to-end through the App (upload and processing times, RQ4 number checks) are the App thread's results: project log Tests rows 14 Nov and the App's report notes.


**Foot phones, 22 Nov** (pipeline 0.8.0, commit `971b278`; values unchanged since 0.6.1; armbands laced in to the shoelaces, Imran 24 Nov): `data/processed/runs/2026-11-22_2014_foot-run/`, `..._2048_shin-run/`, `..._2008_test-run/` (`*.analysis.json`). Raw exports (read only): `Project/data/raw/22-11-2026/` (Imran). Two iPhone 16 Pro on the feet (left 100.09 Hz, right 99.85 Hz), iPhone 13 in the right thigh pocket with the COROS strap (99.42 Hz; HR 1.00 Hz). All streams: 0 gaps, 0 lost, no clipping caveats.

| Quantity | Foot Run (8 km/h mostly; 7.3 and briefly 9 km/h early) | Shin Run | Where |
| :--- | :--- | :--- | :--- |
| Start marker landings (left, right, HR phone) | 6.440, 6.429, 5.919 s on each phone's clock (right aligned by cross-correlation r = 0.86) | 45.381, 45.424, 44.387 s | `sync.markers`, `sync.clocks` |
| End marker | none (no end jumps): drift not corrected; the last 60 s count as set-up | found on all three; drift right vs left 3 ppm, HR phone vs left 154 ppm | `sync.clocks` |
| Running | 29.2 min, cadence 169.5 steps/min | 8.0 min, cadence 169.9 steps/min | `metrics` |
| Strides (valid), TC feature | left 2,473 (2,473), right 2,474 (2,474), t5; largest tilt 5.8° left, 3.1° right | not computed (shin) | `gait` |
| Contact time | left 356.3 ms, right 333.7 ms | | `contact_time_ms.whole.*` |
| Late vs early (matched by cadence) | left +1.1% (CI 0.7 to 2.2), right +0.8% (CI 0.2 to 1.8) | windows too short | `contact_time_ms.late_vs_early.*` |
| Asymmetry | −6.6% early, −6.9% late (right shorter) | | `contact_time_asymmetry.*` |
| Foot-strike / pre-activation angle | left 12.0° / 18.7°, right 8.9° / 15.9° | | `foot_strike_angle_deg`, `preactivation_angle_deg` |
| Heart rate | mean 155 bpm; drift 0.19 bpm/min (CI 0.05 to 0.29); late vs early +4.9 bpm (CI 3.2 to 6.8) | mean 160 bpm; drift 0.08 bpm/min (CI −0.84 to 0.22) | `hr_*` |
| Contact time vs HR | 26 min, n_eff 27.6, band ±0.37, peak r −0.51 at lag 0 (exploratory) | not computed | `relationships` |
| Processing time | 10.41 s | 3.36 s | `provenance.processing_s` (0.8.0 outputs) |

Test Run (4.2 min): the right foot's markers were transferred from the left foot (r = 0.80); left contact 359.8 ms, right 337.2 ms. Diagnostics reported in the worklog (22 Nov), from scripts not kept in the repo: flight time between feet medians 5 and 22 ms (positive); t5 − t1 IQR 37 to 41 ms (left), 52 to 61 ms (right); neither phone moved in its armband (gravity direction within about 3° over the run). `runs_summary.csv` now has these three runs too.
**Messy run, 24 Nov** (pipeline 0.8.0, commit `971b278`; values unchanged since 0.6.1): `data/processed/runs/2026-11-24_2102_steady-run/`. Raw (read only): `Project/data/raw/24-11-2026/`. 10.5 km/h treadmill; armbands not laced in; five stops to re-strap; 20 to 30 s of set-up at each end. Streams: left 100.09 Hz, right 99.85 Hz, pocket 99.42 Hz, HR 1.00 Hz; 0 gaps, 0 lost.

| Quantity | Value | Where |
| :--- | :--- | :--- |
| Markers | start: left 21.479 s, right transferred from left (r = 0.90), pocket 20.914 s; end: right 1705.545 s, left transferred from right (r = 0.86), pocket 1704.974 s | `sync.markers` |
| Clock drift | right vs left 6 ppm, HR phone vs left 21 ppm | `sync.clocks` |
| Duration (jumps to jumps), running, stops | 28.1 min; 24.5 min running; 5 stops (26, 23, 15, 82, 12 s) | `run`, `segmentation.running` |
| Windows (run seconds) | early 160.6 to 460.6; late 1076.6 to 1195.6 and 1397.6 to 1576.6 (298 s) | `segmentation.windows.*.intervals` |
| Strides (valid); frame refreshes | 2,068 (2,068) per foot; 25 per foot, 3 replaced on the left; tilt max 35.4° left, 26.5° right | `gait` |
| Cadence | 174.3 steps/min; late vs early +1.8% (CI 1.5 to 2.2) | `cadence_spm.*` |
| Contact time | left 289.5 ms, right 287.6 ms; late vs early left +4.1% (CI 2.7 to 5.3), right +0.5% (CI −0.8 to 1.5); all with `sensor_moved` | `contact_time_ms.*` |
| Asymmetry | +0.7% early, −2.8% late | `contact_time_asymmetry.*` |
| Heart rate | mean 172 bpm; drift +0.06 bpm/min (CI −0.32 to 0.44); late vs early +3.0 bpm (CI −8.0 to 7.0) | `hr_*` |
| Contact time vs HR | not computed: longest unbroken stretch 6 min | `relationships` |
| Processing time | 10.89 s | `provenance.processing_s` (0.8.0 outputs) |

**Recommendation flags (pipeline 0.7.0, commit `c90c0e6`, saved outputs re-run 27 Nov; `flags` in each analysis JSON).** `null` = not evaluated (data missing). No November run has an RPE, so `hard_session` and the load flag are `null` on every run; the 27 Oct run (RPE 6) gives `hard_session` false and the load flag null (no history passed). Since 0.8.0 (2 Dec) the load flag is `high_weekly_load` (weekly, replacing `high_session_load`).

| Flag | 22 Nov Foot Run | 24 Nov | Where in JSON |
| :--- | :--- | :--- | :--- |
| `hr_drift` | **raised**: 157 vs 152 bpm, ratio 1.033, level low; matched by cadence (no speed entered) | not raised: 178 vs 175 bpm, ratio 1.017 | `flags[0]` |
| `contact_time_rose` | **raised**: left +1.1% (CI 0.7 to 2.2), right +0.8% (CI 0.2 to 1.8) | **raised**: left +4.1% (CI 2.7 to 5.3); right +0.5% (CI −0.8 to 1.5) | `flags[3]` |
| `asymmetry_high` | not raised: −6.6% early, −6.9% late | not raised: 0.7% early, −2.9% late | `flags[4]` |
| `asymmetry_grew` | not raised: +0.3 points (CI −0.6 to 1.4) | **raised**: +2.2 points (CI 0.8 to 3.3) | `flags[5]`; `contact_time_asymmetry.late_vs_early.both.ci95` |
| `low_confidence` | **raised**: no end marker | **raised**: both phones moved, 5 stops, longest unbroken steady stretch 6 min | `flags[6]` |

The 24 Nov asymmetry growth and left-foot contact-time rise come with `low_confidence` (both phones slipped), so they are not fatigue evidence. Adding the asymmetry CI changed one 24 Nov finding's confidence from low to moderate; nothing else changed on any run.

**29 Nov tempo run: local recordings vs the streamed copy (CTI-22, 9 Dec).** Local: `data/processed/runs/2026-11-29_1751_tempo-run/` (0.8.0, `5d3f442`, config `b2f7c2d20831`); raw (read only) `Project/data/raw/29-11-2026/`. Streamed: the hosted analysis (`GET /api/runs/run_6b0c6e8a4ed887361c31c227`, runpod 0.7.1, generated 2 Dec 09:46 UTC; metrics unchanged in 0.8.0). Same run notes (Tempo Run, treadmill, 10.5 km/h, RPE 7); windows matched by speed (early 174 to 474 s, late 1521 to 1821 s) in both.

| Quantity | Streamed | Local | Field |
| :--- | :--- | :--- | :--- |
| Valid strides | L 2,557 of 2,561; R 2,577 of 2,577 | L 2,577 of 2,579; R 2,577 of 2,577 | `gait.<side>.valid_steps`, `steps` |
| Contact time, late vs early (95% CI) | L +6.3% (4.7 to 7.7); R +2.3% (1.2 to 3.2) | L +6.3% (4.7 to 7.6); R +2.3% (1.2 to 3.2) | `contact_time_ms.late_vs_early.*` |
| Asymmetry | 3.0% → −0.9%; change −2.1 points (−4.0 to −0.9) | same | `contact_time_asymmetry.*` |
| HR drift (95% CI) | −0.09 bpm/min (−0.24 to −0.01) | same | `hr_drift_bpm_per_min.seg02.both` |
| Cadence, late vs early | +2.7% (2.1 to 3.3) | +2.8% (2.3 to 3.3) | `cadence_spm.late_vs_early.both` |
| Markers | start: right foot and HR phone found, left foot from the right (r 0.83); end: HR phone only | same | `sync.markers` |
| Drift corrected | no (`drift_not_corrected`) | no | `caveats`, `sync.clocks` |
| `low_confidence` | raised (end marker missing) | raised (same reason) | `flags` |
| Contact time vs HR | 27 min, band ±0.42, r 0.31 at lag 0, peak 0.40 at +5 min: none detected | r 0.32 at lag 0, otherwise same | `relationships[0]` |
| Samples (left / right / HR phone / strap) | 197,424 / 198,046 / 197,112 / 1,982 | 198,416 / 198,058 / 197,179 / 1,983 | `quality.streams.*.samples` |
| Left-foot gaps | 11, 9.61 s in total, longest 3.22 s; 962 samples lost | none | `quality.streams.pod_left.gaps`, `samples_lost` |

Streaming lost 0.50% of the left foot's samples and at most 0.05% on the other phones (the counts also differ slightly at the recording edges); the left foot's gaps cost 20 resolvable strides but changed no reported result beyond the last decimal. The local files confirm the missing end jumps on both feet, so the run stays low confidence. The phones were not swapped on any run, so whether the left-right difference is gait or mounting stays open (no swap-run finding).

**RQ3, the two laced-in runs (RPE as stored on the server; local 22 Nov output has no RPE):**

| Run | RPE | Minutes | Load (AU) | Contact time, late vs early | Asymmetry, early → late | HR drift (bpm/min) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 22 Nov Foot | 6 | 31.0 | 186 | L +1.1%, R +0.8% | −6.6% → −6.9% | 0.19 (0.05 to 0.29) |
| 29 Nov tempo | 7 | 33.0 | 231 | L +6.3%, R +2.3% | 3.0% → −0.9% | −0.09 (−0.24 to −0.01) |

Sources: `run.rpe`, `run.duration_min` (recording length; no end marker on either run), `run.session_load_au` on the hosted runs `run_…c262` and `run_…c227`; metrics as above. Two runs: descriptive only, no correlation.

**Clock drift across runs (report as a range):** between the two foot phones 3 ppm (22 Nov Shin Run) and 6 ppm (24 Nov); the iPhone 13 against the foot phones 154 ppm (22 Nov Shin Run) and 21 ppm (24 Nov); the Test Run's 67 ppm (HR phone) comes from a 4-minute recording. Over 30 min, 154 ppm is about 0.3 s, negligible for HR at one reading per second.

Effect of the frame refresh on this run (worklog 24 Nov, diagnostic scripts not kept): late vs early contact time with one fixed frame +0.7% left, −1.3% right. The left foot's per-minute contact time still partly tracks its tilt (r = 0.36; right −0.43), so the left +4.1% is not a clean fatigue result; the laced-in 22 Nov run remains the better contact-time evidence.

**Publishing the raw data: identifiers (CTI-9, 26 Nov).** All 14 exports in `Project/data/raw/` were read (nothing edited).
- Identifying fields: `Metadata.csv` `device id` (one per phone: two iPhone 16 Pro, one iPhone 13); in the HR phone's `BluetoothMetadata.csv`, the COROS strap's ID and serial suffix and a row for the runner's Apple Watch whose name contains the runner's first name; Bluetooth IDs in the file names `bluetooth-<id>.csv` and `bluetooth-data-hrs-<id>.csv` and in the HR phone's `Metadata.csv` `sensors` list. `HeartRate.csv`, `WatchLocation.csv`, `WristMotion.csv` and `Annotation.csv` are empty; no location data in any export.
- Cleaning rule that keeps results identical: replace each ID with a stable, distinct pseudonym everywhere (contents and file names), drop the watch's row and its RSSI file, strip the strap serial. Blanking the device ID would merge both foot phones onto one clock.
- Check: 22 Nov Foot Run and 24 Nov run, original vs cleaned copies (scratch only): every metric, finding and `llm_input` identical; only the clock names under `sync.clocks` and `provenance`/`sources` differ; no real ID left. Saved analysis JSONs contain device-ID prefixes, so outputs published with the data must be re-run on the cleaned copies.
- Source: worklog 26 Nov ("Help for SEN-9, SEN-15 and SEN-18"); check script kept by the Pipeline thread (session scratch, not in the repo).

## 5. Figures and tables available or to make

- `docs/pipeline-explainer.html`: overview with schematic figures, plus two worked examples with real-data figures: "See it on a real run" (22 Nov Foot Run: jumps on three phones, spectrum, average stride per foot, contact time per minute, the iOS sign error) and "A messy run" (24 Nov: stops timeline with what HR and the windows use, per-minute phone tilt). Earlier schematic set: (pipeline flow, three-jump marker, cadence spectrum, segment timeline, pitch rate over one stride with IC/TC, output and LLM boundary). Schematic or illustrative values only.
- `docs/pipeline-methods.html`: every stage with numbered equations (1.1 to 7.1), settings table, known-answer test table, MSDI blending figure, references. Prints to PDF (methods appendix candidate).
- Analysis JSON `figures` section (per run): `hr_bpm`, `cadence_spm`, `segments`, `windows`, `markers`, `contact_time_ms_left` / `_right` (10 s medians), `contact_time_asymmetry_pct` (0.7.1: symmetry index per 10 s, (right − left) / mean × 100, same bins; run medians −6.3% on 22 Nov, −0.5% on 24 Nov; noisy bin to bin, so read the early and late window values for conclusions); the App dashboard renders these (App thread).
- `data/processed/summary/runs_summary.md`: across-run table (RQ3).
- **To make:** report figures for RQ3 (per-run late-vs-early changes vs session load); a raw \|a\| plot of a real three-jump marker; a segment timeline of the threshold run with cadence and HR; pod-data figures once pod runs exist.

## 6. Open items (leave as placeholders in the report)

- **Foot phones:** lace the armbands in (24 Nov slipped); a steady laced-in run at 10 km/h or faster, 30 to 40 min with no stops, for the contact time vs HR check; whether the 6.6% left-right contact-time difference is gait or mounting (swap the phones between feet on one run); Foot Run speed-change times unknown (matched by cadence); 8 km/h is below the validated 10 to 20 km/h; no reference for contact time; phone mass may change gait (judgement, not measured).
- **First real pod run:** calibration on real data, pod jump-landing threshold (`landing_min_ms2_pod` placeholder), whether a foot reads near free fall in a jump, the foot-pod cadence rule, pod-to-phone and left-to-right alignment, gait events and angles on real steps, footer counters on a real run, gyro bias and accelerometer offsets.
- **RQ2 run:** 30 to 40 min at one treadmill speed, both foot phones laced in plus the HR phone and strap, jumps at both ends, no stops (at least 15 unbroken usable minutes).
- **No independent reference for contact time:** slow-motion video was dropped (10 Nov decision); RQ1 v0.4 still names 240 fps video. Accuracy rests on Falbriard et al. 2018.
- **Unconfirmed:** the 27 Oct end-jump marker contradicts Imran's memory of no end jumps (data reading only); HR strap Bluetooth delay unknown; HR settle time of 2 min is background knowledge.
- **Pending approvals:** pod contract answers to open questions 3 and 5 (Imran).
- **App:** display text for `ct_low_rate`; clock names in `sync.clocks` are now `phone:<device id>`.
- **Optional, not built:** JCA foot angles; cardiac cost (HR / speed); flight and step time (need both feet); CI for the asymmetry change.

## 7. Source index (read these in full)

| File | What is in it |
| :--- | :--- |
| `running-pod/docs/analysis-design.md` | s.1 to 2 what it does and sources; **s.3 methods with Lecture 4 links (updated 16 Nov)**; s.4 reproducibility; s.5 assumptions; s.6 remaining work and pod-ready checklist; **s.7 Falbriard 2018 claim ledger**; **s.8 Falbriard 2020 ledger**; **s.9 asymmetry and HR drift ledger** |
| `running-pod/docs/pipeline-methods.html` | Full methods: equations, settings, origin tags (paper, ours, background), tests, references |
| `running-pod/docs/pipeline-explainer.html` | Plain-language overview with figures |
| `running-pod/docs/contracts/analysis-output.md` | Output JSON: metric object (s.3), sections (s.4), `llm_input` (s.5), caveat codes (s.6), change log |
| `running-pod/docs/contracts/pod-data-file.md` | Pod file format v3 (Firmware); Pipeline review under s.11 |
| `running-pod/analysis/README.md` | How to run, test and compare |
| `running-pod/analysis/config/pipeline.toml` | Every setting, with comments giving the reason |
| `analysis/runpod/readers/sensorlogger.py`, `readers/pod.py`, `readers/archive.py` | Stage 1: Sensor Logger reader, units checks and iOS sign conversion; `read_sensor_logger_pod` (foot phones); pod reader; safe zip extraction |
| `analysis/runpod/quality.py` | Stage 2: `check_stream` |
| `analysis/runpod/sync.py` | Stage 3: `find_marker` (flight→landing), `_xcorr_refine`, `synchronise` (offsets, drift) |
| `analysis/runpod/cadence.py` | Stage 4: `running_mask`, `cadence_series` (spectral cadence) |
| `analysis/runpod/segments.py` | Stage 4: `segment_run` (stops, boundaries, change points), `choose_windows` |
| `analysis/runpod/gait.py` | Stage 5: `find_static`, `foot_frame` (calibration), `detect_steps` (Falbriard 2018 events), `msdi_pitch` (Falbriard 2020) |
| `analysis/runpod/metrics.py` | Stage 6: `compute_metrics`, `compute_gait_metrics`, `boot_stat`, `boot_slope` (block bootstrap), `_diff_metrics` |
| `analysis/runpod/relationships.py` | Stage 6c: `contact_vs_hr`, `lagged_xcorr` |
| `analysis/runpod/findings.py` | Stage 7: `build_findings`, `build_llm_input`, `numbers_in`, `unmatched_numbers`, caveat texts |
| `analysis/runpod/pipeline.py`, `compare.py`, `__main__.py` | `analyse_run` entry point; across-run table; command line |
| `analysis/tests/` | 65 tests (11 in `test_flags`, since 0.7.0 and 0.7.1): `test_readers`, `test_quality`, `test_stages`, `test_gait`, `test_extras`, `test_pipeline`, `test_archive`, `test_phonepods` (foot phones, 0.5.0), `test_robustness` (set-up, stops, marker transfer, slip, 0.6.0); synthetic data builders in `conftest.py` |
| `data/processed/runs/2026-10-27_0653_threshold-2x15/*.analysis.json` | Sample full output (threshold run, phone only) |
| `data/processed/runs/2026-11-22_2014_foot-run/*.analysis.json` | Sample full output with two foot phones and HR (all stages; written by 0.5.0) |
| `data/processed/runs/2026-11-24_2102_steady-run/*.analysis.json` | Output of a run with stops and slipping phones (0.6.0): clean intervals, split windows, transferred markers, frame refresh report |
| `running-pod/docs/decisions.md` | A1, A3, A4, A8, A9 (App decisions that use the Pipeline); D12 (file v2 with UTC start, sync jumps as alignment) |
| `running-pod/docs/worklog.md` | Pipeline entries: "2026-11-13 (Pipeline thread)" and "2026-11-13, later" sections; "2026-11-14 (Pipeline thread)"; entries headed **Pipeline 0.4.0**, **0.4.1** (end of the 14 Nov App section), **Pipeline 0.4.2**, **Pipeline methods page**, **Design note section 3**, the 17 Nov pod-file check, and the 22 Nov entries (**Two-phone foot and shin runs**, **Pipeline 0.5.0**, **Correction: the right-foot "problem" was an iOS sign error**), 23 Nov (**Main design: two foot phones**) and 24 to 25 Nov (**Pipeline 0.6.0: set-up time, mid-run stops, slipping phones**) |
| `Cowork OS/Masters/Modules/Sensing and IoT/Project/00-project-log.md` | Decisions rows 13 Nov (matched pace, whole export, findings wording, design note and contract) and 14 Nov (contract in force); Tests rows 13 Nov (stages 1 to 2; 0.2.0; two end-marker corrections) and 14 Nov (stage 5; 0.4.0); Sources read rows 14 Nov (four papers) |
| `Cowork OS/Masters/Modules/Sensing and IoT/HANDOVER.md` | Pipeline log lines 13 to 17 Nov |
| `Week 5/SIoT Wk5 Data and Analytics.md` (and transcript) | Lecture 4 sections cited in section 3 |

## 8. Literature used by this thread

PDFs in `Cowork OS/Masters/Modules/Sensing and IoT/Project/papers/Read/`. Claim ledgers with quotations in `analysis-design.md` s.7 to 9.

| Source | Used for | Pages, tables, sections used | Access |
| :--- | :--- | :--- | :--- |
| Falbriard et al. (2018) *Front. Physiol.* 9:610, doi:10.3389/fphys.2018.00610 | Calibration, cycles, IC/TC, contact time, accuracy | pp.2 to 3 (set-up, calibration); p.3 (filters, cycles, mid-stance, Eqs 1 to 4); p.4 Table 1 (k1, t1, t5); p.6 Table 2; p.7 Table 3; pp.7 to 8 (speed effect, linear correction, Fig. 4); p.8 limitations. Abstract (p.1) and conclusion (p.9) differ from Table 3; table used | Read in full |
| Falbriard et al. (2020) *Front. Bioeng. Biotechnol.* 8:65, doi:10.3389/fbioe.2020.00065 | MSDI foot pitch, strike and pre-activation angles | p.2 (set-up, 8/12/16 km/h); pp.2 to 3 (MinRot); p.3 Eqs 1 to 5 (MSDI); pp.3 to 4 (JCA); p.5 (angle definitions, sign); p.8 Table 1; pp.7, 9 (limits, MSDI not for classification) | Read in full |
| Siebers et al. (2021) *BMC Sports Sci. Med. Rehabil.* 13:130, doi:10.1186/s13102-021-00355-4 | Symmetry index | p.2 Eq. 1; pp.3, 5 (walking and stairs, n = 34) | Read in full |
| Glassbrook et al. (2018) ISBS Proceedings 36:622 to 625 | No threshold; symmetry angle rejected | p.623 Eqs 1 to 3; p.624 Table 1 (SI 9.8 ± 7.6% vs SA 3.1 ± 2.4%, r = 1.000); pp.623 to 625 (15% threshold origin) | Read in full |
| Takayama and Aoyagi (2025) *Front. Sports Act. Living* 7:1571498, doi:10.3389/fspor.2025.1571498 | Definition of cardiovascular drift; cardiac cost (not built) | p.1. Opinion paper, no new data | Read in full |
| Ferri Marini et al. (2022) *PeerJ* 10:e13190, doi:10.7717/peerj.13190 | When drift appears; settle-time comparison | p.7 (drift after about 15 to 20 min, citing Wingo 2015); p.8 (first 7.5 min excluded) | Read in full |
| Haddad et al. (2017) *Front. Neurosci.* 11:612 | Session RPE (load = RPE × minutes) | Calculation and Table 2 only, per project log Sources | Partial |
| DESE71003 Lecture 4 (Week 5) | Statistical and signal methods | Section 3 table above | Slides, transcript and notes |
| Knapik et al. 1991; Wingo 2015; Zifchock et al. 2008; Shimazu et al. 2020; Błażkiewicz and Wit 2012; Maunder et al. 2021 (source of Smyth's 1.1 / 1.2 groups) | Cited inside the papers above | none | **Not read**: no claims made from them |

**Read 26 Nov for CTI-8 (recommendation flags). Thresholds approved by Imran on 26 Nov and built in pipeline 0.7.0 (config `[flags]`).**

| Source | Proposed use | Sections read and what they say | Access |
| :--- | :--- | :--- | :--- |
| Smyth et al. (2022) *Sports Med.* 52:2283 to 2295, doi:10.1007/s40279-022-01680-5 | HR drift flag: late/early ratio of HR at matched speed ≥ 1.025 | s.2.3 (p.2285 to 2286): decoupling = (%HRmax / speed relative to critical speed) per 5 km segment, magnitude = 35 to 40 km relative to 5 to 10 km; onset = first segment from which decoupling stays "above 1.025". s.2.4: low < 1.1, moderate ≥ 1.1 and < 1.2, high ≥ 1.2 "as previously suggested [19]" (Maunder et al. 2021, not read). s.4.1 (p.2291): the groups are "an arbitrary classification"; 1.025 is "again, an arbitrary threshold representing a 2.5% increase". Table 2: overall 1.16 ± 0.22, onset 25.2 ± 9.9 km (n = 82,303 recreational marathon runners, Strava). s.4.3 (p.2292): after onset, speed fell 11.3% while HR "only increased by 1.6% (or ~ 2 bpm)", so their decoupling was mostly slowing, not HR rising. s.4.5: HR kinetics differ from VO2; heat and dehydration raise HR and were not considered. Caveats for us: marathon segments, not 5 min windows in a 30 min run; on a treadmill at fixed speed the ratio reduces to HR late/early | Read in full (PDF), 26 Nov |
| Foster et al. (2001) *J. Strength Cond. Res.* 15(1):109 to 115 | Hard-session flag: session RPE ≥ 7; load = RPE × minutes | Fig. 1 (p.111): modified CR-10, 0 Rest, 1 Very, Very Easy, 2 Easy, 3 Moderate, 4 Somewhat Hard, 5 Hard, 7 Very Hard, 10 Maximal (6, 8, 9 unlabelled); rating asked about 30 min after the session ("How was your workout?"). p.111: exercise score = duration × session RPE. Table 4: session-RPE scores consistently higher than the summated HR-zone score but consistently related (12 cyclists, 14 basketball players; no runners). p.113 to 114: monotony and strain come from a weekly diary (Table 5); no threshold for a high-load session is given. Note: two Table 5 rows do not multiply out as printed (5 × 180 shown as 940; 8 × 75 shown as 390) | Read in full (scanned PDF read as page images), 26 Nov |
| Haddad et al. (2017) *Front. Neurosci.* 11:612, doi:10.3389/fnins.2017.00612 | Secondary confirmation of the CR-10 anchors | Table 1 reproduces Foster's Fig. 1; load = RPE × minutes (87 × 4 = 348 A.U.). No numeric high-load thresholds in the part read | Table 1, method sections and Table 2 to Dellavalle and Haas 2012 read verbatim (web); rest not read. Cite Foster 2001 for the scale |
| Glassbrook et al. (2018), as above | Asymmetry flag: \|SI\| ≥ 15% | p.623: "15% was used as the threshold for clinically significant asymmetry" (citing Knapik 1991 and Zifchock 2006, not read); pp.624 to 625: Knapik's 15% came from isokinetic hip and knee strength in female athletes and "has been applied to a variety of lower-limb measures"; healthy adults' SI 9.8 ± 7.6% with 5 of 15 above 15% (tibial acceleration, sprinting). Weak support for gait contact time | Read in full (PDF), 26 Nov |
| Apte et al. (2021) *Front. Physiol.* 12:646042, doi:10.3389/fphys.2021.646042 | Direction only for the contact-time flag (fatigue lengthens contact) | Abstract and Results: contact time showed "an increasing behavior"; Table 2: contact time significant in 17 of 20 studies; no magnitudes (in Supplementary Material 1, not read); no asymmetry or HR findings; Discussion: ≥ 500 Hz for heel impact, 200 Hz for kinematic parameters (citing Mitschke 2017) | Abstract to Limitations read verbatim (web); rest of Limitations, Conclusion and refs 1 to 75 not read; table arrows are images |

**For the Report thread: how to write the flags up (26 Nov).**
- What they are: seven yes/no signals the Pipeline computes from its own metrics after each run (`flags` in the analysis JSON); the LLM words a next-session recommendation from them and may not add or re-decide one (rule in `llm_input`). Contract section 4.11; methods page Stage 7b, equation (7.2).
- Cite as: Smyth et al. 2022 for `hr_drift` (decoupling onset 1.025; groups 1.1 and 1.2), Foster et al. 2001 for `hard_session` (CR-10 7 = "Very Hard") and for load = RPE × minutes, Glassbrook et al. 2018 for `asymmetry_high` (15%), Apte et al. 2021 for the direction of `contact_time_rose` only. `high_weekly_load` (was `high_session_load` before 0.8.0), `contact_time_rose`, `asymmetry_grew` and `low_confidence` are our own rules; say so.
- Limits to state: Smyth's cut-offs are called arbitrary by its authors and come from marathon segments (and their decoupling was mostly slowing, not HR rising); Foster's 7 is a scale label, validated against HR-based load in cyclists and basketball players, not runners; the 15% asymmetry threshold comes from strength tests and is questioned by Glassbrook; Apte gives no magnitudes. Foster's Table 5 has two rows that do not multiply out: do not copy it.
- Results to use: the table "Recommendation flags" in section 4. Bibliography entries: `pipeline-methods.html` References (SM22, FO01, AP21, G18).
- Do not cite: Maunder 2021, Knapik 1991 (not read).

**Background knowledge (flagged in code and pages, not for citation as sourced):** an accelerometer at rest reads +g upwards; near-zero \|a\| in free fall; parabolic interpolation of a spectral peak; the moving-block bootstrap and the 60 s block length; n_eff = n(1 − ρxρy)/(1 + ρxρy) and the 1.96/√n_eff band; the 2 min HR settle time; parabolic interpolation of event times; iOS reporting acceleration with gravity pointing down (checked against the 22 Nov phones at rest); iOS's fused gravity estimate as the up direction while moving (checked against the standing calibration on 22 Nov); the re-settle rule after a stop (1 min plus the stop length, at most 2 min: a project choice tuned on five stops of one run, not a literature value). All thresholds tagged "ours" in `pipeline-methods.html` are project choices tuned on the phone runs, not literature values.
