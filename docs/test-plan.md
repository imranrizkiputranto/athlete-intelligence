# Bench test plan: running pod

Tests T1 to T7 for one pod (ESP32-C6 Feather + LSM6DSOX IMU + XTSD 2 GB SPI flash "SD card" + 500 mAh LiPo). Run on pod 1 first, then repeat T1 to T4 on pod 2.

Each test has a method, what to record, and a pass criterion. Record every result (pass or fail, with numbers and the firmware commit) in `docs/worklog.md`. A fail is a result too: record it before changing anything.

Requirement links refer to the project scope (R1: pod logs every run without gaps, at least 95% of samples per run).

> **Nano Every:** T1 and T2 only, as wiring and solder-joint checks. Its timing and power results do not carry over to the ESP32-C6, so T3 to T7 are not run on it.

## Before any test

- [ ] Battery polarity checked with a multimeter against the + marking by the Feather's JST socket **before** the first connection (Adafruit warns that wrong polarity can destroy the Feather).
- [ ] USB-C cable carries data (the board appears as a serial port).
- [ ] Wiring checked against `docs/wiring.md` with power off.
- [ ] Firmware: `firmware/bench_test`, commit hash noted. Serial Monitor at **115200 baud**.

## Summary

| Test | What | Pass criterion (summary) | Firmware |
| :--- | :--- | :--- | :--- |
| T1 | IMU detected and reading | Found at 0x6A, ID correct; at rest \|a\| = 9.81 ± 0.5 m/s²; gyro at rest under 0.05 rad/s per axis | bench_test, command `1` |
| T2 | SD chip mount, write, read back | Mounts; 4 KB pattern reads back byte-for-byte; sustained write ≥ 100 KB/s | bench_test, command `2` |
| T3 | 6 channels at 500 Hz for 60 s | 0 missed samples; achieved rate 500 ± 0.5 Hz; file record count equals samples captured | bench_test, command `3` |
| T4 | Battery voltage and percentage | MAX17048 found at 0x36; voltage within 0.05 V of a multimeter reading | bench_test, command `4` |
| T5 | Wi-Fi upload of a 20 MB file | One pod-hour (about 29 MB) uploads in under 5 minutes | pod_logger: `mkdummy 20`, then `wifi`; laptop: `tools/pod_receiver.py` |
| T6 | Power for a 90 min run | At least 20% charge left after 90 min of logging | to write |
| T7 | USB copy route | 20 MB copied to the laptop with matching checksum, under 10 min | pod_logger: `mkdummy 20`; laptop: `tools/pod_usb_copy.py` |

## T1. IMU detect and readings

**Why:** proves the STEMMA QT cable, I2C bus and IMU work before anything depends on them.

**Method:** send `1`. The sketch scans the I2C bus, reports every address found, reads the IMU identity register, configures ±16 g and ±2000 dps, then prints 10 readings a second for 5 s. Repeat with the board resting flat, then on each of its other faces (6 orientations in total).

**Record:** addresses found; identity value; mean acceleration per axis and its magnitude for each orientation; mean gyro per axis at rest.

**Pass:**
- IMU found at 0x6A and identity register reads the LSM6DSOX value (checked against the library source, see `docs/worklog.md`).
- At rest, magnitude of acceleration 9.81 ± 0.5 m/s² in all 6 orientations, with roughly +9.8 or −9.8 on the axis pointing up or down.
- At rest, each gyro axis under 0.05 rad/s in magnitude (zero-rate offset). This threshold is my working value, not a datasheet figure: revise it once the datasheet zero-rate level is checked.

**If it fails:** no device at 0x6A means cable, solder or power (IO20 STEMMA power) first; a device at 0x6B means the address jumper is bridged.

## T2. SD chip mount, write and read back

**Why:** proves SPI wiring and the chosen CS pin, and measures write speed, which sets the headroom for T3.

**Method:** send `2`. The sketch mounts the chip, prints card type and size, writes a 4 KB known pattern to `/t2_check.bin`, closes, reopens and compares byte for byte, then times writing 1 MB in 512-byte blocks.

**Record:** card type and size; read-back result; write throughput (KB/s); longest single block write (ms).

**Pass:**
- Mounts, and the 4 KB pattern reads back identically.
- Sustained write at least 100 KB/s. The pod needs about 8 KB/s at 500 Hz (16-byte records × 500 per second), so this is over 10× headroom.
- Record the longest single write: T3's buffer must cover it.

**If it fails:** check CS pin and SCK, MOSI, MISO against `docs/wiring.md`; lower `SD_SPI_HZ` in the sketch's config block (for example to 4 MHz) and retry.

## T3. 500 Hz logging for 60 s with dropped-sample count

**Why:** the core of R1. The ESP32-C6 has one core, so sampling and SD writes must share it; this test shows whether samples are lost while the SD chip is busy.

**Method:** send `3`. A hardware timer ticks every 2 ms. A high-priority task reads all 6 channels on every tick and puts the record into a RAM ring buffer; the main loop writes the buffer to `/t3_log.bin` in blocks. At the end the sketch reopens the file and checks it.

**Record:** timer ticks; samples captured; missed ticks; achieved rate (from first and last timestamps); interval mean, minimum and maximum; stale reads (IMU had no new sample since the last read); I2C read time mean and maximum; longest SD write; ring-buffer high-water mark; records found in the file; timestamp gaps in the file.

**Pass:**
- 0 missed ticks and 0 ring-buffer overflows in 60 s (30,000 samples).
- Achieved rate 500 ± 0.5 Hz.
- Records in the file equal samples captured, timestamps strictly increasing, no gap over 3 ms.
- Ring-buffer high-water mark under 50% of capacity (so a longer run has margin).

**Also run:** the 10 min version (command `l`, `T3_LONG_DURATION_S` = 600 s, from firmware v0.3) once the 60 s test passes, because rare SD write stalls may not appear in 60 s. Same pass criteria; 300,000 samples.

**Note on the IMU output rate:** the LSM6DSOX runs at fixed output rates (416 Hz or 833 Hz are the nearest to 500 Hz; checked in the library source). The sketch sets 833 Hz and samples at 500 Hz, so each read gets fresh data but the sample is up to about 1.2 ms old. Whether to log at 500 Hz or at the IMU's native 833 Hz is an open decision (`docs/decisions.md`, D4); T3 gives the numbers for it.

## T4. Battery voltage and percentage

**Why:** state of charge is needed for T6 and for the pod's low-battery behaviour.

**Method:** connect the LiPo (after the polarity check). Send `4`. The sketch reads the MAX17048 at 0x36 and prints cell voltage and percentage 5 times. Measure the battery voltage with a multimeter at the same time.

**Record:** voltage and percentage from the chip; multimeter voltage; whether USB was connected (charging raises the voltage).

**Pass:** chip found at 0x36; voltage within 0.05 V of the multimeter with USB unplugged; percentage between 0 and 100 and moving the expected way while charging. Note: the gauge may need a few minutes after power-up to settle its percentage estimate (background knowledge; check the MAX17048 datasheet).

## T5. Wi-Fi upload of a 20 MB file

**Why:** one pod produces about 22 MB per hour at 500 Hz (16-byte records). The sync design (Wi-Fi after the run) only works if this uploads in reasonable time and energy.

**Method:** upload `firmware/pod_logger` with `secrets.h` filled in. On the laptop: `RUNPOD_KEY=... uv run tools/pod_receiver.py` and put the URL it prints into `secrets.h`. On the pod (Serial Monitor): `mkdummy 20`, then `wifi`. The pod prints `UPLOAD ... ms= kbps= rssi=` for each file; the receiver prints `SAVED` with its own timing. Repeat 3 times and at two distances from the router (delete the synced test file with `delete-synced YES` between repeats, or use `mkdummy 20` again: it overwrites). Later repeat against the cloud URL with HTTPS.

**Record:** RSSI (dBm), seconds, throughput (KB/s), battery percentage before and after, checksum match on the laptop.

**Pass:** 29 MB (one pod-hour at 500 Hz, 16-byte records) in under 5 minutes (at least about 100 KB/s) with matching checksum. If it fails, the USB copy route (T7) becomes the main path and the report says so.

## T6. Power draw for a 90 min run (to write)

**Why:** the 500 mAh battery must last a long run with margin. Dr Boyle's lecture said a power model from datasheets is enough (Wk3 note, L186 to 190); a measured run-down adds evidence.

**Method (planned):** full charge; run the logger as in a real run (Wi-Fi off) for 90 min on the bench; log the MAX17048 percentage and voltage every minute to a second file. Optionally measure current with a USB power meter for the active and idle states and compare with a datasheet power model.

**Record:** percentage and voltage vs time; estimated average current; projected runtime.

**Pass:** at least 20% left after 90 min, and no samples lost in that run (T3 criteria hold for the full 90 min).

## T7. USB copy route

**Why:** fallback if Wi-Fi upload is slow or unreliable; the Feather has no USB mass storage (USB serial only), so files are streamed over serial to a laptop script.

**Method:** with `firmware/pod_logger` running, Serial Monitor closed: `mkdummy 20` (from the Serial Monitor, then close it), then `uv run tools/pod_usb_copy.py --file TEST0020.BIN`. The script fetches the file in 8 KB blocks, each with its own CRC-32, re-requests damaged blocks, prints seconds, KB/s and the number of block retries, and the pod marks the file synced only if the whole-file CRC matches (needs pod_logger v0.1.1 or later; see the 15 Nov worklog entry for why).

**Record:** seconds, throughput, block retries, CRC match.

**Pass:** 20 MB in under 10 minutes with matching CRC32; repeatable 3 times.
