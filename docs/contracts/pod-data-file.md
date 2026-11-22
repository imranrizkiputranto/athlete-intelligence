# Contract: pod data file

| | |
| :--- | :--- |
| **Status** | DRAFT v0.2, 15 Nov 2026. Section 2 (binary on the pod) approved by Imran 13 Nov. Implemented in `pod_logger` v0.2 and `runpod.decode` v0.2 (format v3 checked with files built from the firmware's own structs; not yet run on a pod). Rest awaiting Pipeline review. Changes in section 12 |
| **Owner** | Firmware thread (Claude Code, `firmware/`) |
| **Reviewer** | Pipeline thread (`analysis/`) |
| **Approver** | Imran |
| **Related** | `docs/contracts/upload.md` (App thread; how files reach the server), `docs/contracts/analysis-output.md` (Pipeline thread) |

This file says exactly what one pod writes for one run, and what the Pipeline receives after decoding. If the firmware and this document disagree, that is a bug in one of them: fix it, do not work around it. Any change goes through the change process at the end.

Written by Claude Code (AI) for Imran.

---

## 1. Summary

- One run = one binary file on the pod's SD chip, **`/RUNS/RUNnnnn.BIN`**: a 64-byte header, then one 16-byte record per sample at **500 Hz**, then a 64-byte footer written when the run stops.
- The **Pipeline does not read the binary**. `analysis/runpod/decode.py` turns each file into a **samples table** (columns in section 6) plus a **metadata JSON** (section 7). Those two are the Pipeline's input.
- Each record holds a microsecond timestamp and six raw IMU readings; units, scale factors, pod ID, foot, firmware version and the UTC start time are in the header. Counters for RQ5 (samples lost, write errors, battery used) are in the footer and in `/RUNS/RUNLOG.CSV`.

```mermaid
flowchart LR
  P["Pod: RUNnnnn.BIN<br/>header + records + footer"] -->|"USB copy or Wi-Fi upload<br/>(CRC-32 checked)"| R["data/raw/pods/&lt;pod_id&gt;/RUNnnnn.BIN"]
  R -->|"runpod.decode"| S["samples table<br/>(Parquet, CSV on request)"]
  R -->|"runpod.decode"| M["metadata JSON"]
  S --> PL["Pipeline"]
  M --> PL
```

## 2. Decision: binary on the pod, CSV after decoding (approved by Imran, 13 Nov)

The weekend brief asked for CSV columns. I recommend the pod keeps writing **binary**, and the decoder produces the **CSV-style table** the Pipeline reads. Reasons:

- **Proven:** the binary path logged 299,999 of 299,999 samples at 500 Hz in the 10-minute T3 (8 Nov), with 0 lost. CSV on the pod has not been tested.
- **Size:** a binary record is 16 bytes. The same sample as CSV text is about 45 to 50 bytes (my estimate), so about 3 times the SD writes and 3 times the transfer time. Storage is not the limit (2 GB would still hold about 20 h of CSV), but transfer time is (T5, T7).
- **Integrity:** fixed-size records make a truncated or corrupted file easy to detect; the footer adds a CRC-32 over the whole file.
- **The Pipeline loses nothing:** the decoder writes the same columns a CSV would have, already converted to SI units.

If you prefer CSV written directly on the pod, sections 4 and 5 change; sections 6 and 7 (what the Pipeline reads) stay the same.

## 3. Files on the pod and on the laptop

| Where | Path | What | Written by |
| :--- | :--- | :--- | :--- |
| Pod SD | `/RUNS/RUNnnnn.BIN` | One run (nnnn = run number, 0001 upwards, per pod) | Firmware |
| Pod SD | `/RUNS/RUNLOG.CSV` | One line per run: counters (section 8) | Firmware |
| Pod SD | `/RUNS/SYNCLOG.CSV` | One line per transfer attempt (section 8) | Firmware |
| Pod SD | `/RUNS/BATTLOG.CSV` | Battery once a minute during runs: `file, t_s, vbat_v, soc_pct` (for the battery test T6; added 15 Nov) | Firmware |
| Pod SD | `/RUNS/SYNCED.TXT` | Files confirmed received (name and CRC-32) | Firmware |
| Pod SD | `/RUNS/TESTnnnn.BIN` | Dummy files for transfer tests (T5, T7); not runs | Firmware |
| Laptop or server | `data/raw/pods/<pod_id>/RUNnnnn.BIN` | Byte-identical copy of the run file | `tools/pod_usb_copy.py`, `tools/pod_receiver.py` or the App server |
| Laptop or server | `data/interim/pods/<pod_id>/<pod_id>_RUNnnnn.parquet` | Samples table (section 6) | `runpod.decode` |
| Laptop or server | `data/interim/pods/<pod_id>/<pod_id>_RUNnnnn.meta.json` | Metadata (section 7) | `runpod.decode` |

Raw files are never edited. `data/` is git-ignored.

## 4. Binary run file, format version 3

All numbers are **little-endian**. Offsets are in bytes from the start of the block. Version 2 (current `pod_logger` v0.1) is the same except where marked **new in v3**; the decoder reads v1, v2 and v3.

### 4.1 Header (64 bytes, at offset 0)

| Offset | Size | Type | Field | Meaning |
| ---: | ---: | :--- | :--- | :--- |
| 0 | 4 | char[4] | `magic` | `RPOD` |
| 4 | 2 | uint16 | `version` | `3` |
| 6 | 2 | uint16 | `record_bytes` | `16` |
| 8 | 2 | uint16 | `sample_hz` | Target sampling rate, `500` |
| 10 | 2 | uint16 | `imu_odr_hz_x10` | IMU output data rate × 10, `8330` (833 Hz) |
| 12 | 2 | uint16 | `accel_ug_per_lsb` | `488` (µg per count at ±16 g) |
| 14 | 2 | uint16 | `run_number` | n in `RUNnnnn.BIN` |
| 16 | 4 | uint32 | `gyro_udps_per_lsb` | `70000` (µdeg/s per count at ±2000 dps) |
| 20 | 4 | uint32 | `start_micros` | Device `micros()` when the file was opened |
| 24 | 4 | uint32 | `start_unix` | UTC seconds at `start_micros`; `0` if the clock was not set |
| 28 | 12 | char[12] | `pod_id` | `pod1` or `pod2`, zero padded |
| 40 | 1 | char | `foot` | **new in v3.** `R` (pod1) or `L` (pod2); `U` if not set |
| 41 | 1 | uint8 | `clock_source` | **new in v3.** `0` none, `1` NTP |
| 42 | 2 | uint16 | `ntp_age_s` | **new in v3.** Seconds since the last NTP sync when the run started; `65535` if unknown or longer |
| 44 | 2 | uint16 | `start_unix_ms` | **new in v3.** Milliseconds part of the start time (0 to 999) |
| 46 | 18 | char[18] | `firmware` | e.g. `pod_logger v0.2`, zero padded (v2: 24 bytes at offset 40) |

`pod_id` and `foot` are stored on the board (ESP32 non-volatile memory), set once over USB serial with `setid pod1` or `setid pod2` (foot follows from the ID; `setfoot R|L|U` overrides). They survive firmware updates, so both pods run the same firmware. Fallback for a board never set: `POD_ID` / `POD_FOOT` from `secrets.h`, else `pod` and `U`. **Assignment (Imran, 13 Nov): `pod1` = right foot, `pod2` = left foot.** Swapping pods between feet means changing one line and re-uploading.

### 4.2 Records (16 bytes each, from offset 64)

| Offset | Size | Type | Field | Meaning |
| ---: | ---: | :--- | :--- | :--- |
| 0 | 4 | uint32 | `t_us` | Device `micros()` when the read started. Wraps every 2³² µs (about 71.6 min) |
| 4 | 6 | int16 × 3 | `gyro_x`, `gyro_y`, `gyro_z` | Raw counts |
| 10 | 6 | int16 × 3 | `accel_x`, `accel_y`, `accel_z` | Raw counts |

### 4.3 Footer (64 bytes, last block of the file; **new in v3**)

Written when the run stops normally (button, low battery, maximum duration, write error, sleep). If the pod loses power mid-run there is no footer; the file is still readable up to the last 10 s flush (section 9).

| Offset | Size | Type | Field | Meaning |
| ---: | ---: | :--- | :--- | :--- |
| 0 | 8 | char[8] | `magic` | `RPODEND` plus a zero byte |
| 8 | 4 | uint32 | `samples` | Records in this file |
| 12 | 4 | uint32 | `missed_ticks` | Timer ticks with no sample (sampler too late) |
| 16 | 4 | uint32 | `ring_overflows` | Samples dropped because the RAM buffer was full |
| 20 | 4 | uint32 | `i2c_errors` | Failed IMU reads |
| 24 | 4 | uint32 | `write_errors` | SD writes that wrote fewer bytes than asked |
| 28 | 4 | uint32 | `stale_reads` | Reads where the IMU had no new sample |
| 32 | 4 | uint32 | `duration_ms` | Run length from the device clock |
| 36 | 4 | uint32 | `end_micros` | Device `micros()` at stop |
| 40 | 4 | uint32 | `max_write_us` | Longest single SD write |
| 44 | 2 | uint16 | `ring_high_water` | Most records waiting in the buffer at once (of 2048) |
| 46 | 2 | uint16 | `vbat_start_mv` | Battery voltage at start, mV (MAX17048); `0` on USB power with no battery |
| 48 | 2 | uint16 | `vbat_end_mv` | Battery voltage at stop, mV |
| 50 | 2 | uint16 | `soc_start_x10` | Charge at start, % × 10 (MAX17048 estimate) |
| 52 | 2 | uint16 | `soc_end_x10` | Charge at stop, % × 10 |
| 54 | 1 | uint8 | `stop_reason` | 1 button, 2 low battery, 3 SD write error, 4 maximum duration, 5 serial command, 6 sleep |
| 55 | 5 | uint8 × 5 | `reserved` | Zero |
| 60 | 4 | uint32 | `crc32` | CRC-32 (IEEE, same as Python `zlib.crc32`) of every byte before the footer |

The footer's 8-byte magic cannot be confused with a record by accident: a record would need a timestamp and gyro reading that spell `RPODEND`, and the decoder also checks that `samples` matches the number of records.

## 5. Sampling, units, axes and time

**Sampling.** A hardware timer requests a sample every 2,000 µs (500 Hz). The IMU (LSM6DSOX) runs at its fixed 833 Hz output rate, so every read gets a new value; each value is up to about 1.2 ms old when read (decision D4 in `docs/decisions.md`). Ranges ±16 g and ±2000 dps. Measured on the bench (T3, 10 min): achieved 500.000 Hz, intervals 1,989 to 2,011 µs, 0 samples lost.

**Units after decoding.** Acceleration in m/s² (counts × `accel_ug_per_lsb` × 10⁻⁶ × 9.80665). Angular rate in rad/s (counts × `gyro_udps_per_lsb` × 10⁻⁶ × π / 180). Gravity is included: a pod lying still reads about 9.8 m/s² on the axis pointing up.

**Axes.** Values are in the **IMU's own axes, as printed on the breakout**. No rotation and no calibration are applied in the file or by the decoder. Mounting convention (enclosure v4 decision, 13 Nov): IMU **X arrow pointing to the toe**; the Y and Z directions follow from the board and are to be photographed and recorded when v4 is built. The Pipeline owns any rotation into a foot frame and any calibration. Bench calibration so far (T1, 8 Nov, pod 1): offsets about +0.05, -0.31, +0.27 m/s² on x, y, z; scale within 1%.

**Time.**
- `t_us` is the device clock in microseconds. The decoder unwraps the 32-bit roll-over and reports `t_s`, seconds since the first sample.
- `start_unix` + `start_unix_ms` give the UTC time at `start_micros`, only when `clock_source` = 1 (NTP). Sample UTC time = start time + (sample `t_us` − `start_micros`), both unwrapped.
- **Firmware behaviour (v0.2, to confirm on hardware):** after every Reset (the pod's wake button) the clock is lost. At wake and after each run the pod tries Wi-Fi for at most 8 s (scan, join the strongest known network, DHCP), then NTP for at most 3 s, then uploads unsynced runs, then switches the radio off. It does not try again until the next wake or run. **Clock sync is optional, never a blocker (Imran, 13 Nov, 15 Nov):** with no known network the pod stays idle with `clock_source` = 0, and a short press during the attempt cancels it and starts the run at once. A second network (Imran's phone hotspot) can be set in `secrets.h`. The clock set at wake is kept through later runs until the next Reset; `ntp_age_s` says how old it is.
- **Alignment rule:** the three jumps at the start and end of every run are the **primary** way to align left and right pods and the heart-rate data. NTP time is a secondary anchor; its accuracy on the pod has not been measured.

## 6. Samples table (what the Pipeline reads)

One row per sample, in time order. Parquet by default (`<pod_id>_RUNnnnn.parquet`); the same columns as CSV on request (`--csv`), with a header row, comma separated, `.` as decimal point, UTF-8.

| Column | Type | Unit | Meaning |
| :--- | :--- | :--- | :--- |
| `sample_index` | int | | 0, 1, 2, ... in file order |
| `t_s` | float | s | Time since the first sample (6 decimal places in CSV) |
| `t_device_us` | int | µs | Unwrapped device clock, for traceability |
| `t_utc` | string or null | | ISO 8601 UTC with microseconds, e.g. `2026-11-14T08:31:02.125000Z`; empty when `clock_source` = 0. Computed in integer microseconds: header start time + (sample `t_us` − `start_micros`) |
| `ax`, `ay`, `az` | float | m/s² | Acceleration, IMU axes (4 decimal places in CSV) |
| `gx`, `gy`, `gz` | float | rad/s | Angular rate, IMU axes (5 decimal places in CSV) |

Size guide: a 90-minute run is 2.7 million rows; about 190 MB as CSV (my estimate), much smaller as Parquet.

## 7. Metadata JSON (what the Pipeline reads)

One object per run, `<pod_id>_RUNnnnn.meta.json`:

```json
{
  "contract": "pod-data-file v0.1",
  "source_file": "RUN0003.BIN",
  "file_crc32": "7086cc05",
  "format_version": 3,
  "pod_id": "pod1",
  "foot": "R",
  "run_number": 3,
  "firmware": "pod_logger v0.2",
  "sample_hz": 500,
  "imu_odr_hz": 833.0,
  "accel_range_g": 16,
  "gyro_range_dps": 2000,
  "clock_source": "ntp",
  "ntp_age_s": 42,
  "start_utc": "2026-11-14T08:31:02.125Z",
  "samples": 450000,
  "duration_s": 900.0,
  "rate_hz_measured": 500.0,
  "interval_ms_min": 1.989,
  "interval_ms_max": 2.011,
  "gaps_over_3ms": 0,
  "samples_kept_pct": 100.0,
  "complete": true,
  "footer": {
    "missed_ticks": 0, "ring_overflows": 0, "i2c_errors": 0, "write_errors": 0,
    "stale_reads": 0, "max_write_ms": 6.9, "ring_high_water": 256,
    "vbat_start_v": 4.05, "vbat_end_v": 3.98, "soc_start_pct": 92.0, "soc_end_pct": 86.5,
    "stop_reason": "button"
  },
  "decoder": "runpod.decode v0.2"
}
```

Values above are an illustration, not data. `start_utc` is the UTC time of the **first sample** (microseconds). As implemented, the object also has `partial_record_bytes` (bytes of a cut-off last record that were ignored). `samples_kept_pct` uses the section 8 definition when the footer is valid, else the timestamps. `complete` is true only when the footer is present, its CRC-32 matches, and its sample count equals the records found. For an incomplete file the `footer` object is `null` and the Pipeline should treat the run as usable but unverified.

## 8. Evaluation counters on the SD card (RQ5)

**`/RUNS/RUNLOG.CSV`**, one line per run, written at stop (duplicates the footer so counters survive even if a run file is lost):

`file, pod_id, foot, start_unix, clock_source, duration_s, samples, missed_ticks, ring_overflows, i2c_errors, write_errors, stale_reads, rate_hz, max_write_ms, ring_high_water, vbat_start_v, vbat_end_v, soc_start_pct, soc_end_pct, stop_reason, firmware`

**`/RUNS/SYNCLOG.CSV`** (new), one line per transfer attempt, because upload time and success happen after the run:

`time_unix, file, bytes, method (usb or wifi), duration_ms, kbps, rssi_dbm (wifi only), http_status (wifi only), result (synced, failed or connected), detail`

As implemented (v0.2): every Wi-Fi attempt also writes one line with `file` = `-`: `result` = `connected` (detail: why, `connect_ms`, NTP ok or fail) or `failed` (detail: why plus `no_known_network`, `scan_timeout`, `connect_timeout` or `aborted`). This measures how often a network was available (RQ5). For USB, `duration_ms` runs from the first block request to the `ack`. `time_unix` is 0 when the clock was not set.

The receiving end (App server, `upload.md`) keeps its own log; the two can be cross-checked by file name and CRC-32.

**Samples-lost definition (RQ5):** lost = `missed_ticks` + `ring_overflows` + `i2c_errors`; kept % = samples / (samples + lost) × 100. Bench target (R1): at least 95% per run; bench result so far 100%.

## 9. Integrity and failure cases

| Case | What the files show | What the Pipeline should do |
| :--- | :--- | :--- |
| Normal stop | Footer present, CRC-32 matches | Use |
| Power loss or crash mid-run | No footer; records up to the last flush (at most about 10 s lost) | Use, mark `complete: false` |
| Last record cut short | File length not a whole number of records | Decoder drops the partial record and says so |
| Transfer corrupted | CRC-32 mismatch at transfer; file not marked synced on the pod, not saved | Nothing to do; it is re-sent next sync |
| Timestamp gap over 3 ms | `gaps_over_3ms` > 0 in metadata | Use; treat gaps as missing data, do not interpolate across them without saying so |
| Clock not set | `clock_source` 0, `t_utc` empty | Align by the jump marker only |

## 10. Change process

1. Propose the change in this file under "Open questions" with a reason.
2. Pipeline thread reviews; App thread reviews if it affects uploads.
3. Imran approves; the status line and version change (v0.1, v0.2 ... v1.0 when frozen).
4. Firmware and decoder change together in one commit; the header `version` is bumped if the binary layout changes. Old files stay readable.

## 11. Open questions

1. ~~Binary or CSV on the pod~~ **Resolved 13 Nov (Imran):** binary on the pod; the decoder runs on the laptop after transfer (section 2).
2. ~~Pod IDs and feet~~ **Resolved 13 Nov (Imran):** `pod1` = right, `pod2` = left.
3. **Samples table format:** Parquet by default, CSV on request; or CSV only? Pipeline.
4. ~~NTP before every recording~~ **Resolved 13 Nov (Imran):** optional, never a blocker; rely on the jumps when there is no Wi-Fi; phone hotspot as an optional second network.
5. **Foot-frame rotation and calibration:** Pipeline's job (proposed), or applied in the decoder? Pipeline.
6. **IMU Y and Z directions in the v4 mount:** to record when v4 is built. CAD thread and Imran.

**Pipeline review of v0.2 (Pipeline thread, 15 Nov; awaiting Imran's approval):**

- **Question 3, answer: keep Parquet by default, CSV on request.** The Pipeline reads both, and also reads the `.BIN` directly through `decode()`. Parquet keeps types, is smaller and loads faster; CSV stays useful for checking by hand.
- **Question 5, answer: the Pipeline's job; the decoder stays raw.** The foot frame and calibration are already in `analysis/runpod/gait.py` (functional calibration after Falbriard et al. 2018: vertical from standing still, pitch axis by PCA, sign from IMU X to the toe). Gyro bias and accelerometer offsets will also be estimated in the Pipeline from the standing spell before the start jumps, once real pod data shows whether they matter. A raw decoder means any calibration can be redone later without re-decoding.
- **Sections 4.3, 7 and 12 reviewed:** the Pipeline now takes `complete` and `footer` from the decoder (`readers/pod.py`), and stage 2 reports them with samples lost from the footer (section 8 definition). `start_utc` as the first sample is what the Pipeline needs: it is used as `t_s = 0`. Incomplete or CRC-failed files are read and flagged, as section 9 says. Tested with synthetic v3 files (complete, no footer, bad CRC, BIN vs decoded Parquet giving identical metadata).
- **One nit for Firmware:** `decode.py` still writes `"contract": "pod-data-file v0.1"` in the metadata JSON (constant `CONTRACT`), while this file is v0.2.

## 12. Changes

- **v0.1, 13 Nov:** first draft (Firmware thread).
- **v0.2, 15 Nov (Firmware thread, with Imran's 15 Nov decisions):** pod ID and foot stored on the board (`setid`), not only in `secrets.h` (section 4.1); Wi-Fi at wake and after each run, 8 s budget, cancelled by a button press (section 5); `BATTLOG.CSV` added (section 3); `SYNCLOG.CSV` also logs Wi-Fi attempts (section 8); `start_utc` defined as the first sample, `partial_record_bytes` added (section 7). Binary layout unchanged from v0.1 of this contract (format v3). Pipeline review still pending.
