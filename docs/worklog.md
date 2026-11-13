# Worklog

Dated record of what was built, decided and measured in this repo. Newest entry at the bottom. Rubric tags: T = technical set-up and DSP, I = integration, S = solution, R = reporting.

## 2026-11-04 (Claude Code)

**Built**
- Repo scaffold (D1), git initialised locally on `main`, no remote, nothing pushed.
- `firmware/bench_test`: one sketch with a serial menu for T1 (IMU), T2 (SD), T3 (500 Hz logging with dropped-sample count), T4 (battery). All pins in one CONFIG block. Compiles for both boards (below). Not yet run on hardware.
- `docs/wiring.md`, `docs/test-plan.md` (T1 to T7 with pass criteria), `docs/decisions.md` (D1 to D7), `docs/ai-use.md`, `tools/build.sh`.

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

- `docs/setup-guide.html`: diagrams and the Stage 1 and Stage 2 wire tables were drawn by JavaScript, so they were missing in viewers that block scripts in local files (Imran saw a page without diagrams). Rendered them once in a browser and embedded the result as static SVG and HTML; the page now has no script. Diagram content unchanged; the generator remains in git history (commit 4fa4d30).

**T1, pod 1, first run** (7 Nov, Imran; firmware `bench_test v0.1`, commit d3090aa) (T, I)
- Set-up: IMU on the STEMMA QT cable (option A); board flat; USB power. This also shows the IDE upgrade and upload worked (Stage 0 effectively passed).
- I2C scan: 0x36 (Feather MAX17048, expected), 0x6A (IMU), 0x7E (unexplained; check by scanning with the IMU unplugged).
- WHO_AM_I = 0x6C (LSM6DSOX, correct).
- First sample after configuration: az 29.96 m/s², gyro about 0.37 rad/s (likely settling right after reset and reconfiguration; cause not confirmed from the datasheet). Steady samples: ax ≈ 0.09, ay ≈ -0.47, az ≈ 10.00 m/s²; gyro within ±0.007 rad/s; 21.7 °C.
- Reported: mean magnitude 10.410 m/s², T1 FAIL. The fail is a test-sketch flaw: the transient sample is included in the 50-sample mean. Estimated from the printed lines without it: about 10.0 m/s² (pass); only every 5th sample is printed, so the unprinted ones are not visible.
- Steady magnitude about 10.0 vs 9.81: +2%, inside the ±0.5 m/s² criterion; accelerometer offset and sensitivity calibration to consider before the gait analysis.
- Fix (firmware `bench_test v0.2`): after configuring the IMU, wait `IMU_SETTLE_MS` = 200 ms and discard `IMU_DISCARD_READINGS` = 10 readings before any test uses data (T1, and T3 when it configures the IMU itself). Working values, not datasheet figures. Compiles with no warnings against Imran's IDE install (esp32 3.3.12, libraries as pinned): Feather 377,156 B flash, 54,348 B RAM; Nano Every 28,888 B, 1,370 B. Next: re-upload, rerun T1 on all 6 faces.

**T2, pod 1** (7 Nov, Imran; firmware `bench_test v0.2`, commit 6afe80b) (T, I)
- Set-up: SD breakout on the breadboard, wired directly (3V to VIN, GND to GND, SCK, MO to MOSI, MI to MISO, IO7 to CS); SPI at 10 MHz (`SD_SPI_HZ`).
- Result: mounted; card type SD; size 1844 MB; 4 KB pattern read back with 0 mismatches; write speed 854.1 KB/s over 1 MB in 512-byte blocks; longest single block write 6.57 ms. **T2 PASS.**
- Meaning: the six Feather header joints used by the SD wiring (3V, GND, SCK, MO, MI, IO7) work, and IO7 works as chip select on the bench (decision D3: bench part confirmed; datasheet strapping table still unread).
- Headroom: logging needs about 8 KB/s (16-byte records at 500 Hz), so about 100x margin. A 6.57 ms stall is about 3 samples at 500 Hz against a 2048-record (4.1 s) ring buffer. T3 writes 4 KB blocks, whose worst-case stalls may be longer; T3 measures them.

**T1 rerun, pod 1, six faces** (7 to 8 Nov, Imran; firmware `bench_test v0.2`, commit 6afe80b; IMU on STEMMA QT cable) (T)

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

**T4, pod 1** (8 Nov, Imran; firmware `bench_test v0.2`, commit 6afe80b) (I)
- Set-up: 500 mAh LiPo connected after the dry-fit and polarity check; USB connected (needed for the Serial Monitor), so the readings may include charging.
- Result: MAX17048 found, IC version register 0x12. Readings: 0.000 V 0.0 % (first read), then 3.991, 3.994, 3.994, 3.995 V at 76.0 %. Sketch plausibility check PASS.
- The first 0.000 V reading most likely came before the gauge had its first measurement ready (not confirmed from the datasheet); the sketch should wait or discard the first reading, as for the IMU.
- Multimeter comparison (USB unplugged, pass within 0.05 V): pending.

**Full run `a`: T1, T2, T4, T3, pod 1** (8 Nov, Imran; firmware `bench_test v0.2`, commit 6afe80b; IMU on STEMMA QT, SD wired as T2, battery connected, USB connected) (T, I)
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

**T3 10-minute run, pod 1** (8 Nov, Imran; firmware `bench_test v0.3`, commit 9731c57, command `l`; IMU on STEMMA QT, SD wired; battery unplugged, USB power; Serial Monitor at 9600, which does not matter on the C6's USB serial) (T, I)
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
