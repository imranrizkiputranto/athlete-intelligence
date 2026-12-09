# Identifier stripping: report and spot-check guide (CTI-9)

*Pipeline thread, 2 Dec 2026. Tool: `tools/strip_identifiers.py`. Rule decided by Imran on 2 Dec: all health and running data are published unchanged; only device and network identifiers are removed or pseudonymised.*

## What changes, and nothing else

| Identifier | Where | Treatment |
| :-- | :-- | :-- |
| Phone device IDs (2 × iPhone 16 Pro, 1 × iPhone 13) | `Metadata.csv` `device id` | Replaced by `left_foot`, `right_foot`, `hr_phone` (stable and distinct: the reader keys each phone's clock on this ID, so blanking it would merge the foot phones onto one clock) |
| Bluetooth IDs (COROS strap, Apple Watch) | `BluetoothMetadata.csv` `id`; `bluetooth-<id>.csv` `id` column; file names `bluetooth-<id>.csv`, `bluetooth-data-hrs-<id>.csv`; the HR phone's `Metadata.csv` `sensors` list | Replaced by `coros_strap`, `watch` |
| COROS strap serial suffix | `BluetoothMetadata.csv` `name`, `localName` | Removed; "COROS HEART RATE" and "COROS HR" kept |
| Apple Watch row (its name contains the runner's first name) and its RSSI-only file | `BluetoothMetadata.csv`; `bluetooth-watch.csv` | Dropped (not used by the Pipeline) |
| `.DS_Store` | export folders | Dropped (macOS folder file, not data) |

Kept byte for byte: every sensor file, heart rate, timestamps and time zone, `Annotation.csv`, empty files. No location data, IP address or secret pattern was found in any export (checked by the tool on every file). The 27 Oct run note said "Imran's recollection"; at Imran's request (2 Dec) it now reads "My recollection" in the saved and published analysis outputs (the raw exports never contained it).

The real-ID mapping is `Project/data/private/id-map.csv` in Cowork: outside the repo, never published.

## Re-running (after the last run)

Add each new run to `RUNS` in `tools/strip_identifiers.py` (its run ID and its folder under `Project/data/raw/`), then from the repo root:

```bash
uv run --with-requirements analysis/requirements.txt python tools/strip_identifiers.py strip
```

```bash
uv run --with-requirements analysis/requirements.txt python tools/strip_identifiers.py analyse
```

`strip` cleans every run into `data/publish/raw/<run_id>/`, checks each cleaned folder for real IDs (full and first 8 characters, contents and file names), the first name and secret patterns, zips each run into `data/publish/release/`, writes `strip-manifest.csv` and `SHA256SUMS.txt`, and refreshes the report below. `analyse` runs the Pipeline on each original and cleaned copy, compares them, writes the cleaned outputs to `data/publish/analysis/` and `release/analysis-outputs.zip`. Zips use a fixed timestamp, so an unchanged run keeps its checksum. A new phone or Bluetooth device stops the tool; add it to the map first (`map --force` rebuilds it from all runs).

## Spot-check guide for Imran

About 10 minutes: all seven checks on one run, then the one-line script for checks 2, 5 and 7 on every run. Paste into macOS Terminal. Every command that "prints nothing" passes when it prints nothing.

**Set up** (the 24 Nov run; for another run change `RUN`, `SRC` and the subfolder names in check 3):

```bash
P="$HOME/Documents/Cowork OS/Masters/Modules/Sensing and IoT/Project"; R="$HOME/Desktop/Cursor/running-pod/data/publish"
MAP="$P/data/private/id-map.csv"; RUN=2026-11-24_2102_steady-run; SRC=24-11-2026
ORIG="$P/data/raw/$SRC"; CLEAN="$R/raw/$RUN"; ZIP="$R/release/$RUN.zip"
```

**1. Read the strip report.** Read the run's table in the report below (old values show only their first 4 characters). Passes if only the identifiers in the table above appear.

**2. No real IDs left** (contents, then file names). Prints nothing:

```bash
cut -d, -f1 "$MAP" | tail -n +2 | cut -c1-8 | while read p; do grep -rIil "$p" "$CLEAN"; find "$CLEAN" -iname "*$p*"; done
```

**3. Health and motion data untouched.** `cmp` prints nothing; the line counts match in pairs:

```bash
cmp "$ORIG/Left_Pod/Accelerometer.csv" "$CLEAN/Left_Pod/Accelerometer.csv"
```

```bash
cmp "$ORIG"/HRM/bluetooth-data-hrs-*.csv "$CLEAN/HRM/bluetooth-data-hrs-coros_strap.csv"
```

```bash
wc -l "$ORIG/Left_Pod/Accelerometer.csv" "$CLEAN/Left_Pod/Accelerometer.csv" "$ORIG"/HRM/bluetooth-data-hrs-*.csv "$CLEAN/HRM/bluetooth-data-hrs-coros_strap.csv"
```

**4. Eyeball one run.** Opens the original and cleaned metadata in Quick Look; compare with the run's table below:

```bash
qlmanage -p "$ORIG/HRM/Metadata.csv" "$CLEAN/HRM/Metadata.csv" "$ORIG/HRM/BluetoothMetadata.csv" "$CLEAN/HRM/BluetoothMetadata.csv" >/dev/null 2>&1
```

**5. The zip is what you checked.** The ID search prints nothing, and the two checksums are equal:

```bash
rm -rf /tmp/zcheck && mkdir /tmp/zcheck && unzip -q "$ZIP" -d /tmp/zcheck && cut -d, -f1 "$MAP" | tail -n +2 | cut -c1-8 | while read p; do grep -rIil "$p" /tmp/zcheck; find /tmp/zcheck -iname "*$p*"; done
```

```bash
shasum -a 256 "$ZIP"; grep "$RUN.zip" "$R/release/SHA256SUMS.txt"
```

**6. Results unchanged.** Read the "Pipeline, original vs cleaned" line under the run below. Passes if metrics, findings, `llm_input` and flags are identical; the only other difference allowed is the list of export file names.

**7. No secrets.** Prints nothing:

```bash
grep -rIil -e authorization -e api_key -e openrouter -e phone_keys -e "sk-" "$CLEAN"
```

**Checks 2, 5 and 7 on every run at once** (after the set-up line). Prints one `OK` line per zip, and nothing else when all pass:

```bash
cd "$R/release" && shasum -a 256 -c SHA256SUMS.txt && for z in *.zip; do rm -rf /tmp/zcheck && mkdir /tmp/zcheck && unzip -q "$z" -d /tmp/zcheck && cut -d, -f1 "$MAP" | tail -n +2 | cut -c1-8 | while read p; do grep -rIil "$p" /tmp/zcheck; find /tmp/zcheck -iname "*$p*"; done; grep -rIil -e authorization -e api_key -e openrouter -e phone_keys -e "sk-" /tmp/zcheck; done; rm -rf /tmp/zcheck
```

When all pass, tell the Pipeline or main thread "CTI-9 spot-checked" (acceptance criterion 5); then the files in `data/publish/release/` can be uploaded to the shared folder (CTI-24, CTI-88).

## Report (generated by the tool)

<!-- report:start -->

### 2026-10-22_2024_easy-run-22-oct-2026

Source `Easy_Run_-_22_Oct_2026-2026-10-22_20-24-19`; zip 88.6 MB, SHA-256 `16f2feb685ef4dbb29547984b65d9d919c5c8440d4eca7a88fce6ce307ca3de9`; 12 files copied byte for byte.

| File | Change | Field | Old | New | Rows before | Rows after |
| :-- | :-- | :-- | :-- | :-- | --: | --: |
| `Metadata.csv` | changed | device id | bf69… | hr_phone | 1 | 1 |

Pipeline, original vs cleaned: metrics identical, findings identical, llm_input identical, flags identical; 12 metrics. Other differences (besides provenance and sources): none.

### 2026-10-27_0653_threshold-2x15

Source `Threshold_Run_-_2x15_-2026-10-27_06-53-47`; zip 65.4 MB, SHA-256 `229e7ec866ff8d6632c5a1d7667d0e7bbfa8bb781642db7ed9486889ac6e3201`; 12 files copied byte for byte.

| File | Change | Field | Old | New | Rows before | Rows after |
| :-- | :-- | :-- | :-- | :-- | --: | --: |
| `BluetoothMetadata.csv` | changed | row dropped (Apple Watch) | e0ca… |  | 2 | 1 |
| `BluetoothMetadata.csv` | changed | name (serial suffix) | CORO… | COROS HEART RATE | 2 | 1 |
| `BluetoothMetadata.csv` | changed | localName (serial suffix) | CORO… | COROS HR | 2 | 1 |
| `BluetoothMetadata.csv` | changed | id | 8ff0… | coros_strap | 2 | 1 |
| `Metadata.csv` | changed | device id | bf69… | hr_phone | 1 | 1 |
| `Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `Metadata.csv` | changed | sensors (Bluetooth file name) | e0ca… | watch | 1 | 1 |
| `Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `bluetooth-coros_strap.csv` | renamed | file name | 8ff0… | bluetooth-coros_strap.csv | 6 | 6 |
| `bluetooth-coros_strap.csv` | changed | id (6 rows) | 8ff0… | coros_strap | 6 | 6 |
| `bluetooth-data-hrs-coros_strap.csv` | renamed | file name | 8ff0… | bluetooth-data-hrs-coros_strap.csv | 2475 | 2475 |
| `bluetooth-watch.csv` | dropped | Apple Watch RSSI file |  |  | 10 |  |

Pipeline, original vs cleaned: metrics identical, findings identical, llm_input identical, flags identical; 32 metrics. Other differences (besides provenance and sources): `.sensor_logger_export.files`.

### 2026-11-22_2008_test-run

Source `22-11-2026/Test Run`; zip 23.9 MB, SHA-256 `aaaf4ca798012dc092f90769866a852e0bca56159a3a5544558c32588c80152c`; 30 files copied byte for byte.

| File | Change | Field | Old | New | Rows before | Rows after |
| :-- | :-- | :-- | :-- | :-- | --: | --: |
| `.DS_Store` | dropped | macOS folder file |  |  |  |  |
| `HRM/BluetoothMetadata.csv` | changed | row dropped (Apple Watch) | e0ca… |  | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | name (serial suffix) | CORO… | COROS HEART RATE | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | localName (serial suffix) | CORO… | COROS HR | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | id | 8ff0… | coros_strap | 2 | 1 |
| `HRM/Metadata.csv` | changed | device id | bf69… | hr_phone | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | e0ca… | watch | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HRM/bluetooth-coros_strap.csv` | renamed | file name | 8ff0… | HRM/bluetooth-coros_strap.csv | 3 | 3 |
| `HRM/bluetooth-coros_strap.csv` | changed | id (3 rows) | 8ff0… | coros_strap | 3 | 3 |
| `HRM/bluetooth-data-hrs-coros_strap.csv` | renamed | file name | 8ff0… | HRM/bluetooth-data-hrs-coros_strap.csv | 284 | 284 |
| `HRM/bluetooth-watch.csv` | dropped | Apple Watch RSSI file |  |  | 4 |  |
| `Left Pod/Metadata.csv` | changed | device id | 1ec7… | left_foot | 1 | 1 |
| `Right Pod/Metadata.csv` | changed | device id | 0074… | right_foot | 1 | 1 |

Pipeline, original vs cleaned: metrics identical, findings identical, llm_input identical, flags identical; 20 metrics. Other differences (besides provenance and sources): `.sensor_logger_export.files`.

### 2026-11-22_2014_foot-run

Source `22-11-2026/Foot Run`; zip 148.0 MB, SHA-256 `871c0b9fe0e8e59dda0389c934339615b4eedab0a4ffe400831cd8ac9c81ee07`; 30 files copied byte for byte.

| File | Change | Field | Old | New | Rows before | Rows after |
| :-- | :-- | :-- | :-- | :-- | --: | --: |
| `.DS_Store` | dropped | macOS folder file |  |  |  |  |
| `HRM/BluetoothMetadata.csv` | changed | name (serial suffix) | CORO… | COROS HEART RATE | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | localName (serial suffix) | CORO… | COROS HR | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | id | 8ff0… | coros_strap | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | row dropped (Apple Watch) | e0ca… |  | 2 | 1 |
| `HRM/Metadata.csv` | changed | device id | bf69… | hr_phone | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | e0ca… | watch | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HRM/bluetooth-coros_strap.csv` | renamed | file name | 8ff0… | HRM/bluetooth-coros_strap.csv | 4 | 4 |
| `HRM/bluetooth-coros_strap.csv` | changed | id (4 rows) | 8ff0… | coros_strap | 4 | 4 |
| `HRM/bluetooth-data-hrs-coros_strap.csv` | renamed | file name | 8ff0… | HRM/bluetooth-data-hrs-coros_strap.csv | 1862 | 1862 |
| `HRM/bluetooth-watch.csv` | dropped | Apple Watch RSSI file |  |  | 8 |  |
| `Left Pod/Metadata.csv` | changed | device id | 1ec7… | left_foot | 1 | 1 |
| `Right Pod/Metadata.csv` | changed | device id | 0074… | right_foot | 1 | 1 |

Pipeline, original vs cleaned: metrics identical, findings identical, llm_input identical, flags identical; 37 metrics. Other differences (besides provenance and sources): `.sensor_logger_export.files`.

### 2026-11-22_2048_shin-run

Source `22-11-2026/Shin Run`; zip 55.6 MB, SHA-256 `7da0dc310ad700f15123192a275cb5e98d62ba9e2f475387eb3fe8c9a8ccca7e`; 30 files copied byte for byte.

| File | Change | Field | Old | New | Rows before | Rows after |
| :-- | :-- | :-- | :-- | :-- | --: | --: |
| `.DS_Store` | dropped | macOS folder file |  |  |  |  |
| `HRM/BluetoothMetadata.csv` | changed | row dropped (Apple Watch) | e0ca… |  | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | name (serial suffix) | CORO… | COROS HEART RATE | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | localName (serial suffix) | CORO… | COROS HR | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | id | 8ff0… | coros_strap | 2 | 1 |
| `HRM/Metadata.csv` | changed | device id | bf69… | hr_phone | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | e0ca… | watch | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HRM/bluetooth-coros_strap.csv` | renamed | file name | 8ff0… | HRM/bluetooth-coros_strap.csv | 19 | 19 |
| `HRM/bluetooth-coros_strap.csv` | changed | id (19 rows) | 8ff0… | coros_strap | 19 | 19 |
| `HRM/bluetooth-data-hrs-coros_strap.csv` | renamed | file name | 8ff0… | HRM/bluetooth-data-hrs-coros_strap.csv | 702 | 702 |
| `HRM/bluetooth-watch.csv` | dropped | Apple Watch RSSI file |  |  | 23 |  |
| `Left Pod/Metadata.csv` | changed | device id | 1ec7… | left_foot | 1 | 1 |
| `Right Pod/Metadata.csv` | changed | device id | 0074… | right_foot | 1 | 1 |

Pipeline, original vs cleaned: metrics identical, findings identical, llm_input identical, flags identical; 13 metrics. Other differences (besides provenance and sources): `.sensor_logger_export.files`.

### 2026-11-24_2102_steady-run

Source `24-11-2026`; zip 137.7 MB, SHA-256 `1815656704ea19ca30b401e8b90a2006382f46b5a67f007522264f6d68c8b01b`; 30 files copied byte for byte.

| File | Change | Field | Old | New | Rows before | Rows after |
| :-- | :-- | :-- | :-- | :-- | --: | --: |
| `.DS_Store` | dropped | macOS folder file |  |  |  |  |
| `HRM/BluetoothMetadata.csv` | changed | name (serial suffix) | CORO… | COROS HEART RATE | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | localName (serial suffix) | CORO… | COROS HR | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | id | 8ff0… | coros_strap | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | row dropped (Apple Watch) | e0ca… |  | 2 | 1 |
| `HRM/Metadata.csv` | changed | device id | bf69… | hr_phone | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | e0ca… | watch | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HRM/bluetooth-coros_strap.csv` | renamed | file name | 8ff0… | HRM/bluetooth-coros_strap.csv | 13 | 13 |
| `HRM/bluetooth-coros_strap.csv` | changed | id (13 rows) | 8ff0… | coros_strap | 13 | 13 |
| `HRM/bluetooth-data-hrs-coros_strap.csv` | renamed | file name | 8ff0… | HRM/bluetooth-data-hrs-coros_strap.csv | 1735 | 1735 |
| `HRM/bluetooth-watch.csv` | dropped | Apple Watch RSSI file |  |  | 11 |  |
| `Left_Pod/Metadata.csv` | changed | device id | 1ec7… | left_foot | 1 | 1 |
| `Right_Pod/Metadata.csv` | changed | device id | 0074… | right_foot | 1 | 1 |

Pipeline, original vs cleaned: metrics identical, findings identical, llm_input identical, flags identical; 37 metrics. Other differences (besides provenance and sources): `.sensor_logger_export.files`.

### 2026-11-28_1523_walk-wifi

Source `28-11-2026/15-23-30`; zip 11.0 MB, SHA-256 `05edc3227964f5dd27d4a52faf4f3675578d9d5dcadab4d20f28be444ae19886`; 21 files copied byte for byte.

| File | Change | Field | Old | New | Rows before | Rows after |
| :-- | :-- | :-- | :-- | :-- | --: | --: |
| `.DS_Store` | dropped | macOS folder file |  |  |  |  |
| `HR/BluetoothMetadata.csv` | changed | name (serial suffix) | CORO… | COROS HEART RATE | 2 | 1 |
| `HR/BluetoothMetadata.csv` | changed | localName (serial suffix) | CORO… | COROS HR | 2 | 1 |
| `HR/BluetoothMetadata.csv` | changed | id | 8ff0… | coros_strap | 2 | 1 |
| `HR/BluetoothMetadata.csv` | changed | row dropped (Apple Watch) | e0ca… |  | 2 | 1 |
| `HR/Metadata.csv` | changed | device id | bf69… | hr_phone | 1 | 1 |
| `HR/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HR/Metadata.csv` | changed | sensors (Bluetooth file name) | e0ca… | watch | 1 | 1 |
| `HR/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HR/bluetooth-coros_strap.csv` | renamed | file name | 8ff0… | HR/bluetooth-coros_strap.csv | 23 | 23 |
| `HR/bluetooth-coros_strap.csv` | changed | id (23 rows) | 8ff0… | coros_strap | 23 | 23 |
| `HR/bluetooth-data-hrs-coros_strap.csv` | renamed | file name | 8ff0… | HR/bluetooth-data-hrs-coros_strap.csv | 193 | 193 |
| `HR/bluetooth-watch.csv` | dropped | Apple Watch RSSI file |  |  | 23 |  |
| `Left Pod/Metadata.csv` | changed | device id | 1ec7… | left_foot | 1 | 1 |
| `Right Pod/Metadata.csv` | changed | device id | 0074… | right_foot | 1 | 1 |

Pipeline, original vs cleaned: metrics identical, findings identical, llm_input identical, flags identical; 0 metrics. Other differences (besides provenance and sources): `.sensor_logger_export.files`.

### 2026-11-28_1530_walk-mobile-data

Source `28-11-2026/15-30-33`; zip 33.8 MB, SHA-256 `650501cdab84914c9c55e5cadae2c73f5a4fb77e716f7041f3b4008c7dd06397`; 21 files copied byte for byte.

| File | Change | Field | Old | New | Rows before | Rows after |
| :-- | :-- | :-- | :-- | :-- | --: | --: |
| `.DS_Store` | dropped | macOS folder file |  |  |  |  |
| `HR/BluetoothMetadata.csv` | changed | row dropped (Apple Watch) | e0ca… |  | 2 | 1 |
| `HR/BluetoothMetadata.csv` | changed | name (serial suffix) | CORO… | COROS HEART RATE | 2 | 1 |
| `HR/BluetoothMetadata.csv` | changed | localName (serial suffix) | CORO… | COROS HR | 2 | 1 |
| `HR/BluetoothMetadata.csv` | changed | id | 8ff0… | coros_strap | 2 | 1 |
| `HR/Metadata.csv` | changed | device id | bf69… | hr_phone | 1 | 1 |
| `HR/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HR/Metadata.csv` | changed | sensors (Bluetooth file name) | e0ca… | watch | 1 | 1 |
| `HR/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HR/bluetooth-coros_strap.csv` | renamed | file name | 8ff0… | HR/bluetooth-coros_strap.csv | 9 | 9 |
| `HR/bluetooth-coros_strap.csv` | changed | id (9 rows) | 8ff0… | coros_strap | 9 | 9 |
| `HR/bluetooth-data-hrs-coros_strap.csv` | renamed | file name | 8ff0… | HR/bluetooth-data-hrs-coros_strap.csv | 597 | 597 |
| `HR/bluetooth-watch.csv` | dropped | Apple Watch RSSI file |  |  | 9 |  |
| `Left Pod/Metadata.csv` | changed | device id | 1ec7… | left_foot | 1 | 1 |
| `Right Pod/Metadata.csv` | changed | device id | 0074… | right_foot | 1 | 1 |

Pipeline, original vs cleaned: metrics identical, findings identical, llm_input identical, flags identical; 0 metrics. Other differences (besides provenance and sources): `.sensor_logger_export.files`.

### 2026-11-29_1751_tempo-run

Source `29-11-2026`; zip 111.9 MB, SHA-256 `f014b1deb08f16c065a40150206c8521c3c6f733f018a934f8bad54b98f1fc0b`; 21 files copied byte for byte.

| File | Change | Field | Old | New | Rows before | Rows after |
| :-- | :-- | :-- | :-- | :-- | --: | --: |
| `.DS_Store` | dropped | macOS folder file |  |  |  |  |
| `HRM/BluetoothMetadata.csv` | changed | name (serial suffix) | CORO… | COROS HEART RATE | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | localName (serial suffix) | CORO… | COROS HR | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | id | 8ff0… | coros_strap | 2 | 1 |
| `HRM/BluetoothMetadata.csv` | changed | row dropped (Apple Watch) | e0ca… |  | 2 | 1 |
| `HRM/Metadata.csv` | changed | device id | bf69… | hr_phone | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | e0ca… | watch | 1 | 1 |
| `HRM/Metadata.csv` | changed | sensors (Bluetooth file name) | 8ff0… | coros_strap | 1 | 1 |
| `HRM/bluetooth-coros_strap.csv` | renamed | file name | 8ff0… | HRM/bluetooth-coros_strap.csv | 9 | 9 |
| `HRM/bluetooth-coros_strap.csv` | changed | id (9 rows) | 8ff0… | coros_strap | 9 | 9 |
| `HRM/bluetooth-data-hrs-coros_strap.csv` | renamed | file name | 8ff0… | HRM/bluetooth-data-hrs-coros_strap.csv | 1983 | 1983 |
| `HRM/bluetooth-watch.csv` | dropped | Apple Watch RSSI file |  |  | 10 |  |
| `Left Pod/Metadata.csv` | changed | device id | 1ec7… | left_foot | 1 | 1 |
| `Right Pod/Metadata.csv` | changed | device id | 0074… | right_foot | 1 | 1 |

Pipeline, original vs cleaned: metrics identical, findings identical, llm_input identical, flags identical; 37 metrics. Other differences (besides provenance and sources): `.sensor_logger_export.files`.

**Analysis outputs** (`analysis-outputs.zip`, from the cleaned copies): 0.09 MB, SHA-256 `1ffe38d999e5c6c0a4c8a4a4eabd45b435acd3653778f2c5b9205a4f2a32706c`.

<!-- report:end -->
