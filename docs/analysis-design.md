# Analysis pipeline: design note

| | |
| :--- | :--- |
| **Status** | DRAFT v0.1, 13 Nov 2026, for Imran's review before coding |
| **Owner** | Pipeline thread (Claude Code, `analysis/`) |
| **Output contract** | `docs/contracts/analysis-output.md` (draft v0.1) |
| **Inputs** | `docs/contracts/pod-data-file.md` (Firmware, draft v0.1); Sensor Logger export folder (HR, and phone motion as fallback) |

Written by Claude Code (AI) for Imran. Lecture 4 citations are slide numbers (s.) and transcript lines (L) from `Week 5/SIOT_Lecture4_DataAnalytics.pdf` and its captions file. Literature citations come from the project log's page-cited scan; I have not yet read those papers myself, so I'll read them in full before I implement the gait-event step (stage 5).

## 1. What it does

> **Design change (Imran, 23 Nov 2026):** the movement sensors are now two phones on the feet (Sensor Logger, about 100 Hz), read as left and right pods; heart rate comes from a COROS strap via a third phone in a thigh pocket. The ESP32 pods are future work. The pipeline handles both (pipeline 0.5.0); where this note says "pod", it applies to the foot phones too unless stated. See the project log Decisions row of 23 Nov and the worklog of 22 Nov.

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

Updated 16 Nov 2026 to match the code (pipeline 0.4.2); equations and every setting are in `docs/pipeline-methods.html`.

| Stage | Method | Lecture 4 link |
| :--- | :--- | :--- |
| Sampling | No resampling of the pod data. 500 Hz gives 2 ms resolution for events lasting tens of ms. The pilot showed about 2% of phone acceleration power in 40 to 50 Hz at 100 Hz, so phone event timing is only coarse | Nyquist, fs > 2fa; impact "tens of milliseconds max" (s.16; L236 to 248) |
| Quality | Per stream: measured rate vs nominal (caveat over 2%) and interval spread, gaps (interval over 1.5 × the median; HR over 3 s) with samples lost = Σ(round(gap / median) − 1), clipping (samples at 99% of ±16 g or ±2000 dps; or runs of 3 or more equal samples at a channel extreme of at least 4 g or about 500 °/s), flat-lines (all channels unchanged for 1 s or more), HR outside 30 to 220 bpm. Pods: `complete` and footer counters from the decoder (lost = missed ticks + buffer overflows + I²C errors). Reported, never silently fixed | Veracity; the debugging-data story (s.20, s.22; L330 to 376) |
| Cleaning | Only explicit, logged steps: drop a partial final record, mark gaps as missing (no interpolation across gaps), exclude stops from the steady segments. Every exclusion is counted in the output. Outliers are flagged, not dropped | "Explain what you've done"; no dropping outliers for convenience (L870 to 882) |
| Sync | Three-jump marker as flight→landing cycles: flight = \|a\| below 3 m/s² (pieces under 0.10 s apart merged, at least 0.04 s); landing = peak within 0.25 s after it, at least 25 m/s² (phone) or 40 m/s² (pod, placeholder); three landings 0.30 to 0.80 s apart, after a 1.5 s quiet spell ending 0.5 s before the first flight. Searched in the first and last 120 s, each limited to its own half of the recording. Offset refined by cross-correlating standardised \|a\| at 100 Hz (±1 s, accepted if r ≥ 0.5); with both markers, linear drift corrected (ppm). No marker: UTC fallback, else unaligned and flagged. HR is timed by the phone clock it shares with the phone's motion data | Cross-correlation as a sliding dot product (s.31), used to refine the offset around the marker |
| Segmentation | Running from a fine mask (4 s windows every 1 s: dominant frequency at least 2.3 Hz in 1.5 to 4 Hz, and \|a\| std ≥ 3 m/s²). Stops = not-running spells of at least 10 s; running starts and ends with blocks of at least 30 s. With a speed schedule in the run notes, its times count from the start of running and each inner boundary is refined within ±120 s: snapped to the nearest stop (each stop serves one boundary), else to the best single least-squares change point in cadence if the shift is at least 2 steps/min, else kept from the notes and flagged. Without notes, each running block is one steady segment. Cadence itself: 20 s windows every 5 s, Hann taper, zero-padded FFT, peak in 2.3 to 4 Hz (halved band, doubled result for foot pods) refined by parabolic interpolation | Trend and stationarity (s.26); spectra (s.38 to 39) |
| Early vs late | Matched pace = steady segments at the most common treadmill speed in the notes (else cadence within ±3%). Early = 5 min starting 2 min into the first matched segment; late = the last 5 min of the last matched segment, ending 15 s before its end (boundary uncertainty) | Start simple: descriptives first (s.45) |
| Distributions | Per window: skew checked; if \|skew\| > 1 in either window, medians are used and flagged. Late-vs-early change with a moving-block bootstrap 95% CI (60 s blocks, 2,000 resamples, fixed seed), because samples within a run are autocorrelated | CLT, skewed data needs more samples (s.17, s.50; L256 to 268); autocorrelation (s.32 to 35) |
| Gait (pod only) | After Falbriard et al. 2018 (section 7): functional calibration into a foot frame; 30 Hz zero-phase low-pass; cycles mid-swing to mid-swing; IC = k1, TC = t5; contact, stride and swing time per foot. Foot-strike and pre-activation angles by MSDI after Falbriard et al. 2020 (section 8). Asymmetry between left and right medians: symmetry index, Siebers et al. 2021 Eq. 1 (section 9) | Think in time and frequency (s.45) |
| HR drift | HR slope over steady running (bpm/min), and the early-vs-late mean HR at matched pace. The idea is from Takayama and Aoyagi 2025; the slope is our measure of it (caveat `drift_measure_ours`, section 9) | |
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
2a. **A missing end marker is handled, not assumed away.** (Both phone runs turned out to have end markers, confirmed in the raw data on 13 Nov; see the worklog.) With one marker, the pipeline aligns streams at the start, reports drift as `not_computed` (caveat `marker_missing_end`), and records the drift a pod clock could build up over the run as a stated limitation. Phone-only runs need no drift correction, because phone motion and HR share the phone clock.
3. **No independent reference for contact time** since the 10 Nov "no slow-motion video" decision. RQ1 v0.4 still names 240 fps video. This doesn't block the pipeline.
4. **Asymmetry index and HR-drift definitions:** sourced 14 Nov (section 9); the drift slope remains our own measure (caveat `drift_measure_ours`).
5. **Pod open questions 3 and 5** (`pod-data-file.md`): Parquet is fine; rotation into a foot frame and calibration belong in the Pipeline.
6. **Privacy:** the output JSON holds per-minute HR. It stays out of the public repo unless Imran decides otherwise, and the App sends only the `llm_input` block to the LLM (contract section 5).

## 6. Remaining work (14 Nov 2026)

Pipeline 0.4.1 runs end to end on phone data; stages 5 and 6 for pods are tested on synthetic data only. Still to do, most important first.

**Before pod data arrives (about 17 to 18 Nov)**

1. **Stage 5, gait events:** **built 14 Nov (pipeline 0.3.0)** after reading Falbriard 2018 in full (section 7): contact time, stride and swing time per foot, early vs late, asymmetry (sourced 0.4.1, section 9); tested on synthetic pod data only. Foot-strike and pre-activation angles built in 0.4.0 (section 8).
2. **Foot frame and calibration:** **built 14 Nov** as the paper's functional calibration (section 7); the gyro bias and accelerometer offsets are not yet corrected. Pipeline answer to `pod-data-file.md` open question 5 (15 Nov): calibration stays in the Pipeline, the decoder stays raw.
3. **Pod assumptions to check on the first real pod run:** the jump-landing threshold for a foot sensor (`sync.landing_min_ms2_pod`, placeholder); whether a foot in a jump reads near free fall like the thigh; the one-cycle-per-stride cadence rule for foot pods; pod-to-phone and left-to-right alignment; the pod footer counters (samples lost, battery) for RQ5: read since 15 Nov (`runpod.decode` v0.2, format v3), still to see on a real file.

**For the report (any time)**

4. **Contact time vs HR lagged cross-correlation** (RQ2): **built 14 Nov** (`relationships.py`); needs a pod run with at least 15 usable steady minutes in one segment.
5. **Across-run script** (RQ3): **table built 14 Nov** (`python -m runpod compare`, CSV and Markdown); report figures still to do.
6. **Sources read in full** for the asymmetry index formula and the HR drift definition: **done 14 Nov (pipeline 0.4.1)**, section 9.
7. **Small items:** run-notes template (`analysis/config/run_notes.example.json`) and processing time (`provenance.processing_s`) **built 14 Nov**; `analysis-output.md` v0.1 treated as in force as built (Imran, 14 Nov); no separate approval step.


**Checklist for when the pod is ready (agreed with Imran, 14 Nov 2026; pods are future work since 23 Nov)**

First real pod run (two pods, phone and HR strap, jumps at both ends):
- [ ] Calibration: the standing spell is found and the foot frame looks right on real data.
- [ ] Gyro bias and accelerometer offsets: decide whether to correct them (`pod-data-file.md` open question 5).
- [ ] Jump marker: set `sync.landing_min_ms2_pod` from real landings; check that a foot in a jump reads near free fall like the thigh.
- [ ] Cadence rule for foot pods (one cycle per stride, doubled) gives the same cadence as the phone.
- [ ] Alignment: pod to phone and left to right after sync and drift correction.
- [ ] Gait events, contact time and foot angles look plausible on real steps (so far tested on synthetic pods only).
- [ ] Pod footer counters (samples lost, battery) reported for RQ5: reader and quality stage done 15 Nov (synthetic v3 files); check on the first real v3 file.

A dedicated run for RQ2:
- [ ] 30 to 40 min at one treadmill speed, both pods plus HR, jumps at both ends, so the contact time vs HR cross-correlation has at least 15 usable minutes.

Report and other threads:
- [ ] Report figures for the across-run comparison (RQ3); the table already exists (`python -m runpod compare`).
- [ ] App thread: display text for caveat `drift_measure_ours`.

Optional, only if Imran decides:
- [ ] JCA foot-angle method (section 8).
- [ ] Cardiac cost, HR / speed per segment (section 9).
- [ ] An independent reference for contact time (RQ1 v0.4 still names 240 fps video).

Housekeeping:
- [ ] Delete the stale output folder `data/processed/runs/2026-10-27_0653_threshold-run-2x15` (Imran).

## 7. Stage 5 method: gait events (from Falbriard et al. 2018, read in full 14 Nov 2026)

Source: Falbriard M, Meyer F, Mariani B, Millet GP, Aminian K (2018) "Accurate Estimation of Running Temporal Parameters Using Foot-Worn Inertial Sensors", *Front. Physiol.* 9:610, doi:10.3389/fphys.2018.00610. Full text read from the PDF in `Project/papers/` (text pp.1 to 10, Figures 2 and 4 viewed). Page numbers are the journal's.

**Claim ledger**

| Claim used | Where | Supporting text (short) |
| :--- | :--- | :--- |
| Set-up comparable to ours: one IMU on the dorsum of each foot, 3D acc and gyro at 500 Hz, ±16 g and ±2000 °/s | p.2, Methods "IMU Based System" | "measured both 3D acceleration and 3D angular velocity at 500 Hz" |
| Population and conditions: 41 adults (35 analysed), instrumented treadmill, 10 to 20 km/h; 8 km/h trials removed | p.2, p.5 Results | "running speed recorded ranged from 10 to 20 km/h" |
| Functional calibration: Y up from gravity in static standing; rotation about vertical by PCA, assuming most foot rotation is about Z (pitch); Z points to the subject's right, X distal | pp.2 to 3 | "requires static standing periods"; "Principal Component Analysis to find the rotation angle around the ZT axis" |
| Cycles: mid-swing to mid-swing, mid-swing = maximum of pitch angular velocity Ωp, found after a 2nd-order Butterworth low-pass at 60% of the stride frequency (autocorrelation, 5 s sliding window) | p.3 "Gait Cycle Detection" | "cut-off frequency was set at 60% of the stride frequency" |
| Pre-filter: 2nd-order low-pass Butterworth, fc = 30 Hz, on acceleration and angular velocity | p.3 | "(fc = 30 Hz)" |
| Mid-stance = minimum of the angular velocity norm within 30 to 45% of the cycle; IC zone = first zero-crossing of Ωp to mid-stance; TC zone = mid-stance to last zero-crossing of Ωp | p.3 | "minimum within the 30–45% time-range of each mid-swing to mid-swing cycle" |
| IC = minimum of Ωp in the IC zone (k1); TC = minimum of Ωp in the TC zone (t1), or first local maximum of vertical acceleration after t1 (t5) | p.4 Table 1 | k1, t1, t5 rules |
| CT = TC − IC; flight = IC(i+1) − TC(i); swing = IC(i+2) − TC(i); step = IC(i+1) − IC(i) (i alternates feet) | p.3 Eqs 1 to 4 | "CTi = TCi − ICi" |
| Event precision (validation set, median ± IQR): k1 2 ± 1 ms; t1 4 ± 2 ms; t5 4 ± 2 ms. Bias: k1 +11 ms, t1 −21 ms, t5 −4 ms | p.5, p.6 Table 2 | Table 2 validation columns |
| CT error (validation, vs force plate at 7 %BW): (k1, t1) bias −30 ms, precision 4 ms (−13.8%); (k1, t5) bias −15 ms, precision 5 ms (−7.1%) | p.7 Table 3 | Table 3 rows k1 t1, k1 t5 |
| Speed significantly affects the bias of t1, t4, t5 and k8; the t5 median-bias range over speeds is about half that of t1 (10 vs 21 ms), so (k1, t5) is recommended to reduce the speed effect | pp.5, 7 to 8 | "(k1, t5) candidate can be used" |
| A linear correction reduced CT bias to −2 ms (k1, t1) and 1 ms (k1, t5), but its coefficients are shown only as lines in Figure 4, not printed | p.8, Figure 4 | "using the coefficients from the best linear fit" |
| Limitations: possible foot-strike-type effect on IC (bimodal k1 errors); level treadmill running only; uphill/downhill untested | p.8 Discussion | "type of foot-strike employed ... could also introduce an error" |

**Discrepancy noted:** the abstract gives CT bias "less than 12 ± 10 ms" (p.1), the conclusion "less than 15 ± 12 ms" (p.9), and Table 3 gives −15 ms (k1, t5) and −30 ms (k1, t1). The table values are used.

**Our implementation (decisions, mine unless stated)**

- Events: IC = k1, TC = t5 (the paper's speed-robust pair); t1 also computed and reported for comparison. No bias correction (coefficients not published). Absolute contact time therefore carries a known short bias of about 15 ms (Table 3); early vs late comparisons at matched speed are within-runner differences, where a constant bias would largely cancel (my reasoning, not a paper claim; the bias is speed-dependent, which matched speed limits).
- Calibration: Y from the standing spell before the start marker; Z by PCA of the running angular velocity in the horizontal plane, as in the paper; the PCA sign ambiguity resolved with our mounting convention (IMU X arrow to the toe, `pod-data-file.md` s.5).
- Filters zero-phase (forward-backward); the paper does not say whether its filters were causal (my choice, so no filter delay shifts event times).
- Validated range: 10 to 20 km/h on a level treadmill. Steps outside it (e.g. our 7.2 km/h warm-up) get the caveat `outside_validated_speed`.
- Plausibility: contact time 100 to 450 ms and stride 0.5 to 1.5 s kept; others flagged (thresholds in config; the paper's reference CT ranged 132 to 354 ms, p.5).
- One pod gives CT, stride time and swing time; flight time and step time need both feet (Eqs 2 and 4).
- Not from this paper: asymmetry index (section 9); foot-strike angle (section 8).

## 8. Foot pitch angle (from Falbriard et al. 2020, read in full 14 Nov 2026)

Source: Falbriard M, Meyer F, Mariani B, Millet GP, Aminian K (2020) "Drift-Free Foot Orientation Estimation in Running Using Wearable IMU", *Front. Bioeng. Biotechnol.* 8:65, doi:10.3389/fbioe.2020.00065. Full text read from the PDF in `Project/papers/` (pp.1 to 10).

| Claim used | Where | Supporting text (short) |
| :--- | :--- | :--- |
| Same IMU set-up as their 2018 study (dorsum, 500 Hz, ±16 g, ±2000 °/s); 26 runners; level treadmill at 8, 12 and 16 km/h; reference: optical motion capture at 100 Hz | p.2, p.5 | "ran for 45 s at 8, 12, and 16 km/h" |
| Same functional calibration as 2018 (standing period for the vertical, PCA for the mediolateral axis) | p.2 | "as described by Falbriard et al. (2018)" |
| MinRot = time in stance when the norm of the foot angular velocity is minimum | pp.2 to 3 | "the norm of the foot angular velocity is minimum" |
| MSDI: assume the rearfoot flat (aligned with the room frame) at MinRot; integrate forwards and backwards between MinRots and blend them with weights linear in time (Eqs 1 to 5) | p.3 | "awarding higher weight to the estimation originating from the closest MinRot" |
| MSDI assumes a rearfoot strike; the JCA method (two-segment foot model, forefoot-flat assumption, optimised joint centre) removes the remaining drift | pp.3 to 4 | "it supposes that a rearfoot strike is used" |
| Pitch positive when the forefoot is higher than the rearfoot; foot-strike angle = pitch at IC (mean over ±2 samples); pre-activation angle = last local maximum of pitch before IC | p.5 | "the foot strike angle"; "pre-activation pitch angle" |
| Accuracy with IMU-detected events (Table 1, inter-trial median bias / precision): MSDI at IC 3.7° / 2.1°; JCA at IC 0.9° / 2.4°; MSDI at pre-activation 5.0° / 1.2°; JCA at pre-activation 2.0° / 1.6° | p.8 Table 1 | Table 1 rows |
| The authors conclude JCA gives an acceptable pitch angle for strike classification, but "such a conclusion does not hold for the MSDI method" | p.9 | quoted |
| MSDI biases may not extrapolate to other runners or styles, larger biases expected for forefoot strikers; level treadmill only, not uphill or downhill | p.7, p.9 | "we would certainly expect more significant biases in the case of forefoot strikers" |

**Our implementation (decisions, mine):** MSDI only, simplified to the sagittal plane (integrating the pitch rate as a planar angle rather than 3D quaternions); MinRot = the 2018 mid-stance point (minimum angular-velocity norm in 30 to 45% of the cycle). Outputs per foot: foot-strike angle at IC and pre-activation angle, with caveat `msdi_method`, and `outside_validated_speed` outside 8 to 16 km/h. No strike-type classification (the paper advises against it for MSDI). JCA not built: it needs 3D orientation and a joint-centre optimisation that we cannot validate without a reference. Unit test: a known 20° sinusoidal pitch with a 3 °/s gyro bias is recovered within 0.5°.


## 9. Asymmetry and HR drift definitions (sources read in full 14 Nov 2026)

Sources, all read in full from the PDFs in `Project/papers/`:
- Siebers HL et al. (2021) "Comparison of different symmetry indices for the quantification of dynamic joint angles", *BMC Sports Sci Med Rehabil* 13:130, doi:10.1186/s13102-021-00355-4.
- Glassbrook DJ et al. (2018) "The symmetry angle identifies less clinically relevant inter-limb asymmetries than the symmetry index in healthy adults", ISBS Proceedings 36:622 to 625, https://commons.nmu.edu/isbs/vol36/iss1/141 (conference paper).
- Takayama F, Aoyagi A (2025) "Do heart rates of elite marathon runners exhibit room for drift? Implications for durability", *Front. Sports Act. Living* 7:1571498, doi:10.3389/fspor.2025.1571498 (opinion paper).
- Ferri Marini C et al. (2022) "Effect of steady-state aerobic exercise intensity and duration on the relationship between reserves of heart rate and oxygen uptake", *PeerJ* 10:e13190, doi:10.7717/peerj.13190.

**Claim ledger**

| Claim | Source, where | Support |
| :--- | :--- | :--- |
| Symmetry index SI = (X_R − X_L) / (0.5 (X_R + X_L)) × 100% | Siebers 2021, Eq. 1, p.2 | equation |
| SI is described as one of the most frequently used parameters | Siebers 2021, p.2 (citing Błażkiewicz and Wit 2012, not read) | secondary within the paper |
| Siebers' data are walking and stair joint angles (n = 34 analysed), not running contact time | Siebers 2021, pp.3, 5 | methods, Table 1 |
| The same ratio, referenced to the average of both limbs, is "SI_Average" | Glassbrook 2018, Eq. 2, p.623 | equation (left − right in the numerator) |
| SI and the symmetry angle rank people alike but SI reads higher: 9.8 ± 7.6% vs 3.1 ± 2.4%, r = 1.000 | Glassbrook 2018, Table 1 and text, p.624 | n = 15, tibial accelerometers, sprinting |
| The 15% "clinically significant" threshold comes from Knapik et al. 1991 and may not suit other measures | Glassbrook 2018, pp.623 to 625 | Knapik not read, so no threshold used |
| Cardiovascular drift: HR increases despite a constant running speed | Takayama and Aoyagi 2025, p.1 | "when HR increases despite a constant running speed" |
| Cardiac cost = HR / running speed, a potential index of drift | Takayama and Aoyagi 2025, p.1 (citing Shimazu 2020, not read) | definition |
| Drift "generally appears after approximately 15-20 min of aerobic exercise" | Ferri Marini 2022, p.7 (citing Wingo 2015, not read) | quoted |
| Their compliance analysis left out the first 7.5 min of each bout as initial HR kinetics | Ferri Marini 2022, p.8 | methods; n = 8, HR held constant by lowering speed |

**Our implementation (decisions, mine):**
- Asymmetry: Siebers Eq. 1 with right minus left in the numerator, so a positive value means a longer right contact. No threshold, no symmetry angle.
- HR drift: our measure of the sourced idea is the least-squares slope of HR over a steady segment, after `settle_min`, with caveat `drift_measure_ours`. Neither paper gives a slope formula. The 2 min settle time is kept: Ferri Marini's 7.5 min served a different purpose (checking their HR target).
- Not built: cardiac cost (an option, since treadmill speed is in the run notes).
- Implication for our sessions: 15 min reps may sit near the onset Ferri Marini reports, so small drift values are expected.

