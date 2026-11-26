# Report notes: firmware, data file and transfer

> [!important] Pods are future work (23 Nov; updated by the main thread 25 Nov)
> The project uses three phones (two iPhone 16 Pro on the feet, an iPhone 13 recording the COROS strap); the pods could not be soldered in time. These notes are frozen as design history for the report's future-work section. The Firmware thread is inactive. Changes on 25 Nov: commit status corrected (section 1 and 6) and the 18 to 19 Nov SD results added (section 4.9).

*Written by the Firmware thread (Claude Code, repo `running-pod`), 17 Nov 2026. Read with the full files listed in section 7; this summary is an index, not a substitute. Paths are relative to the `running-pod` repo unless they start with `Cowork OS/`.*

## 1. Scope and status

- **Owns:** pod firmware (`firmware/`), the run-file format and its decoder (`firmware/pod_logger/log_format.h`, `analysis/runpod/decode.py`), the USB copy and Wi-Fi receiver tools (`tools/`), the pod data file contract (`docs/contracts/pod-data-file.md`), wiring and bench tests (`docs/wiring.md`, `docs/test-plan.md`). Not owned: the Pipeline (`analysis/runpod/` other than `decode.py`), the App server and dashboard (`server/`, `dashboard/`, `docs/contracts/upload.md`), the enclosure.
- **Versions and dates:**

| Item | Version | Date | State |
| :--- | :--- | :--- | :--- |
| `firmware/bench_test` | v0.3 | 8 Nov | Committed (`eebbdaa`); T1 to T4 and T3 10 min passed on pod 1 |
| `firmware/pod_logger` | v0.1 | 8 Nov | Committed (`5936849`); run on pod 1 15 Nov |
| `firmware/pod_logger` | v0.1.1 (block USB copy) | 15 Nov | Committed (`9c22c7b`); T7 passed |
| `firmware/pod_logger` | v0.2 to v0.2.3 (v0.2.3: SD at 4 MHz, `sdtest`) | 15 to 18 Nov | Committed (`1c278f5`, 22 Nov) |
| `analysis/runpod/decode.py` | v0.2 (format v3) | 15 Nov | Committed (`1c278f5`) |
| Run-file format | v3 (header, records, footer) | 15 Nov | Contract `pod-data-file.md` DRAFT v0.2 |

- **Done on hardware (pod 1, breadboard, USB power):** bench tests T1 to T4, T3 for 60 s and 600 s, T7 (USB copy, 20 MB, 3 repeats), pod_logger v0.2 controls (start and stop, deep sleep and wake, sleep during a run), format v3 files decoded complete, SD fault diagnosis (section 4.6), full recording chain on the replacement SD board.
- **Not done yet:** Wi-Fi upload on the pod (T5); any battery-only recording; power draw and the 90 min / 3 h battery test (T6); T4 multimeter comparison; NeoPixel colour check under button presses (not reported); deep-sleep current; pod 2; perfboard build; any on-foot data. Battery tests were moved to the perfboard build after the 16 Nov SD failure (section 3, 16 Nov).

## 2. Hardware or system covered

**Pins** (Adafruit board files and pin diagram, read 6 Nov; core variant file `pins_arduino.h`; `docs/wiring.md`):

| Function | Feather pin (printed label) | Notes |
| :--- | :--- | :--- |
| I2C SDA / SCL | IO19 / IO18 (SDA, SCL) | IMU via STEMMA QT cable; fuel gauge MAX17048 on board at 0x36 |
| STEMMA QT and NeoPixel power | IO20 | HIGH = on; switched off and held off in deep sleep (v0.2) |
| SPI SCK / MOSI / MISO | IO21 / IO22 / IO23 (SCK, MO, MI) | SD breakout |
| SD chip select | IO7 | Decision D3 |
| Red LED | 15 | |
| Boot button **and** NeoPixel data | IO9 | Shared pin (`PIN_NEOPIXEL 9` in the variant file) |
| IMU | I2C 0x6A, WHO_AM_I 0x6C | |

**Wiring:** SD breakout VIN to Feather 3V, GND, SCK, MO to MOSI, MI to MISO, IO7 to CS; the breakout's 3V3 pin unconnected; IMU on the STEMMA QT cable; 500 mAh LiPo in the JST-PH socket (`docs/wiring.md`). Pod 1 is still on a breadboard.

**Sampling** (D4, D5; `bench_test.ino`, `pod_logger.ino`): IMU at its fixed 833 Hz output rate, ±16 g, ±2000 dps; a 500 Hz hardware timer interrupt wakes a high-priority sampler task that reads 12 raw bytes over I2C at 400 kHz into a 2,048-record RAM ring (4.1 s); the main loop writes 4 KB blocks to the SD chip and flushes every 10 s. Missed ticks, ring overflows, I2C errors and stale reads are counted. SPI to the SD chip at 10 MHz in pod_logger.

**File format** (`firmware/pod_logger/log_format.h`; `docs/contracts/pod-data-file.md` section 4): one file per run `/RUNS/RUNnnnn.BIN`, little-endian. v3 = 64-byte header (pod ID, foot, sample rate, scale factors, start time and clock source), 16-byte records (uint32 microseconds, 3 × int16 gyro, 3 × int16 accel, raw counts), 64-byte footer written at stop (sample and error counters, battery at start and end, stop reason, CRC-32 of all bytes before it). About 28.8 MB per pod-hour (worklog 4 Nov). SD logs: `RUNLOG.CSV` (one line per run), `SYNCLOG.CSV` (one line per transfer or Wi-Fi attempt), `BATTLOG.CSV` (battery once a minute during runs), `SYNCED.TXT`. Decoder output: samples table (Parquet or CSV) and metadata JSON (contract sections 6 and 7).

**Transfer** (D9, D10, D17; contracts `pod-data-file.md`, `upload.md`):
- USB: `tools/pod_usb_copy.py` fetches files in 8 KB blocks, each with its own CRC-32, re-requests damaged blocks, then sends `ack` with the whole-file CRC; the pod marks a file synced only if it matches. `--logs` also copies the SD logs.
- Wi-Fi (v0.2, not yet run): at wake and after each run, scan for up to two known networks, join within 8 s, NTP within 3 s, HTTP PUT each unsynced run with `X-Pod-Key` and `X-CRC32` (plus `X-Pod-Fw`, `X-Pod-Rssi`, `X-Pod-Vbat`); synced only on HTTP 200 with the CRC echoed. Receiver: `tools/pod_receiver.py` or the App server.
- Files are never deleted automatically (`delete-synced YES` only).

**Buttons and LEDs** (D8 superseded by D14): Boot short press starts or stops a run; Boot held 3 s = deep sleep (a run is closed first); Reset wakes. NeoPixel: green blink idle (amber below 3.6 V), red recording, blue Wi-Fi, amber triple flash fault, white flash on sleep. Red LED blink patterns as in `README.md`.

**Power** (D13; `pod_logger.ino` CONFIG): run refused below 3.50 V and stopped below 3.30 V (3 checks 5 s apart) on battery; maximum run 3 h; deep sleep with no wake source except Reset. Cell (PKCELL LP503035 spec pp.2, 7, 8, read 6 Nov): 3.0 V discharge cut-off, protection at 2.4 V, maximum charge 500 mA.

**Serial commands** (pod_logger v0.2.2): `status`, `list`, `blk`, `size`, `get` (legacy), `ack`, `start`, `stop`, `wifi`, `sleep`, `setid`, `setfoot`, `mkdummy`, `delete-synced YES`, `sdcheck`, `format YES`.

## 3. Decisions with reasons

All in `docs/decisions.md` unless stated.

| Date | ID | Decision | Reason | Alternatives rejected |
| :--- | :--- | :--- | :--- | :--- |
| 4 Nov | D2 | Arduino C++ on esp32 core 3.3.12, versions pinned in `sketch.yaml` | Adafruit libraries are Arduino; the C6 Feather needs core 3.x | Core 2.0.4 (no C6 variant) |
| 4 Nov | D3 | SD chip select on IO7 | Free pin, not a strapping pin per Espressif's boot-mode page | Strapping pins GPIO8, GPIO9; datasheet table not read (provisional) |
| 4 Nov | D4 | IMU at 833 Hz output rate, sampled by a 500 Hz timer | 416 Hz is below the target; 833 Hz gives a fresh sample every 2 ms | Native 833 Hz logging (still open) |
| 4 Nov | D5 | Timer interrupt, sampler task, RAM ring, 4 KB SD writes | Single-core C6; I2C cannot run in an interrupt; SD writes stall | Sampling in `loop()` |
| 4 Nov | D6 | Binary records, raw counts with scale factors in the header | Full resolution, half the size of floats | Floats or text |
| 4 Nov | D7 | USB CDC On Boot enabled | Otherwise `Serial` is UART0 (core `HardwareSerial.h`) | |
| 8 Nov | D9 | Pod uploads to a receiver by HTTP PUT | Same direction as the later server; no cloud account to test | Laptop pulls from the pod |
| 8 Nov | D10 | Never delete automatically; synced only after a CRC match | A failed transfer can never lose a run | Delete after upload |
| 8 Nov | D11 | "Huge APP" partition | Wi-Fi build was 93% of the default app partition | Default partition |
| 8 Nov | D13 | Stop below 3.30 V, refuse start below 3.50 V | Cell cut-off 3.0 V; close the file before brown-out | |
| 13 Nov | (contract s.2) | Binary on the pod, decoded on the laptop | Proven loss-free; about a third of CSV's size; CRC makes damage detectable | CSV written on the pod. Also `Cowork OS/.../Project/00-project-log.md` Decisions, 13 Nov |
| 13 Nov | (contract s.11) | pod1 = right foot, pod2 = left foot; NTP optional, jumps primary | Imran | |
| 15 Nov | D14 | Boot short = start/stop, held 3 s = deep sleep, Reset = wake; NeoPixel states | Onboard buttons only (12 Nov project-log decision) | 12 mm tactile switches; Boot held = Wi-Fi sync (v0.1) |
| 15 Nov | D15 | Automatic, optional Wi-Fi at wake and after runs, 8 s budget, cancelled by a button press | Clock time on every run when a network exists; radio off while sampling | Wi-Fi only when files are waiting; background retries |
| 15 Nov | D16 | Pod ID and foot stored on the board (`setid`) | Runs were labelled `pod` without `secrets.h`; one firmware for both pods | ID only in `secrets.h` |
| 15 Nov | D17 | USB copy in 8 KB CRC-checked blocks with re-requests | Silent byte loss in the C6 USB serial driver (section 4.5) | Single-stream `get` |
| 15 Nov | (worklog) | v0.2.1: 250 ms power-up wait, 5 SD mount retries, retry on start | SD did not mount on a battery power-up | |
| 16 Nov | (worklog) | On the breadboard, USB power only; battery tests move to the perfboard | SD write lock after a battery plug-in; worn breadboard contact | Continue battery tests on the breadboard |
| 16 Nov | (worklog) | Retire pod 1's SD board; replacement XTSD 4 GB (ADA6039) | Board failed on proven wiring; 2 GB out of stock at approved suppliers | Reviving it for data collection |

## 4. Numbers

All on pod 1, USB power unless stated. Source `docs/worklog.md` (date given) unless stated.

### 4.1 Bench tests (bench_test v0.2 and v0.3)

| Test | Result | How | Date |
| :--- | :--- | :--- | :--- |
| T1 IMU, 6 faces | Pass; magnitudes 9.414 to 10.045 m/s²; gyro means under 0.009 rad/s | 50-sample means per face | 7 to 8 Nov |
| T1 calibration estimate | Offsets x +0.05, y -0.31, z +0.27 m/s²; scale 1.002, 0.992, 0.994 | Opposite faces; face 2 tilted about 11° | 8 Nov |
| T1 after the SD incident | Pass; X up: ax 9.75 to 9.89 m/s² | Same test | 16 Nov |
| T2 SD | Pass; 854.1 KB/s, longest 512 B write 6.57 ms, 0 mismatches | 1 MB in 512 B blocks, 10 MHz SPI | 7 Nov |
| T4 gauge | 3.991 to 3.995 V, 76.0% (first read 0.000 V) | Sketch read; multimeter comparison pending | 8 Nov |
| T3 60 s | 29,999 of 29,999 samples; interval 2,000 µs min and max; I2C read mean 567 µs, max 659 µs; longest 4 KB write 7.00 ms; ring peak 256 of 2,048 | Full run `a` | 8 Nov |
| T3 600 s | 299,999 of 299,999; intervals 1,989 to 2,011 µs; I2C max 707 µs; longest write 6.92 ms; ring peak 256 | Command `l` | 8 Nov |

### 4.2 Recording with pod_logger (decoded with `runpod.decode`)

| File | Firmware | Length | Samples | Lost | Intervals (ms) | Longest SD write | Notes | Date |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| RUN0002 (`data/raw/pods/pod/`) | v0.1 | 113.89 s | 56,947 | 0 | 1.998 to 2.002 | n/a (v2 file) | Desk lifts; max 8.2 g; still SD 0.027 m/s², gyro SD 0.0063 rad/s | 15 Nov |
| RUN0004, RUN0005 | v0.2 | 13.0 s, 31.8 s | 6,482; 15,905 | 0 | 1.996 to 2.001 | 6.7 ms | Format v3, `complete: true` | 15 Nov |
| RUN0006 | v0.2 | 9.96 s | 4,983 | 0 | 1.996 to 2.001 | 9.1 ms | Stopped by sleep; `complete: true` | 15 Nov |
| RUN0001 on SD 2 (`data/raw/sd2-test/pod1/`) | v0.2.2 | 44.5 s | 22,252 | 0 | 1.998 to 2.001 | 8.8 ms | Still: (0.07, -0.36, 10.00) m/s², SD 0.02, gyro SD 0.0011 rad/s; on edge: (-9.8, -0.3, 0.2) | 16 Nov |

Ring buffer peak 256 of 2,048 in every run where reported. Interval jitter on pod_logger runs: at most ±4 µs around 2,000 µs in these files; T3 600 s: ±11 µs.

### 4.3 SD write speed

| Measure | Value | Source |
| :--- | :--- | :--- |
| T2 | 854.1 KB/s (851.1 KB/s in run `a`) | 7 and 8 Nov |
| `mkdummy 20` (20 MiB in 4 KB writes) | 20,971,520 B in 23,937 ms, about 876 KB/s | 15 Nov |
| Logging need | about 8 KB/s (16 B × 500 Hz) | 4 Nov |

### 4.4 Transfer (USB, T7)

| Version | File | Time | Rate | Retries / result | Date |
| :--- | :--- | :--- | :--- | :--- | :--- |
| v0.1 (`get`) | TEST0020, 20 MiB | failed | | 3,578 bytes short; repeat 5,426 bytes short | 15 Nov |
| v0.1 (`get`) | RUN0002, 0.91 MB | 2.2 s | 400 KB/s | CRC matched on retry | 15 Nov |
| v0.1.1 (blocks) | TEST0020 × 3 | 72.5, 78.0, 77.7 s | 282, 263, 264 KB/s | 1, 2, 2 block retries; CRC 5254a49f every time; **T7 pass** | 15 Nov |
| v0.2 | RUN0003 to RUN0005 | | about 300 KB/s | 0 retries | 15 Nov |
| v0.2.2 | TEST0001 (1 MiB), RUN0001 (SD 2) | 3,437 ms; 1,140 ms | 297.9; 305.1 KB/s | `SYNCLOG.CSV` on SD 2 | 16 Nov |

T7 pass criterion: 20 MB under 10 min, CRC match, 3 repeats (`docs/test-plan.md`). Estimated copy time for a 1-hour run (28.8 MB): about 1 min 45 s (worklog 15 Nov, derived). **Wi-Fi upload time and size (T5): not measured.**

### 4.5 USB byte-loss finding

Drops in the v0.1.1 T7 runs: 5 in 7,680 blocks (about 1 per 13 MB), all recovered. Single-stream test file showed gaps at byte offsets 2,267,111 and 2,316,750 (known test pattern). Cause inferred from reading esp32 core 3.3.12 `cores/esp32/HWCDC.cpp` (`HWCDC::write`, `isCDC_Connected`), not confirmed with a USB analyser (worklog 15 Nov; project-log Report evidence bank row 15 Nov).

### 4.6 SD failure on 16 Nov

| Step | Result |
| :--- | :--- |
| Battery plugged in first, no USB | `sd=0 fault=sd_missing`; Reset on battery then came up green |
| After v0.2.1, battery power-up again | `sd=0`; after reseating jumpers: mounts, but runs stop with `sd_write_error` |
| bench_test T2 | "Mounted", 1844 MB, "Read back 0 bytes", 30,949.6 KB/s reported (writes failing instantly): FAIL |
| `sdcheck` (v0.2.2) | `mount=ok type=2 sectors=3776512 raw_read=ok raw_write=fail`; file system 27.4 MB used of 1,843.7 MB |
| 30 s full power-off | Still will not write |
| Pod 2's SD board, old breadboard | Mount failed; after reseating all jumpers T2 passed, then failed again after handling |
| New breadboard | Pod 2's SD board passes; pod 1's SD board fails (`sdcheck`: `mount=fail`) |
| Conclusion | Two faults: worn breadboard contact; pod 1's SD board faulty (retired) |

### 4.7 Battery and power

| Quantity | Value | Source |
| :--- | :--- | :--- |
| Gauge readings during USB-powered runs | 4.03 to 4.14 V; charge estimate 100.5 to 103.4% | Run footers, worklog 15 to 16 Nov |
| Battery drain, battery-only recording, 3 h test (T6) | **Not measured** | |
| Deep-sleep current | **Not measured** | |

### 4.8 Build sizes (Huge APP, 3 MB)

pod_logger v0.1: 1,080,002 B without Wi-Fi secrets, 1,222,852 B with (worklog 8 Nov); v0.2: 1,097,134 B and 1,244,104 B; v0.2.2: 1,100,850 B (worklog 15 to 16 Nov). No compiler warnings with `--warnings all`.

### 4.9 SD board tests, 18 to 19 Nov (added 25 Nov from `docs/worklog.md`)

- Pod 2 hardware, new 4 GB SD board on a breadboard, no capacitor, board dropped shortly before: pod_logger v0.2.2 at 10 MHz wrote files that could not be read back (`ERR sd_read`); bench_test T2 at 4 MHz passed (404.6 KB/s).
- v0.2.3 (SD at 4 MHz, new `sdtest` writing and checking 1 MB in 4 KB blocks): one `sdtest` FAIL, then `sdtest 512 512`, `4096 512`, `512 4096` and `4096 4096` all PASS on the same hardware, so the fault was intermittent (dropped board, breadboard contacts or supply), not a fixed problem with 4 KB transfers.
- With a capacitor across the SD board's VIN and GND (19 Nov): the 18 Nov RUN0001 copied and decoded complete (so the 18 Nov failures were reads); RUN0002 20.9 s, 10,467 samples, complete, 0 lost; `sdtest 4096 4096` PASS (one run; five planned). Pod 2's IMU reads about 3.6% above 9.81 m/s² when still (pod 1 about 2%).
- The 2 GB board (pod 1's) then failed to mount on the same wiring; checks never done. Soldering failed 19 Nov and the pods became future work.

## 5. Figures and tables available or worth making

- `docs/setup-guide.html`: breadboard wiring diagrams drawn to pin pitch (static SVG).
- Plots of RUN0002 and the SD 2 run (acceleration magnitude, per-axis acceleration, rotation rate): made in chat on 15 and 16 Nov, **not saved in the repo**; regenerate from `data/raw/pods/pod/RUN0002.BIN` and `data/raw/sd2-test/pod1/RUN0001.BIN` with `runpod.decode`.
- Worth making: (a) sampling architecture diagram (timer, sampler task, ring, SD writer; D5); (b) file-format diagram (header, records, footer) from contract section 4; (c) T3 and run summary table (section 4.1 and 4.2 above); (d) T7 before and after table with the byte-loss explanation (section 4.4 and 4.5); (e) SD fault diagnosis flow (section 4.6) for the reliability discussion; (f) state diagram of the pod (idle, recording, Wi-Fi, sleep, fault).

## 6. Open items (placeholders in the report)

- T5 Wi-Fi upload time, rate and success on the pod; NTP clock on real runs; `SYNCLOG.CSV` Wi-Fi lines.
- Battery-only recording, T6 power draw, 90 min / 3 h run-down, deep-sleep current; T4 multimeter comparison.
- NeoPixel colour behaviour under Boot presses (shared IO9) not yet reported back.
- Perfboard build with a 47 to 100 µF capacitor across the SD board's VIN and GND (recommended 17 Nov; not yet in `docs/wiring.md`); battery connected once.
- Replacement SD board (4 GB) for pod 2: arrived and tested 18 to 19 Nov (section 4.7); pod 2 not built.
- D3 (IO7) strapping check against the ESP32-C6 datasheet; D4 (500 Hz from 833 Hz versus native 833 Hz) still open.
- Unexplained I2C address 0x7E on the first scan after a reset (worklog 7 to 8 Nov).
- `pod_logger` v0.2 to v0.2.3, `decode.py` v0.2 and the related docs were committed as `1c278f5` (22 Nov). `decode.py` still reports `CONTRACT = "pod-data-file v0.1"` (Pipeline nit, 15 Nov).
- `firmware/bench_test/bench_test.ino` sets `SD_SPI_HZ` to 4 MHz (committed in `1c278f5`); pod_logger v0.2.3 also uses 4 MHz.

## 7. Source index (read these in full)

| File | What is in it |
| :--- | :--- |
| `firmware/pod_logger/pod_logger.ino` | Logger v0.2.2: CONFIG block, sampling, run control, footer, sleep, NeoPixel, Wi-Fi, USB commands, SD diagnostics |
| `firmware/pod_logger/log_format.h` | Header, record and footer structs (format v3) |
| `firmware/pod_logger/sketch.yaml`, `firmware/bench_test/sketch.yaml` | Pinned core, libraries and build options |
| `firmware/bench_test/bench_test.ino` | T1 to T4 and T3 test sketch (v0.3) |
| `firmware/secrets.h.example` | Template for Wi-Fi and upload settings (no real values) |
| `tools/pod_usb_copy.py` | USB block copy, CRC checks, logs download |
| `tools/pod_receiver.py` | Laptop Wi-Fi receiver |
| `tools/build.sh` | Compile and upload commands |
| `analysis/runpod/decode.py` | Decoder v0.2: header, footer, contract outputs |
| `docs/contracts/pod-data-file.md` | Format v3, samples table, metadata JSON, SD logs, integrity cases, change log (section 12) |
| `docs/contracts/upload.md` | HTTP PUT protocol and the server's logging (App thread; v0.2 matches pod_logger v0.2) |
| `docs/wiring.md`, `docs/setup-guide.html` | Pins and breadboard wiring |
| `docs/test-plan.md` | T1 to T7 methods and pass criteria |
| `docs/decisions.md` | D1 to D17 (firmware); A1 onwards are the App thread's |
| `docs/worklog.md` | Sections dated 4, 5, 6, 7, 8 Nov ("Claude Code") and "2026-11-15 (Claude Code, Firmware thread)" (contains 15 and 16 Nov firmware entries, interleaved with some Pipeline and App lines) |
| `README.md` | "Recording a run (pod_logger)" and NeoPixel table |
| `data/raw/pods/pod/` | Pod 1, v0.1 (pod ID unset): RUN0001 (trial), RUN0002 (desk test), TEST0020 (20 MiB T7 test pattern). IMU data only, no health data |
| `data/raw/pods/pod1/archive/` | Pod 1, v0.2: RUN0003 to RUN0006 (desk tests, format v3). RUN0999 was not recorded by this thread |
| `data/raw/sd2-test/pod1/` | SD 2 check: RUN0001 (desk test), TEST0001 (1 MiB pattern), `logs/` (RUNLOG, SYNCLOG, SYNCED) |
| `Cowork OS/Masters/Modules/Sensing and IoT/Project/00-project-log.md` | Rows written by this thread: Decisions 13 Nov (binary on the pod); Tests 8 Nov (T3 10 min); Report evidence bank 15 Nov (USB copy reliability) |

## 8. Literature or datasheets used

| Source | Used for | Section or page | Access |
| :--- | :--- | :--- | :--- |
| Adafruit, "Adafruit ESP32-C6 Feather" guide | Pins, power ("500mA peak" regulator), no native USB | Pinouts, power management, overview | Read in full (relevant pages) |
| Adafruit board files (Feather ESP32-C6, LSM6DSOX, SPI Flash SD; GitHub) and PrettyPins diagram | Printed labels, pin order, battery socket polarity, board dimensions | `.brd` files | Read |
| Adafruit, "Adafruit SPI Flash SD Card" guide | VIN 3 to 5 V, regulator 100 mA, logic follows VIN | Pinouts | Read |
| esp32 Arduino core 3.3.12 source | `HardwareSerial.h` (D7), `HWCDC.cpp` (byte loss), `pins_arduino.h` (IO9 NeoPixel), `HTTPClient.cpp`, `esp32-hal-rgb-led.c`, SD library | Named files | Read |
| Adafruit LSM6DS library 4.7.4, MAX1704X 1.0.3 source | Registers, scales, gauge API | Named headers and sources | Read |
| Espressif esptool documentation, ESP32-C6 boot mode selection | Strapping pins (D3) | Boot mode page | Read; full datasheet strapping table **not read** |
| PKCELL LP503035 cell specification | Cut-off 3.0 V, protection 2.4 V, charge 500 mA, dimensions | pp.2, 7, 8 | Read (via Imran's browser, 6 Nov) |
| XTX XTSD01G/02G/04G/08G datasheet Rev V3.1 (2019) | Supply 2.7 to 3.6 V, write current max 30 mA, no decoupling guidance | Section 6.2 | Read in full |
| Swissbit AN2111en, SD Memory Card Design-in, Rev 1.0 (2023) | Current peaks up to hundreds of mA for about 1 ms; supply must be buffered with capacitors; brown-out can activate NAND write protection | Sections 2.1 to 2.3 | Read in full |
| Big Mess O' Wires, "Limiting SD card inrush current" (2018) | Measured supply dips; 47 µF reduced a dip by 0.15 V; about 45 to 47 µF suggested | Post and comments | Read (blog with measurements, not a specification) |
| embeddedTS, "Filesystem Corruption with SD cards" | Power loss during writes as the main cause of corruption | Whole page | Read |
| Tom's Hardware forum thread "micro sd card become readonly after power off" | One user report of the same symptom; no fix | Whole thread | Read (anecdote) |
| LSM6DSOX datasheet (ST), MAX17048 datasheet | | | **Not read**; register facts come from the library source |

## 9. AI use (for the AI notice)

Claude Code (this thread) wrote the firmware, decoder, transfer tools, contract and test documents, ran the off-board tests (simulated pods, synthetic files), diagnosed faults from Imran's test output and the core source, and wrote these notes. Imran wired and soldered the hardware, ran every on-pod test, made the design decisions recorded as his, and chose the parts to buy.
