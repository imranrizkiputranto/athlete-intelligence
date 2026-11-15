# Worklog

Dated record of what was built, decided and measured in this repo. Newest entry at the bottom. Rubric tags: T = technical set-up and DSP, I = integration, S = solution, R = reporting.

## 2026-11-04 (Claude Code)

**Built**
- Repo scaffold (D1), git initialised locally on `main`, no remote, nothing pushed.
- `firmware/bench_test`: one sketch with a serial menu for T1 (IMU), T2 (SD), T3 (500 Hz logging with dropped-sample count), T4 (battery). All pins in one CONFIG block. Compiles for both boards (below). Not yet run on hardware.
- `docs/wiring.md`, `docs/test-plan.md` (T1 to T7 with pass criteria), `docs/decisions.md` (D1 to D7), `tools/build.sh`.

**Compile results** (arduino-cli 1.5.1 bundled with the Arduino IDE, isolated install, esp32 core 3.3.12, arduino:megaavr 1.8.8, libraries as pinned in `sketch.yaml`)

| Target | Flash | RAM (globals) | Warnings |
| :--- | :--- | :--- | :--- |
| Adafruit Feather ESP32-C6 (`CDCOnBoot=cdc`) | 377,350 B (28%) | 54,348 B (16%) | none |
| Arduino Nano Every | 28,976 B (58%) | 1,370 B (22%) | none (core's own ATmega328 emulation notice only) |

**Facts checked, and where** (T, I)
- C6 Feather pins (I2C IO19/IO18, STEMMA power IO20, SPI IO21/22/23, LED 15, NeoPixel and Boot on IO9, MAX17048 at 0x36): Adafruit learn guide "adafruit-esp32-c6-feather", pinouts page; matches the core variant file `variants/adafruit_feather_esp32c6/pins_arduino.h` and `variant.cpp` (sets IO20 high in `initVariant`).
- C6 has no native USB, only a built-in USB serial core: Adafruit guide overview page.
- `Serial` maps to UART0 unless CDC on boot is enabled: esp32 core 3.3.12 `cores/esp32/HardwareSerial.h`. Board default is Disabled (`boards.txt`). Hence D7.
- LSM6DSOX: WHO_AM_I register 0x0F reads 0x6C; default address 0x6A; STATUS 0x1E; gyro data from 0x22, accel from 0x28; available output rates 12.5 Hz to 6.66 kHz with 416 and 833 Hz either side of 500; scale 0.488 mg/LSB at ±16 g, 70 mdps/LSB at ±2000 dps; library enables block data update: Adafruit LSM6DS library 4.7.4 source (`Adafruit_LSM6DS.h`, `Adafruit_LSM6DSOX.h/.cpp`, `Adafruit_LSM6DS.cpp`).
- MAX17048 API (`begin`, `cellVoltage`, `cellPercent`, `getICversion`), address 0x36: Adafruit MAX1704X 1.0.3 `Adafruit_MAX1704X.h`.
- SD breakout: VIN 3 to 5 V, logic follows VIN; Arduino SD library: Adafruit "adafruit-spi-flash-sd-card" pinouts and Arduino pages.
- ESP32-C6 strapping: GPIO9 selects boot mode (pull-up), GPIO8 must be high for the serial bootloader: Espressif esptool docs, "Boot mode selection" (ESP32-C6). Full datasheet table not read (D3 provisional).
- Feather 3.3 V regulator is "500mA peak": Adafruit guide, power management page.

**Not verified yet / open**
- Nano Every pin numbers (background knowledge): check the board labels.
- Gyro zero-rate threshold (0.05 rad/s) in T1 is a working value, not a datasheet figure.
- D4: log at 500 Hz from 833 Hz ODR, or at native 833 Hz? Decide from T3.
- Storage estimate update: 16-byte records give about 28.8 MB/h per pod at 500 Hz (2 GB ≈ 69 h), not the 21.6 MB/h in the project log, which left out timestamps.
- Building for the C6 needs esp32 core 3.x; the Arduino IDE has 2.0.4 (used by Peek a Pika). Imran upgrades after 6 Nov. The core 3.3.12 install was several GB on disk (about 8 GB in my isolated test folder including downloaded archives).

**Next:** Imran solders, wires and runs T1 to T4 (5 Nov or after the IDE upgrade); record results below with the commit hash.

## 2026-11-05 (Claude Code)

**Feather pod 1: chip check after header soldering** (I)
- Imran soldered the Feather headers (first time; worried about heat damage).
- Read-only check with Espressif esptool 5.6.0 (`flash-id`, isolated install, nothing written to the board) over USB, port `/dev/cu.usbmodem14201`, USB only, nothing else wired.
- Result: chip answered. ESP32-C6FH4 (QFN32) revision v0.2; Wi-Fi 6, BLE 5, 802.15.4, single core + LP core, 160 MHz; embedded flash 4 MB detected; 40 MHz crystal; USB mode USB-Serial/JTAG (consistent with D7).
- Conclusion: chip, USB link, power and flash work. The header solder joints are not tested by this; T2 (SD on six header pins) tests them.

## 2026-11-06 (Claude Code)

**Bench setup guide** (R, I)
- Wrote `docs/setup-guide.html`: stage-by-stage breadboard guide (Feather alone, IMU alone, SD alone, battery alone, all together) with drawn-to-pitch pin diagrams, pass criteria, troubleshooting and a results table.
- Pin orders and printed labels verified from Adafruit's own design files: Feather ESP32-C6 `.brd` and PrettyPins 2 diagram; LSM6DSOX `.brd`; SPI Flash SD Card `.brd` (GitHub, adafruit/*-PCB repos). Feather prints `3V`, `GND`, `SCK`, `MO`, `MI`, `IO7`, `SCL`, `SDA`. IMU main header: VIN, 3Vo, GND, SCL, SDA, DO, CS, I1, I2. SD header: VIN, 3V3, GND, SCK, MISO, MOSI, CS.
- Battery socket: pad 2 = VBAT (+), pad 1 = GND; the + contact is the one further from the USB-C port (board file).
- Battery (read 6 Nov via Imran's browser): Pimoroni BAT0003 page says only "standard 2-pole JST connector" with protection circuitry; avoid discharging below 3.0 V, protection at 2.4 V. Linked cell spec PKCELL LP503035: plug JST-PHR-2P (fits the Feather's JST-PH socket), red and black UL1007 24 AWG leads, labelled 反向插头 ("reverse plug", my translation); 3.0 V discharge cut-off; max charge 500 mA (1C); max continuous discharge 750 mA (1.5C); protection board over-discharge 2.4 V, over-charge 4.30 V (pp.2, 7, 8). Two customer reviews report correct polarity on Feathers (not evidence). Polarity still to be measured before connecting.
- Firmware note for later: stop logging well above 3.0 V (for example 3.3 V from the MAX17048) so the cell is never run into its 2.4 V protection.
- Noted: one 12-pin label is printed "12" on the top layer but the net is IO14 (board file and pin diagram); unused.
- `docs/wiring.md` updated to the printed labels (3V, MO, MI) and to point at the guide.

## 2026-11-07 (Claude Code)

- `docs/setup-guide.html`: diagrams and the Stage 1 and Stage 2 wire tables were drawn by JavaScript, so they were missing in viewers that block scripts in local files (Imran saw a page without diagrams). Rendered them once in a browser and embedded the result as static SVG and HTML; the page now has no script. Diagram content unchanged; the generator remains in git history (commit bd92fac).

**T1, pod 1, first run** (7 Nov, Imran; firmware `bench_test v0.1`, commit 8ae5811) (T, I)
- Set-up: IMU on the STEMMA QT cable (option A); board flat; USB power. This also shows the IDE upgrade and upload worked (Stage 0 effectively passed).
- I2C scan: 0x36 (Feather MAX17048, expected), 0x6A (IMU), 0x7E (unexplained; check by scanning with the IMU unplugged).
- WHO_AM_I = 0x6C (LSM6DSOX, correct).
- First sample after configuration: az 29.96 m/s², gyro about 0.37 rad/s (likely settling right after reset and reconfiguration; cause not confirmed from the datasheet). Steady samples: ax ≈ 0.09, ay ≈ -0.47, az ≈ 10.00 m/s²; gyro within ±0.007 rad/s; 21.7 °C.
- Reported: mean magnitude 10.410 m/s², T1 FAIL. The fail is a test-sketch flaw: the transient sample is included in the 50-sample mean. Estimated from the printed lines without it: about 10.0 m/s² (pass); only every 5th sample is printed, so the unprinted ones are not visible.
- Steady magnitude about 10.0 vs 9.81: +2%, inside the ±0.5 m/s² criterion; accelerometer offset and sensitivity calibration to consider before the gait analysis.
- Fix (firmware `bench_test v0.2`): after configuring the IMU, wait `IMU_SETTLE_MS` = 200 ms and discard `IMU_DISCARD_READINGS` = 10 readings before any test uses data (T1, and T3 when it configures the IMU itself). Working values, not datasheet figures. Compiles with no warnings against Imran's IDE install (esp32 3.3.12, libraries as pinned): Feather 377,156 B flash, 54,348 B RAM; Nano Every 28,888 B, 1,370 B. Next: re-upload, rerun T1 on all 6 faces.

**T2, pod 1** (7 Nov, Imran; firmware `bench_test v0.2`, commit 510c396) (T, I)
- Set-up: SD breakout on the breadboard, wired directly (3V to VIN, GND to GND, SCK, MO to MOSI, MI to MISO, IO7 to CS); SPI at 10 MHz (`SD_SPI_HZ`).
- Result: mounted; card type SD; size 1844 MB; 4 KB pattern read back with 0 mismatches; write speed 854.1 KB/s over 1 MB in 512-byte blocks; longest single block write 6.57 ms. **T2 PASS.**
- Meaning: the six Feather header joints used by the SD wiring (3V, GND, SCK, MO, MI, IO7) work, and IO7 works as chip select on the bench (decision D3: bench part confirmed; datasheet strapping table still unread).
- Headroom: logging needs about 8 KB/s (16-byte records at 500 Hz), so about 100x margin. A 6.57 ms stall is about 3 samples at 500 Hz against a 2048-record (4.1 s) ring buffer. T3 writes 4 KB blocks, whose worst-case stalls may be longer; T3 measures them.

**T1 rerun, pod 1, six faces** (7 to 8 Nov, Imran; firmware `bench_test v0.2`, commit 510c396; IMU on STEMMA QT cable) (T)

| Face | Mean ax, ay, az (m/s²) | Magnitude | Mean gyro x, y, z (rad/s) | Result |
| :--- | :--- | :--- | :--- | :--- |
| 1 (+z up) | 0.184, -0.479, 10.017 | 10.030 | -0.0026, -0.0035, 0.0042 | PASS |
| 2 (-z up) | -0.582, -1.915, -9.469 | 9.678 | 0.0040, -0.0082, 0.0058 | PASS |
| 3 (+y up) | 0.099, 9.414, -0.040 | 9.414 | -0.0009, -0.0033, 0.0069 | PASS |
| 4 (-y up) | -0.051, -10.035, -0.454 | 10.045 | 0.0007, -0.0034, 0.0074 | PASS |
| 5 (+x up) | 9.875, -0.423, 0.083 | 9.885 | -0.0026, -0.0009, 0.0076 | PASS |
| 6 (-x up) | -9.778, -0.267, 0.180 | 9.783 | -0.0052, -0.0004, 0.0049 | PASS |

- **T1 PASS on all six faces.** Settling fix confirmed: no start-up spike in any run. Temperature 22.9 to 23.5 °C.
- Rough per-axis calibration from opposite faces (offset = mean of the two, scale = half the difference / 9.80665): x offset +0.05 m/s², scale 1.002; y offset -0.31 m/s², scale 0.992; z offset +0.27 m/s², scale 0.994. Face 2 was tilted about 11° (ay = -1.9), so the z values are approximate. Offsets of about 0.3 m/s² (about 30 mg) on y and z are worth correcting in the analysis (six-position calibration on a level surface); not yet checked against the datasheet's zero-g offset specification.
- Gyro: all means under 0.009 rad/s (0.5 °/s); z shows a consistent small bias (+0.004 to +0.008 rad/s). Odd single samples (for example 0.184 rad/s on face 4) are hand movement just after placing the board.
- 0x7E: seen only on the first scan after an upload (also on 7 Nov), absent on the next five scans. Probably not a real device; still unexplained. Check: press Reset then type `1` at once, with and without the IMU plugged in.

**T4, pod 1** (8 Nov, Imran; firmware `bench_test v0.2`, commit 510c396) (I)
- Set-up: 500 mAh LiPo connected after the dry-fit and polarity check; USB connected (needed for the Serial Monitor), so the readings may include charging.
- Result: MAX17048 found, IC version register 0x12. Readings: 0.000 V 0.0 % (first read), then 3.991, 3.994, 3.994, 3.995 V at 76.0 %. Sketch plausibility check PASS.
- The first 0.000 V reading most likely came before the gauge had its first measurement ready (not confirmed from the datasheet); the sketch should wait or discard the first reading, as for the IMU.
- Multimeter comparison (USB unplugged, pass within 0.05 V): pending.

**Full run `a`: T1, T2, T4, T3, pod 1** (8 Nov, Imran; firmware `bench_test v0.2`, commit 510c396; IMU on STEMMA QT, SD wired as T2, battery connected, USB connected) (T, I)
- T1 PASS (magnitude 10.029 m/s², flat). T2 PASS (851.1 KB/s, longest 512 B write 8.10 ms). T4 plausibility PASS: first read 0.000 V again, then 4.068, 4.086, 4.121, 4.171 V at 101.1 % (voltage rising within 5 s: charging on USB; a charging voltage, not a resting one).
- **T3 PASS (60 s at 500 Hz):** 29,999 timer ticks and 29,999 samples captured (the timer stops just before the 30,000th tick); 0 missed ticks, 0 ring overflows, 0 I2C errors; achieved rate 500.000 Hz; interval min and max both 2,000 µs; 0 stale reads; I2C read mean 567 µs, max 659 µs (28 to 33 % of the 2 ms period at 400 kHz); longest SD write (4 KB block) 7.00 ms; ring high-water 256 of 2,048 (one block: the ring never backed up beyond the normal write batch); file header ok, 29,999 records, 0 gaps over 3 ms, 0 non-increasing timestamps. File size about 480 KB per minute (28.8 MB/h).
- Interpretation: on the bench, the single-core ESP32-C6 samples 6 channels at 500 Hz and writes to the SD chip with no loss and large margin (D5 design holds for 60 s). R1 (at least 95 % of samples) met on the bench.
- D4 evidence: 0 stale reads at 833 Hz ODR, as designed. At native 833 Hz the I2C read would take about 47 to 55 % of the 1.2 ms period; feasible but tighter, and a free-running IMU clock against the ESP32 timer would need data-ready (INT1) or FIFO timing rather than a timer. Still open.
- 0x7E appeared again on the first scan after a reset only (third time); pattern holds.
- Still to do: T3 10-minute run; T4 multimeter comparison with USB unplugged (BAT to GND).
- Firmware `bench_test v0.3` (8 Nov): new command `l` runs T3 for 10 min (`T3_LONG_DURATION_S` = 600) without editing the sketch; `3` stays 60 s. Compiles with no warnings (Feather 377,204 B flash; Nano Every 28,904 B). Test plan and setup guide updated.

**Mechanical data for the enclosure** (8 Nov, Claude Code) (I, R)
- Source: Adafruit EAGLE board files (GitHub adafruit/Adafruit-ESP32-C6-Feather-PCB, Adafruit-LSM6DSOX-PCB, Adafruit-SPI-Flash-SD-Card-PCB), Dimension layer and element positions; coordinates in mm, origin at the board's lower-left corner in Adafruit's top view.
- Feather ESP32-C6: 50.80 x 22.86 mm. Holes: plated 2.5 mm at (2.54, 2.54) and (2.54, 20.32) (USB-C end); unplated 2.2 mm at (48.26, 1.84) and (48.26, 20.96). USB-C centred at (3.94, 11.43) on the x = 0 edge; battery JST-PH at (10.92, 17.72); Reset button (10.80, 5.08); Boot button (16.13, 5.08); STEMMA QT (right-angle) at (23.11, 11.43); red LED 15 at (1.46, 17.53); CHG LED at (1.46, 5.46); NeoPixel at (30.54, 5.84). Headers along y = 1.27 (16-pin) and y = 21.59 (12-pin).
- LSM6DSOX breakout: 25.40 x 17.78 mm; plated 2.5 mm holes at (2.54, 15.24) and (22.86, 15.24); IMU chip centre (12.70, 8.89); STEMMA QT sockets at (2.54, 8.89) and (22.86, 8.89); main header along y = 2.54.
- SPI Flash SD breakout: 21.59 x 17.78 mm; plated 2.5 mm holes at (2.54, 15.24) and (19.05, 15.24); header along y = 2.54.
- Battery (PKCELL LP503035 spec p.8): max 37.0 x 30.5 x 5.3 mm, lead 100 ± 5 mm. STEMMA QT cable 50 mm.
- Not in the board files: component and stack heights (to measure with calipers).

## 2026-11-08, later (Claude Code)

**Run logger, USB copy, Wi-Fi upload, decoder** (I, T, S, R)
- Design chosen by Imran: Boot-button toggle (D8, to be refined after experience); pod uploads to a laptop receiver for now (D9); keep files and mark synced only after a CRC match (D10).
- `firmware/pod_logger/pod_logger.ino` (v0.1): sampling core from T3 (500 Hz timer, sampler task, 2048-record ring, 4 KB SD writes); one file per run `/RUNS/RUNnnnn.BIN` (format v2, D12); `RUNLOG.CSV` line per run; file flush every 10 s; battery read on the sampler task every 5 s, stop below 3.30 V for 3 checks, refuse start below 3.50 V on battery (D13); max run 3 h; LED patterns; USB commands (status, list, get, ack, start, stop, wifi, mkdummy, delete-synced); Wi-Fi sync uploads unsynced files by HTTP PUT with CRC-32 and sets the clock by NTP.
- Build: compiles with no warnings on esp32 3.3.12. Without `secrets.h` 1,080,002 B; with Wi-Fi 1,222,852 B, which is 93% of the default app partition, so the sketch uses "Huge APP" (D11): 34% / 38% of 3 MB.
- `tools/pod_usb_copy.py`, `tools/pod_receiver.py`, `analysis/runpod/decode.py`.
- Off-board tests (scratch files, not committed):
  - Header layout: offsets printed by compiling `log_format.h` on the Mac match the decoder (podId at 28, firmware at 40, record gyro at 4, accel at 10; 64 and 16 bytes).
  - Decoder on a synthetic v2 file written with the firmware's own struct: 5,000 records across a 32-bit micros() wrap, unwrapped correctly; 1 g raw (2049 counts) decodes to 9.806 m/s²; 143 gyro counts to 10.01 °/s; a planted 6 ms gap detected (99.96% kept).
  - Receiver (localhost): good upload saved byte-identical and confirmed; wrong key 401; wrong CRC 422 and nothing saved; path escape attempt 400.
  - USB copy against a simulated pod on a pseudo-terminal speaking the same protocol: first transfer of one file deliberately corrupted, refused and not marked synced; the next run re-copied only that file; both saved files byte-identical; a third run found nothing to copy.
- Not yet tested on hardware: button handling, LED patterns, low-battery stop, Wi-Fi on the ESP32-C6, real USB transfer speed (T7), real Wi-Fi speed (T5).

**T3 10-minute run, pod 1** (8 Nov, Imran; firmware `bench_test v0.3`, commit eebbdaa, command `l`; IMU on STEMMA QT, SD wired; battery unplugged, USB power; Serial Monitor at 9600, which does not matter on the C6's USB serial) (T, I)
- **T3 PASS (600 s at 500 Hz):** 299,999 timer ticks and 299,999 samples captured; 0 missed ticks, 0 ring overflows, 0 I2C errors; achieved rate 500.000 Hz; interval min 1,989 µs, max 2,011 µs (±11 µs, 0.55% of the period; the 60 s run showed 2,000 / 2,000); 0 stale reads; I2C read mean 567 µs, max 707 µs; longest SD write (4 KB) 6.92 ms; ring high-water 256 of 2,048 at every 10 s check; file header ok, 299,999 records, 0 gaps over 3 ms, 0 non-increasing.
- Progress lines every 10 s all show missed = 0 and ring max = 256: no rare SD stall appeared in 10 min. About 4.8 MB written.
- Interpretation: R1 met on the bench over 10 min; the D5 design (timer, sampler task, ring, 4 KB writes) holds with the ring never more than one block deep. The same sampling core is used in pod_logger.

## 2026-11-13 (Claude Code, App thread)

**Upload contract, server, dashboard** (I, S, R)
- Read: HANDOVER, project log (scope v0.4, RQ v0.4, cloud options, 13 Nov decisions), Foot Pod Architecture page, guide pp.1 to 3, Week 4 comms notes, `pod-data-file.md` draft, existing `pod_logger` Wi-Fi sync and `tools/pod_receiver.py`.
- Imran approved (13 Nov): stack (FastAPI + MongoDB in Docker/OrbStack, React + Vite + TypeScript), writing `upload.md` and the scaffold; LLM via OpenRouter free models; heart rate uploaded on the dashboard; files grouped into runs by start time, with three sync jumps before and after each run.
- `docs/contracts/upload.md` v0.1 (draft): formalises the existing `PUT /upload/<pod>/<file>` + `X-Pod-Key` + `X-CRC32` protocol, so the firmware needs only a new `RECEIVER_URL`; adds per-pod keys, idempotent duplicates, same-name-different-CRC kept as `RUNnnnn_<crc>.BIN`, upload event log for RQ5, protocol choice table (HTTP vs MQTT vs CoAP vs BLE) and TCP/IP layer mapping. Four open questions (optional pod headers, grouping window, dashboard login, port 8080).
- `server/`: FastAPI app (`app/`), MongoDB 7 via `docker-compose.yml` bound to 127.0.0.1, `.env.example`, fixture `fixtures/example-analysis.json` (invented numbers; shape is a proposal for `analysis-output.md`), pipeline adapter (`fixture` or `runpod` mode), LLM module (OpenRouter, prompt `explain-v0.1`, number check against the JSON), tests.
- `dashboard/`: React 18 + Vite 5 + TypeScript + Recharts: runs list; run page with metric cards (early vs late), time-series charts with early/late bands, data-quality notes, RPE form (CR-10, minutes, session load), explanation panel (numbers highlighted green if found in the JSON, red if not; usefulness rating 1 to 5), files panel (move file to another run, add heart-rate export, reprocess).
- Tests: `uv run pytest` 9 passed against local MongoDB (test database `runpod_test`): bad key 401, unknown pod 401, bad path 400, CRC mismatch 422, good upload 200 with the CRC in the body (the firmware's check), duplicate 200, two pods 4 s apart grouped into one run, no-clock files make separate runs and can be moved, fixture analysis stored with upload-to-processed time, RPE validation and session load, heart-rate upload, upload log holds saved/duplicate/rejected, explanation returns 503 without a key, number checker. `tsc -b` clean; `vite build` ok.
- Smoke test: server on :8080 and dashboard on :5173; a synthetic 60 s v2 file (480,064 B) uploaded with the `curl` recipe in `upload.md` section 9: 200, CRC matched, processed 0.1 s after upload; run page rendered (metrics, charts, fixture banner); RPE saved through the form (session load 150). Smoke data then deleted from MongoDB and `data/raw/pods/pod1/`.
- Not yet tested: a real pod upload over Wi-Fi (needs the pod and `RECEIVER_URL`), a real OpenRouter call (needs `OPENROUTER_API_KEY` and a model), the `runpod` pipeline mode (Pipeline not written), Sensor Logger zip parsing (stored only; parsing is the Pipeline's job).
- Local only: `server/.env` created with two generated pod keys (git-ignored); copy each into that pod's `secrets.h` as `POD_API_KEY`.
- Later 13 Nov: LLM model set to `openrouter/free` (OpenRouter's free-models router, which picks a free model at random per request; the model that answered is stored per explanation). Called directly with `httpx`, no LLM framework, so prompt, response, usage and timing are logged for RQ4. First key in `server/.env` was not an OpenRouter key (401); replaced by Imran. A real explanation call is not yet confirmed.
- 13 Nov, evening: first real explanation confirmed by Imran on the sample (fixture) run: `openrouter/free` routed to `recursive/flint-v1.0:free`, 46.7 s, 4,623 tokens, cost $0; number check flagged 3 of 24 numbers (`2026`, `11`, `31`), which are parts of the start date and time. These come from a text field in the JSON, so they are false positives of the checker, not model errors. The earlier 401 attempt (wrong key) is stored as a failed explanation. Importing the two phone runs (22 Oct, 27 Oct) is deferred until the Pipeline is done (Imran).
- 13 Nov: number checker now also reads numbers inside JSON text fields (dates, times, notes), tagged "(text)" in `json_path`; new test added (10 of 10 pass). The stored explanation was re-checked: 0 of 24 numbers unmatched (was 3).

## 2026-11-13 (Claude Code, Pipeline thread)

**Design, contract, readers and quality checks** (T, R)
- Read: HANDOVER, project log (scope v0.4, RQ v0.4, decisions, pilot run 1), Lecture 4 notes, slides s.16, 17, 31 to 37, 45 to 50 and transcript L228 to 270, L598 to 720, L858 to 884; `03-assessment-prep.md`; `pod-data-file.md`; `upload.md`; `server/app/pipeline.py`.
- Wrote `docs/analysis-design.md` and `docs/contracts/analysis-output.md` (draft v0.1). Imran's answers (13 Nov): runs mainly on the treadmill, so matched pace uses a treadmill speed schedule in the run notes (GPS on for outdoor runs); the App uploads the whole Sensor Logger export (HR is timed through the phone's jump marker, since a 1 Hz strap cannot show jumps); the Pipeline writes the findings and the LLM refines them without changing numbers.
- Threshold run 27 Oct (Imran): treadmill, RPE 6, warm-up about 7 to 8 min, 2 × 15 min with about 3 min recovery, phone in a thigh pocket (compression tights), three jumps at the start only (none at the end).
- **Sensor Logger units established from the data** (threshold run): `Accelerometer.csv` + `Gravity.csv` matches `AccelerometerUncalibrated.csv` × 9.79 (median magnitude ratio; per-axis r 0.98 to 0.9997), so `Accelerometer.csv` is gravity-removed acceleration in m/s², `Gravity.csv` m/s² (median |g| 9.807), uncalibrated total acceleration in g. Not yet confirmed against Sensor Logger's documentation; the reader re-checks it on every file. This corrects the kickoff note's guess that `Accelerometer.csv` was in g.
- Code (pipeline 0.1.0): `analysis/runpod/{config,streams,quality,pipeline,__main__}.py`, `readers/{sensorlogger,pod}.py`, `analysis/config/pipeline.toml`, `analysis/tests/` (16 tests), `analysis/requirements.txt`, `analysis/README.md`. `runpod/__init__.py` (Firmware's file) gained a usage line and `__version__`.
- `analyse_run(pod_files, hr_files, phone_export_dirs, run_notes)` keeps the server's current call working: an HR file inside a Sensor Logger export pulls in the whole export.
- Test change: the plateau (clipping without known full scale) rule first flagged a pod at rest, because quantised noise repeats small values. It now only counts plateaus at |value| ≥ 4 g (acc) or about 500 °/s (gyro); new test for noise at rest.
- **Results** (`python3 -m runpod run ...`, outputs in `data/processed/runs/`, git-ignored):

| Run | Stream | Samples | Measured rate | Interval median, max (ms) | Gaps | Kept | Notes |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: | :--- |
| Easy 22 Oct | phone IMU | 334,091 | 99.418 Hz (nominal 100, −0.58%) | 10.059, 10.202 | 0 | 100% | no HR in export (caveat `no_hr`); peak |a| 95.2 m/s², no plateaus |
| Threshold 27 Oct | phone IMU | 246,279 | 99.422 Hz (−0.58%) | 10.058, 10.061 | 0 | 100% | peak |a| 79.3 m/s², no plateaus; 41.3 min |
| Threshold 27 Oct | COROS HR | 2,475 | 1.001 Hz | 975, 1,755 | 0 (> 3 s) | 100% | 81 to 178 bpm, median 167; 0 out of range |

- Session load (threshold): RPE 6 × 41.3 min = 248 AU (recording length; marker-to-marker once sync exists).
- Next: stage 3 sync (jump detection; start marker only on 27 Oct, so drift `not_computed`), stage 4 segments, cadence and HR drift on the threshold run.
- 13 Nov, later: alignment of the server fixture and dashboard types with `docs/contracts/analysis-output.md` is ON HOLD until the Pipeline thread finishes the pipeline (Imran). Import of the two phone runs waits for the same point. Meanwhile: dashboard redesign to a polished public-facing site using Imran's personal-website design system.

## 2026-11-13, later (Claude Code, Pipeline thread)

**Pipeline 0.2.0: sync, segments, cadence, HR metrics, findings** (T, R)
- Threshold run speeds (Imran): warm-up and recovery jog about 7.2 km/h, reps 10.9 km/h (5:30 min/km). Run notes kept outside the repo for now (Claude scratchpad, `threshold_run_notes.json`).
- **Independent check before building** (script reading the raw CSVs with no `runpod` code): sample counts, rates, longest intervals and HR range identical to the pipeline's; per-30 s cadence and HR showed warm-up, both reps and the recovery.
- **Sync** (`runpod/sync.py`): marker = three |a| peaks 0.30 to 0.80 s apart after a quiet spell (std below half the run's median 2 s std), in the first or last 120 s. Found on both runs: easy 22 Oct at 18.5, 19.0, 19.5 s and 3356.0, 3356.5, 3357.0 s (matches the pilot log, found independently on 22 Oct); threshold 27 Oct at 15.9, 16.4, 16.9 s and **2474.7, 2475.2, 2475.7 s (55, 79, 100 m/s²): an end marker after all**, although Imran remembered none; to confirm with him. Cross-clock alignment, cross-correlation refinement and drift tested on synthetic data (pod clock 3 s late and 200 ppm fast: recovered within 30 ppm, markers within 15 ms).
- **Cadence** (`runpod/cadence.py`): spectral (20 s windows, 5 s hop, parabolic peak interpolation) plus a fine running mask (4 s windows, 1 s hop: running if the dominant frequency in 1.5 to 4 Hz is at least 2.3 Hz and std at least 3 m/s²). Two fixes from the data: walking around the jumps (about 125 steps/min) first passed as running, so the band starts at 2.3 Hz; 20 s windows smeared short stops, hence the fine mask. Foot pods search half the band and double it (one cycle per stride); untested on pod data.
- **Segments** (`runpod/segments.py`): schedule times taken from the start of running; inner boundaries snapped to a stop (each stop serves only its nearest boundary, a bug found by the synthetic test) or placed at the best cadence change point. Threshold: warm-up 10.3 to 466.8 s, rep 1 466.8 to 1381.3 s, a 37 s walking spell 1381.3 to 1418.3 s (stride rhythm below running while the treadmill slowed; to confirm with Imran), recovery jog to 1571.8 s, rep 2 to 2439.3 s (run clock, zero at the first start jump). Easy run: two running blocks either side of the treadmill stop (1924.6 to 1944.6 s), 171.2 and 171.6 steps/min (pilot: 171).
- **Metrics** (`runpod/metrics.py`): moving-block bootstrap CIs (60 s blocks) because HR and cadence series are autocorrelated (Lecture 4 s.32 to 35); medians when skew above 1. HR metrics leave out 15 s at segment ends (boundary uncertainty; the synthetic test recovered a planted 0.5 bpm/min drift only after this trim). Foot-only metrics emitted as `not_valid` for phone data.
- **Findings** (`runpod/findings.py`): rule-written; a check confirms every number in a finding appears in `llm_input`; a planted invented number is caught in the tests.
- Bugs found and fixed in this session: a variable clash multiplied cadence by an FFT bin index (about 84,000 steps/min; caught on the real run); bpm changes rounded to whole numbers (now 0.1).
- Tests: 21 pass (new `tests/test_stages.py` with synthetic sessions of known boundaries, drift and clock error).
- **Threshold run results** (phone in thigh pocket; RPE 6; 41.0 min marker to marker; load 246 AU):

| Segment | Cadence (steps/min) | HR mean (bpm) |
| :--- | ---: | ---: |
| Warm-up | 170.8 | 142 |
| Rep 1 | 175.5 | 168 |
| Recovery jog | 172.6 | 148 |
| Rep 2 | 176.4 | 167 |

  HR drift within rep 1 0.28 bpm/min (95% CI 0.12 to 0.54), rep 2 0.19 bpm/min; late (last 5 min of rep 2) vs early (min 2 to 7 of rep 1): HR +0.4 bpm (CI includes 0), cadence +0.8% (CI 0.6 to 1.0). One run, phone data: descriptive only.
- Not done: gait events (stage 5), contact time vs HR cross-correlation, and the stale output folder `data/processed/runs/2026-10-27_0653_threshold-run-2x15/` from the 0.1.0 run (removal blocked by a safety check; Imran can delete it).

**Correction, same evening: no end markers** (T, R)
- Imran confirmed he did **no** jumps at the end of the 27 Oct run, so the "end marker" above (2474.7 to 2475.7 s) was a false positive. Cause found in the data: real jump markers show a flight phase (|a| 0.5 to 1.3 m/s²) before **each** of the three landings; the end events have none before the first peak (5.6 m/s² on 27 Oct, 6.4 m/s² on 22 Oct), i.e. two flights, likely a hop off the belt.
- The easy run's "end jumps at about 3356 s" (pilot log, my reading on 22 Oct, never confirmed by Imran) has the same signature and is now also rejected; to confirm with Imran.
- Fix: `sync.flight_max_ms2 = 3.0` within `flight_search_s = 0.45` before every landing; start and end searches limited to their own half of the recording (a short synthetic run exposed the overlap). New test `test_step_off_without_first_flight_is_not_a_marker`; real-run tests now assert no end marker on either run. 22 tests pass.
- Effect: both runs `marker_missing_end`; durations back to recording length (threshold 41.3 min, load 248 AU; easy 56.0 min). Segments, metrics and findings unchanged (phone-only runs share one clock, so no drift correction was involved).
- The 37 s not-running spell on 27 Oct: 23:17 to 23:54 into the recording (1381.3 to 1418.3 s after the first start jump), right at the end of rep 1.

**Dashboard redesign: public project site** (13 Nov, App thread) (I, S, R)
- Imran's choices: landing page plus app (SOP Opera pattern); logs = run log and system log; dark-first product look using his personal-website design system (`Cowork OS/Career/Personal Website/design/tokens.css`, copied unchanged to `dashboard/src/tokens.css`; Space Grotesk and JetBrains Mono self-hosted via @fontsource; 2px outlines, hard offset shadows, green accent; light mode toggle remembered); assistant-style explanation on the run page.
- Pages: `/` landing (hero with a live latest-session widget, the question with the Apte 2021 contact-time finding, six-stage how-it-works, evaluation with RQ1 to RQ5 and live RQ4/RQ5 numbers, architecture flow and protocol-layer table, about and privacy), `/runs` run log, `/runs/:id` run page (metrics with early vs late bars, theme-aware charts with early/late bands, assistant, CR-10 RPE scale, data quality, files), `/system` system log (upload events including rejections, processing times). Sticky nav with section highlighting, mobile menu, skip link, 404.
- Assistant: suggested questions only (`explain`, `late_change`, `data_quality`, fixed server-side presets so RQ4 stays comparable); thinking steps track the real request, then the reply streams word by word; numbers highlighted if verified, dashed if not; model, latency, cost and a 1 to 5 rating under each answer. Typed questions show a "coming soon" card (free chat is kickoff item 6, later).
- Server: `GET /api/eval/summary` (headline RQ4/RQ5 numbers and the latest run), `GET /api/questions`, explanations accept `question_id` (prompt `explain-v0.2`, question stored per explanation). Tests 11 of 11 pass.
- Checked in the browser: desktop 1440 and mobile 375 (no horizontal scroll), dark and light; a live `late_change` question answered by an OpenRouter free model in about 55 s with every number verified. Fixed during checks: menu button visible on desktop, oversized icons, architecture flow overflow, page gutters on mobile, run-page split not stacking on mobile, sub-second times shown as 0.0 s.
- Not done: Lighthouse and accessibility audit; contrast of the green accent on the light theme follows the design system's rules (accent never used as text on cream).

**Correction to the correction: both runs do have end markers** (T, R)
- Imran was unsure about 22 Oct and asked whether the data shows it. Traced the endings as sequences of flight phases and impacts: both endings (22 Oct from 3356 s, 27 Oct from 2474.7 s) show standing still for about 3 s (1 s std 0.3 to 0.6 m/s²), a push-off (55 to 60 m/s²), then three flight→landing cycles: flights 0.16 to 0.21 s near free fall (0.1 to 1.3 m/s²), landings 0.45 to 0.51 s apart, the same signature as the known start jumps.
- The earlier "no flight before the first landing" was my error: the peak-based detector took the strong push-off as the first landing and dropped the soft third landing (34 and 43 m/s², below its 45 m/s² threshold).
- Detector rebuilt on flight→landing cycles (`sync._flights`; config `flight_max_ms2`, `flight_merge_s`, `flight_min_s`, `landing_search_s`, `landing_min_ms2_phone = 25`); the peak-height threshold is gone. Markers: 27 Oct landings 15.89, 16.37, 16.87 s and **2475.21, 2475.66, 2476.13 s**; 22 Oct 18.52, 18.99, 19.45 s and **3356.49, 3356.96, 3357.47 s**. Durations marker to marker: 41.0 and 55.6 min (threshold load 246 AU).
- **The 27 Oct ending contradicts Imran's memory** (he recalled no end jumps); the data shows the three-jump signature after standing still. Recorded as the data's reading, not as fact.
- Tests: two-flight sequence rejected; push-off plus soft last landing accepted; real-run tests assert end markers on both runs. 23 pass.
- Raw-data check (Imran's request; standalone script on `AccelerometerUncalibrated.csv`, total acceleration in g, no `runpod` code): both endings match the start jumps sample for sample in structure: standing at 1.0 g (22 Oct about 3.7 s, 27 Oct about 4 s), a dip to 0.6 to 0.7 g, push-off 5.7 to 6.3 g, then three airborne phases (0.1 to 0.3 g, about 0.1 to 0.2 s each) each ending in a landing (22 Oct 8.1, 6.5, 4.3 g; 27 Oct 8.2, 10.4, 3.5 g), then standing at 1.0 g until the recording stops (3.1 s and 1.0 s later). Verdict: three end jumps on both runs.

**Zipped exports and commit** (I, R)
- The server stores the dashboard HR upload as it arrives (.zip or .csv), so `analyse_run` now accepts a zipped Sensor Logger export (`readers/archive.py`: refuses absolute or `..` member paths and archives unzipping above `input.max_unzipped_mb` = 1000; one export per zip; macOS `__MACOSX` entries skipped) and a lone HR CSV (own UTC clock, no marker). The CLI takes a .zip too. Pipeline 0.2.1.
- Check: the 27 Oct export zipped (62 MB) gives identical metrics, findings and sync to the folder. 29 tests pass (new `tests/test_archive.py`: flat and nested zips via the server-style call, path escape refused, size cap, no Metadata.csv, lone HR file).
- For the App thread: the server's 50 MB `max_hr_bytes` is below a real export zip (62 MB); RPE and run notes still to pass as `run_notes=`.

**Dashboard restyle: sporty look** (13 Nov, App thread) (S, R)
- Imran found the first redesign too close to his personal site and asked for a cleaner, sportier look after Githolt, Runna, Strava (dashboard) and Sawad; layout outlined and approved before building; keep dark and light themes.
- New theme (`dashboard/src/theme.css`, own tokens; the personal-site tokens file was removed): near-black and warm off-white themes, hairline borders, 16 to 24px radii, soft shadows, signal-orange accent (#FF6B2C, not a brand colour); Inter for text, Barlow Condensed for headlines and numbers, JetBrains Mono for labels. Rules kept from Imran's design system: accent never used as small text on light (separate `--accent-text`), haloed focus ring, 4px spacing, reduced motion.
- Layout: floating pill nav (Overview, Training, System; icons only on phones); landing with two-tone hero "Measure the fade. / Not just the pace." and a phone-framed live session, live stats strip, numbered how-it-works rows, a Githolt-style "check a run" card that ticks through the analysis then shows the contact-time result (data only, no invented coaching claims), research questions as list rows with live values, architecture flow and layer table, about. Training is a Strava-style feed (totals card, run cards with stat line and contact-time sparkline, sync-health card). Run page: big stat line, tabs Overview / Ask / Effort / Data (URL `?tab=`), arrow-key tab navigation.
- Server: `GET /api/runs` now includes a per-run `summary` (duration, four headline metrics, one downsampled series) for the feed; test added, 12 of 12 pass.
- Checked in the browser at 1440 and 375 px in dark and light; no horizontal scroll; production build ok. Not yet audited with Lighthouse or axe.
- Noticed: free-model answers sometimes quote JSON field names ("change_pct null"); a prompt rule could stop that but would change the prompt version used for RQ4 (Imran to decide).

## 2026-11-14 (Claude Code, App thread)

**History rewrite: separate AI-use record removed** (R)
- Imran, 14 Nov: Dr Boyle said AI use only needs declaring in the report, not in the repository. The separate AI-use record file was removed from every commit on `main` with `git filter-branch --index-filter` (repo never pushed). Checked: the file is in no commit; old and new history differ only by that file (same messages, authors, dates and all other content). All 16 commit IDs changed; old to new below. Old IDs cited in this worklog, `docs/setup-guide.html` and `docs/contracts/analysis-output.md` were updated to the new IDs.
- References to the record were removed from 32 files (source headers, contracts, READMEs, setup guide); "Written by Claude Code (AI)" header lines were kept. Tests after the change: server 12 of 12, pipeline 29 of 29, Python files compile; firmware changes are comment-only.
- Backup: branch `backup/pre-history-rewrite` kept the old history until Imran asked for it to be deleted (14 Nov); it was deleted, the reflog expired and unreachable objects pruned, so the old history no longer exists anywhere in the repo. The uncommitted AI-use rows from the App and Pipeline threads were saved outside the repo before cleaning the tree.

| Old | New | Commit |
| :--- | :--- | :--- |
| d4a8239 | e1f7816 | Scaffold repo and add bench test sketch (T1 to T4) |
| 5e1e8c5 | 300551e | Add bench setup guide and verified pin labels |
| 4fa4d30 | bd92fac | Add battery datasheet findings to setup guide and worklog |
| d3090aa | 8ae5811 | Embed setup guide diagrams as static SVG |
| 6afe80b | 510c396 | bench_test v0.2: let the IMU settle before measuring |
| 663b796 | 0ee955c | Worklog: T2 pass on pod 1 (SD chip) |
| 9de891e | 635bcd1 | Worklog: T1 pass on all six faces (pod 1) |
| 9731c57 | eebbdaa | bench_test v0.3: add 10-minute T3 command; log full-run results |
| 831bc50 | d69b45c | Worklog: enclosure dimensions from Adafruit board files |
| b94de40 | 5936849 | Add run logger, USB copy, Wi-Fi receiver and decoder; T3 10-min pass |
| 49e36c5 | 489943f | Add upload contract, FastAPI server and React dashboard (App thread) |
| a06d4f8 | a91c110 | Pod data file contract draft v0.1 (binary on the pod approved); pod1 = right, pod2 = left |
| 21d1b2f | 2844186 | Number check: also match numbers inside JSON text fields |
| 7634111 | 448be4e | Redesign dashboard as a dark-first project site with run assistant |
| f156d66 | 552ff15 | Pipeline 0.2.1: readers, quality, sync, segments, cadence and HR metrics, findings |
| 4bbf2bc | d63cc13 | Restyle dashboard with a sporty theme, training feed and run tabs |

## 2026-11-14 (Claude Code, Pipeline thread)

**Stage 5: gait events (pipeline 0.3.0)** (T, R)
- Read Falbriard et al. (2018) *Front. Physiol.* 9:610 in full (PDF from Imran in `Project/papers/`; text and Figures 2 and 4). Claim ledger with page numbers in `docs/analysis-design.md` section 7. Their set-up matches ours closely (dorsum IMU, 500 Hz, ±16 g, ±2000 °/s) but was validated on a level treadmill at 10 to 20 km/h only.
- Implemented (`runpod/gait.py`): functional calibration (Y from a static standing spell before the start marker, pitch axis by PCA, sign from the IMU-X-to-toe convention); mid-swing to mid-swing cycles (pitch rate low-passed at 60% of the stride frequency, 5 s autocorrelation windows); IC = k1, TC = t5 (the paper's speed-robust pair), t1 also kept; contact, stride and swing time per step; plausibility 100 to 450 ms and 0.5 to 1.5 s. No bias correction: the paper's correction coefficients are only drawn in Figure 4, not printed. Filters zero-phase (our choice; not stated in the paper).
- Metrics: contact time per foot (whole, per segment, early, late, late vs early with block-bootstrap CI); stride and swing time; left vs right asymmetry per window, flagged `definition_unsourced`. Findings lead with contact time. Caveats `ct_known_bias` (about −15 ms, Table 3) and `outside_validated_speed`.
- Tests (`tests/test_gait.py`, synthetic pods shaped after the paper's Fig. 2 with known event times and mounting rotations): IC within 5 ms and contact time within 6 ms of the planted values for two mountings; mounting yaw recovered within 2°; stride 714 ms recovered; a 13 min two-pod run with left contact time rising 214 → 234 ms and right 214 → 244 ms gives +4.1% (left) and +6.0% (right) late vs early, CI above zero, and asymmetry growing 2.0 → 3.8%. 34 tests pass. Phone runs unchanged (contact time `not_valid`).
- Not validated on real pod data. First pod run to check: calibration report (`gait.<foot>.calibration`), steps vs expected stride count, contact times in a plausible range, t5 vs t1 behaviour.

## 2026-11-14 (Claude Code, App thread)

**App aligned to the analysis-output contract (pipeline 0.2.x/0.3.0)** (I, S, R)
- Imran's request: `PIPELINE_MODE=runpod`; `max_hr_bytes` about 200 MB; dashboard on the contract shape (metric objects, findings, figures); only `llm_input` to the LLM; RPE and run notes passed to `analyse_run` (contract section 9).
- Server: adapter calls `analyse_run(pod_files, hr_files, run_notes, run_id, label)`; pod position from the header foot or `POD_FEET` (pod1 = R, pod2 = L); contract version checked (v0.1 only); `POST /api/runs` (empty run for phone-only sessions), `PUT /api/runs/{id}/notes` (session type, surface, phone position, speed schedule, notes); RPE or notes saves re-analyse; phone-only runs take `started_at` from the analysis; feed summaries rebuilt on the contract (headline metrics incl. per-foot contact time, late-vs-early changes, top finding, one figure); old-format analyses flagged. Pipeline libraries added to the server env (numpy, pandas, scipy, pyarrow).
- LLM: prompt `explain-v0.3` sends only `llm_input`, asks the model to refine the Pipeline's findings without adding, changing or rounding numbers or adding causes, and not to mention field names (this also settles the earlier "change_pct" wording issue; RQ4 data starts from this version). Number check now matches against `llm_input` only, ignores IDs (e.g. "seg03"), and reports exact, rounded and not found separately. Each explanation stores the Pipeline's findings for comparison.
- Dashboard: findings with confidence; early vs late cards from `*.early/late/late_vs_early.*` with 95% intervals, matched-by and window descriptions; charts from `figures` (contact time per foot grouped) with stops and early/late windows; caveats in plain English (section 6 codes, incl. 0.3.0's `ct_known_bias`, `outside_validated_speed`); Effort tab with run notes (speed-schedule editor) and RPE; Data tab with per-stream quality and all metrics; "New session" on Training; amber marks for rounded numbers.
- Fixture replaced by an invented contract-shaped example (two pods + HR; no real data) for tests.
- Tests: server 17 of 17 (new: llm_input only, rounded vs invented, unknown contract rejected, run notes reach the pipeline, pod feet, 200 MB limit, card summary); pipeline 29 of 29 under the server's Python 3.13 libraries; `tsc` clean, production build ok.
- End to end (RQ5 evidence, local): both phone runs imported through the API as a user would (new session, notes, RPE, export zip upload): 27 Oct zip 65.4 MB uploaded in 0.36 s and processed in 10.9 s; 22 Oct zip 88.6 MB in 2.6 s and 8.3 s. Metrics, findings and `llm_input` identical to the Pipeline thread's example outputs. The LLM request for 27 Oct was checked locally (exactly `llm_input`, about 7,000 characters, no figures, device IDs or wall-clock times); no live LLM call was made with real data (Imran's call).
- Not done: a live explanation on real data; the old sample run (`RUN0999`, pre-contract example) and its explanations are still in the database, flagged as old format.

**Pipeline 0.4.0: foot angles, cross-correlation, across-run table** (T, R)
- Read Falbriard et al. (2020) *Front. Bioeng. Biotechnol.* 8:65 in full (PDF in `Project/papers/`); ledger in `docs/analysis-design.md` section 8. Built their simpler MSDI pitch-angle method (sagittal-plane simplification; their JCA drift correction not built): foot-strike angle and pre-activation angle per foot, caveat `msdi_method` (Table 1: MSDI at IC about +3.7° bias; the authors say MSDI is not suitable for strike classification). Unit test: known 20° sinusoidal pitch with a 3 °/s gyro bias recovered within 0.5°.
- Contact time vs HR lagged cross-correlation (`relationships.py`): per-minute medians in the longest matched steady segment after settle, linear detrend, lags ±5 min, band 1.96/√n_eff with n_eff from lag-1 autocorrelations (background-knowledge approximation, flagged in the code). Needs at least 15 usable minutes; a 2 × 15 min session gives about 13, so it reports `not_computed`. Tests: planted 2 min lag recovered; short segment and missing pods give reasons.
- Across-run table (`python3 -m runpod compare`): one row per analysis JSON with RPE, load and the late-vs-early markers; CSV and Markdown in `data/processed/summary/`. Report figures not built.
- `provenance.processing_s` added (3.6 s for the 27 Oct run on this laptop); run-notes template `analysis/config/run_notes.example.json`.
- 40 tests pass; both phone runs unchanged apart from the new fields.

**Pipeline 0.4.1: asymmetry and HR drift definitions sourced** (R)
- Read in full (PDFs in `Project/papers/`): Siebers et al. 2021, Glassbrook et al. 2018, Takayama and Aoyagi 2025, Ferri Marini et al. 2022; ledger in `docs/analysis-design.md` section 9.
- Asymmetry = Siebers 2021 Eq. 1 symmetry index, exactly the formula already used, so `definition_unsourced` is dropped from `contact_time_asymmetry.*`; no threshold applied (the common 15% comes from a paper not read).
- HR drift: the idea is sourced (HR rising at constant speed, Takayama 2025 p.1); the slope is our measure, so the caveat is now `drift_measure_ours`, whose text also notes drift often starts only after 15 to 20 min (Ferri Marini 2022 p.7).
- Contract change log updated, plus Imran's 14 Nov decision that v0.1 is in force as built. App: add display text for `drift_measure_ours`.
- `llm_input.caveats` now includes the text of metric-level caveats too (before, the LLM saw only their codes), so the drift explanation reaches it.
- Both phone runs rerun: all metric values and findings identical; 27 Oct gains the drift caveat text in `llm_input`; number check clean. 40 tests pass.

**App: Evaluation page and CSV exports (RQ3 to RQ5)** (S, R)
- Imran's request (14 Nov): one place for the report's evaluation numbers, with CSV exports.
- Server (`server/app/routes/evaluation.py`): `GET /api/eval/tables/{name}` and `{name}.csv` for `rq3_runs` (session load next to the late-vs-early changes, same columns as the Pipeline's `python -m runpod compare`, checked by a test), `rq4_models` (explanation calls by answering model and prompt version: numbers found, rounded, not found, answers with every number found, median latency, cost, mean rating), `rq4_explanations` (one row per call, failures included), `rq5_uploads` (every upload attempt, rejected ones included), `rq5_runs` (processing time, upload to result, lowest samples kept across streams). Values copied from stored analyses and logs; only counts, sums and medians are computed.
- Fix: re-analysing a run (new RPE or notes, newer pipeline) overwrote "upload to result" with the hours since the original upload (10,544 s seen after reprocessing). It now keeps the first result after the last upload. Stored values restored from the analyses' timestamps: 27 Oct 10.9 s, 22 Oct 8.4 s (matching the 14 Nov import).
- Dashboard: Evaluation page (nav and footer) with the CSV downloads, an RQ3 scatter of session load against a chosen change (opens on one that has data), RQ3 table, RQ4 totals and per-model table, RQ5 per-run table. Display text for Pipeline 0.4.x caveats `drift_measure_ours` and `msdi_method`; `outside_validated_speed` text now includes the foot-angle range.
- Both phone runs re-analysed with Pipeline 0.4.1 through the server. Current RQ3 rows: 27 Oct load 246 AU, HR +0.4 bpm, drift 0.24 bpm/min, cadence +0.8%, matched by speed; 22 Oct no RPE so no load, cadence +0.7%, matched by cadence. Contact time empty on both (phone, not pods).
- RQ4 so far: 5 calls, 1 failed; 96 numbers checked, 0 rounded, 0 not found. Four were on the old sample run (prompts v0.1, v0.2); one on the real 27 Oct run (explain-v0.3, liquid/lfm-3-1.7b:free, 29 of 29 numbers found, 13.5 s).
- Tests: server 20 of 20 (new: tables and CSV, RQ3 columns equal the Pipeline's, re-analysis keeps upload to result); `tsc` clean; checked in the browser in dark and light, desktop and phone width.

## 2026-11-15 (Claude Code, Firmware thread)

- pod_logger v0.1 uploaded to pod 1 (breadboard, USB). `status`: imu=1, sd=1, 4.075 V, clock unset, no Wi-Fi config (no `secrets.h`, so pod ID is the default `pod`).
- `mkdummy 20`: 20,971,520 bytes written in 23,937 ms, about 876 KB/s (T2 was 854 KB/s).
- Desk run RUN0002 (Imran): about 114 s, 3 lifts and drops of about 10 cm at start and end, hand-held circles in between. 911,216 bytes = header + 56,947 whole records. RUN0001 (34 s) was a trial.
- **USB copy fault found (T7):** first copy failed for TEST0020 (20 MB) and RUN0002, both "transfer stalled", 3,578 bytes short each; RUN0001 copied (393 KB/s). Diagnostic fetch (no ack): RUN0002 then arrived whole (CRC 1017f86e matched); TEST0020 arrived 5,426 bytes short with the CRC line intact, and the known test pattern showed two gaps at offsets 2,267,111 and 2,316,750. So the pod silently drops bytes mid-stream. Likely cause (from esp32 core 3.3.12 `HWCDC.cpp`, read 15 Nov): when the USB link is briefly seen as not connected, `HWCDC::write()` switches to a "FIFO replacement" policy that discards queued bytes yet still returns the full length, so the firmware cannot see the loss. The CRC check refused every damaged copy; nothing wrong was marked synced.
- RUN0002 copied on retry: 911,216 bytes in 2.2 s (400 KB/s), CRC 1017f86e, marked synced. Saved to `data/raw/pods/pod/`.
- Fix planned: block transfer (pod sends fixed blocks each with its own CRC; the laptop re-requests a bad block), so a drop costs one block, not the whole file. T7 to be re-run after the fix.
- `tools/pod_usb_copy.py` and `tools/pod_receiver.py` now carry uv inline dependency headers; run with `uv run` (Imran, 15 Nov).
- RUN0002 decoded (`uv run --with-requirements requirements.txt python -m runpod.decode`, from `analysis/`): 56,947 samples, 113.89 s, 500.0 Hz, intervals 1.998 to 2.002 ms, 0 gaps, 100% kept. No axis reached the ±16 g or ±2000 dps limit (largest |a| 80.4 m/s², 8.2 g; largest axis gyro 3.98 rad/s). Still at start (first 2 s): |a| 10.026 m/s² mean, SD 0.027; gyro SD 0.0063 rad/s. The ~2% excess over 9.81 is uncalibrated accelerometer offset/scale.
- Desk "jumps": the start set shows three lift-and-set-down shapes at about 7.3, 8.6 and 9.1 s, but only one sharp impact (62.5 m/s² at 9.09 s); the other landings peaked near 20 m/s². Two clusters at the end (about 97.9 to 99.9 s and 105.4 to 108.8 s, peaks 27 to 80 m/s²) with a still gap between. A hand knock during the circles reached 77.8 m/s² (40.2 s). For the Pipeline's jump detection: peak height alone is not reliable on desk data; the lift (|a| dropping towards 0) and stillness before and after are better cues. Real foot jumps are expected to be larger and more regular; to check on the first worn test.
- **Fix written: pod_logger v0.1.1 and block copy.** New pod command `blk NAME OFFSET LEN` replies `BLK NAME OFFSET N CRC` and N raw bytes (blocks up to 8 KB). `tools/pod_usb_copy.py` now fetches files block by block, checks each block's CRC-32, drains the line and re-requests a damaged block (up to 10 tries), and reports the number of retries. The pod chains the block CRCs into a whole-file CRC as blocks arrive in order, so `ack` still checks the laptop's whole-file CRC without re-reading the SD chip. `get` is kept for older scripts. Compiles: 1,081,316 B (34% of the Huge APP partition). The script refuses to run against v0.1 firmware. Uploaded to pod 1 later on 15 Nov (see T7 below).
- Block copy tested off-board against a simulated pod on a pseudo-terminal that silently cut 1 to 300 bytes from 5% of blocks: 3.1 MB file, 12 and then 25 injected drops, all recovered by block retries, output byte-identical to the source, whole-file CRC accepted on `ack`. Block read timeout set to 1 s (an 8 KB block takes about 20 ms on the real pod).
- **T7 re-run on pod 1 with v0.1.1 (pass):** 20 MB `TEST0020.BIN` copied 3 times: 72.5 s (282 KB/s, 1 block retry), 78.0 s (263 KB/s, 2 retries), 77.7 s (264 KB/s, 2 retries). Every copy CRC 5254a49f; the third was acknowledged and the pod's whole-file CRC matched (marked synced). The saved file matches the known test pattern byte for byte. So drops still happen (5 in 7,680 blocks, about 1 per 13 MB), some cutting a block short and some losing the block header, and every one was recovered. Throughput is about two thirds of the old single-stream copy (about 400 KB/s) because each block waits for a request; a 1-hour run (28.8 MB) would take about 1 min 45 s. Pass criterion (20 MB under 10 min, CRC match, 3 repeats) met.

**App: server and upload contract matched to pod_logger v0.2** (I, S) (15 Nov)
- From the Firmware thread's update: automatic sync at wake and after each run (`RUN` files only), optional headers `X-Pod-Fw`, `X-Pod-Rssi`, `X-Pod-Vbat` sent, timeouts Wi-Fi 8 s, NTP 3 s, HTTP 30 s, `pod_id` from the board (pod1 right, pod2 left), button can cut a sync short.
- Already handled by the server: the three headers (stored per upload), v3 headers, pod feet, `RUN`-only processing, duplicates on re-send.
- Fixed: a cut-short upload (pod closes the connection) was logged as a 500 "server error" with a stack trace, which would have counted as a server fault in RQ5. It is now `incomplete` (422) with the byte count; a short body with the connection open is also `incomplete`, a CRC mismatch stays `rejected`. Summary and System page count incomplete apart from rejected; the success rate still counts every attempt (the server cannot tell a button press from a dropped link; the pod's `SYNCLOG.CSV` can).
- Checked: new test (short body, headers stored, re-send saved), 21 of 21 server tests; a real dropped connection simulated with a raw socket against a throwaway server (3,000 of 100,000 bytes, logged `incomplete`, no traceback); `tsc` clean.
- `docs/contracts/upload.md` v0.2 (draft): open question 1 closed; open question 5 added: the 30 s HTTP timeout is per socket operation in the esp32 core as I read it, so 19 to 45 MB files should not time out, but the Firmware thread should confirm with T7 at full size.
- For Imran: each pod's `secrets.h` needs its own `POD_API_KEY` (matching `POD_KEYS` in `server/.env`) and `RECEIVER_URL=http://<laptop IP>:8080`.
