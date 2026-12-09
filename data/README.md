# data/

Everything in this folder except this file and `STRIPPING.md` is git-ignored.

- `raw/`: files copied off the pods (binary logs) and Sensor Logger exports. Never edited.
- `interim/`: decoded and aligned tables produced by `analysis/`.
- `processed/`: per-step and per-run features used by the coach.
- `publish/`: cleaned copies for the public release, made by `tools/strip_identifiers.py` (CTI-9). Not committed; uploaded to a shared Google Drive folder instead (too large for git).

## Published data (shared folder)

**Where:** a shared Google Drive folder, readable by anyone with the link, no sign-in needed. **Link: [Athlete Intelligence data v1.0](https://drive.google.com/drive/folders/1ar2kXurITdTQlTCLrYQcF5yQ5inHVIyH?usp=sharing)** Files: one zip per run (`<run_id>.zip`, the Sensor Logger exports of every phone in that run), `analysis-outputs.zip` (the Pipeline's analysis JSON for each run, computed from the cleaned copies), `strip-manifest.csv` (every change, file by file) and `SHA256SUMS.txt`.

**What is published:** nine runs from 22 Oct to 29 Nov 2026: two single-phone runs in October, three runs on 22 Nov, one on 24 Nov, two walking tests on 28 Nov and the 29 Nov tempo run (its local recordings; the same run was also streamed to the server). All health and running data are published unchanged: motion samples, heart rate, timestamps, time zone, RPE and run notes.

**What is removed:** device and network identifiers only, as data minimisation. Phone device IDs become `left_foot`, `right_foot`, `hr_phone`; Bluetooth IDs become `coros_strap` and `watch` (in contents and file names); the strap's serial suffix is removed; the Apple Watch's row and its signal-strength file are dropped (its name contained the runner's first name). The full rule, per-run changes and the spot-check guide are in [`STRIPPING.md`](STRIPPING.md). The mapping from real IDs to pseudonyms is kept privately and is not published.

**Checksums:** `SHA256SUMS.txt` in the shared folder; the same values are listed per run in `STRIPPING.md`. Check a download with `shasum -a 256 -c SHA256SUMS.txt`.

**Reproduce the analysis** (from the repo root, with [uv](https://docs.astral.sh/uv/)): unzip a run and `analysis-outputs.zip`, then

```bash
uv run --with-requirements analysis/requirements.txt python tools/strip_identifiers.py reproduce <unzipped run folder> analysis/<run_id>.analysis.json <output>.json
```

This runs the Pipeline with the set-up recorded in the published analysis (run notes, RPE, which folder is which foot, the foot phones' forward axis) and prints whether the metrics, findings, flags and LLM input match the published file (checked on the 24 Nov and 27 Oct runs on 2 Dec and the 29 Nov run on 9 Dec: identical). The plain CLI (`python -m runpod run <folder>`) treats every phone as a pocket phone and has no run notes, so its results differ for the foot-phone runs. Running the Pipeline on the original and the cleaned copies gives identical metrics, findings, flags and LLM input; only the clock names, which come from the device IDs, and the file list differ (see `STRIPPING.md`).

**Consent:** I, Imran Rizki Putranto, am the only person whose data appear in this release. I recorded all of it myself between 22 October and 3 December 2026 for my MSc Sensing and IoT project at Imperial College London, and I consent to its publication here so that the analysis can be reproduced. The release includes my heart rate, motion data, recording times, perceived exertion ratings and run notes, published unchanged on purpose; only device and network identifiers were removed or pseudonymised (see `STRIPPING.md`).
