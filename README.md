# running-pod: Load-Aware Run Coach

Code and documentation for a term project in DESE71003 Sensing and Internet of Things (MSc Cleantech Innovation, Imperial College London, 2026-27).

Two foot-mounted IMU pods (left and right) record running gait at 500 Hz. Their data is combined with run heart rate, overnight recovery (resting heart rate, HRV, sleep), weather and air quality, and a post-session effort rating, to measure within-run fatigue and form and to recommend the next session with reasons.

**Status (8 Nov 2026):** pod 1 passes bench tests T1 to T4 and 60 s of 500 Hz logging with no lost samples. Run logger, USB copy and Wi-Fi upload written and tested off-board; not yet run on the pod. See `docs/worklog.md`.

## Repository layout

| Folder | Contents |
| :--- | :--- |
| `firmware/` | Pod firmware (Arduino C++, ESP32-C6). `bench_test/` (tests T1 to T4), `pod_logger/` (run logger with USB copy and Wi-Fi upload) |
| `analysis/` | Python. `runpod/decode.py` turns a run file into a table; alignment, gait events, readiness and coach rules to follow |
| `server/` | FastAPI API and MongoDB (local, Docker): pod uploads, runs, RPE, LLM explanations, evaluation log. See `server/README.md` |
| `dashboard/` | React + Vite + TypeScript dashboard: runs, metrics, charts, RPE, explanations |
| `cloud/` | Online hosting notes (option A or B; not started) |
| `docs/` | Wiring, test plan, decisions, worklog, AI-use record; `contracts/` (pod data file, upload, analysis output) |
| `data/` | Local data only; git-ignored except its README |
| `tools/` | `build.sh` (compile/upload), `pod_usb_copy.py` (copy runs by cable), `pod_receiver.py` (receive runs over Wi-Fi) |

## Hardware (per pod)

- Adafruit ESP32-C6 Feather (ADA5933), with MAX17048 battery fuel gauge
- Adafruit LSM6DSOX 6-DoF IMU (ADA4438), ±16 g, ±2000 dps, on STEMMA QT
- Adafruit SPI Flash SD Card, XTSD 2 GB (ADA6038), on SPI
- 500 mAh LiPo (Pimoroni BAT0003)

Wiring: `docs/wiring.md`.

## Build and upload the bench test

Versions are pinned in `firmware/bench_test/sketch.yaml`: esp32 core **3.3.12**, Adafruit LSM6DS 4.7.4, Adafruit MAX1704X 1.0.3 (plus their dependencies Adafruit BusIO 1.17.4 and Adafruit Unified Sensor 1.1.15).

### Option 1: Arduino IDE

1. Boards Manager: install **esp32 by Espressif Systems, version 3.3.12** (Boards Manager URL `https://espressif.github.io/arduino-esp32/package_esp32_index.json`). Note: this replaces any older esp32 core in the IDE.
2. Library Manager: install **Adafruit LSM6DS** and **Adafruit MAX1704X** (accept the dependencies).
3. Open `firmware/bench_test/bench_test.ino`.
4. Tools menu: Board **Adafruit Feather ESP32-C6**; **USB CDC On Boot: Enabled** (without this the Serial Monitor stays blank); Port: the board's USB serial port.
5. Upload. If it cannot connect: hold **BOOT**, press and release **RESET**, release **BOOT**, then upload again; press **RESET** afterwards to run the sketch.
6. Serial Monitor at **115200** baud. Type `h` for the menu, then `1`, `2`, `4`, `3` (or `a` for all).

### Option 2: command line (arduino-cli)

```bash
tools/build.sh compile feather_c6
tools/build.sh ports
tools/build.sh upload feather_c6 /dev/cu.usbmodemXXXX
tools/build.sh monitor /dev/cu.usbmodemXXXX
```

For the Arduino Nano Every (wiring checks only) use profile `nano_every`.

## Recording a run (pod_logger)

1. Copy `firmware/secrets.h.example` to `firmware/pod_logger/secrets.h` and fill it in (Wi-Fi, pod ID, key, receiver URL). Optional: without it, everything except Wi-Fi sync works.
2. Upload `firmware/pod_logger/pod_logger.ino` with the same IDE settings as the bench test **plus Tools > Partition Scheme > "Huge APP (3MB No OTA/1MB SPIFFS)"**.
3. On the pod: **short press Boot** to start a run (LED blinks every 0.5 s), short press again to stop. Idle: one blink every 2 s. Fault or low battery: three quick flashes.
4. Do 3 sync jumps after standing still for a few seconds, at the start and at the end.

Files are `/RUNS/RUNnnnn.BIN` on the SD chip, plus `/RUNS/RUNLOG.CSV` (one line per run: samples, missed, battery, stop reason).

### Getting runs onto the laptop

By cable (close the Serial Monitor first):

```bash
python3 tools/pod_usb_copy.py
```

By Wi-Fi (laptop and pod on the same network). Start the receiver, then hold the pod's Boot button for 3 s:

```bash
RUNPOD_KEY='same as POD_API_KEY in secrets.h' python3 tools/pod_receiver.py
```

Both save to `data/raw/pods/<pod id>/` and mark a file synced on the pod only after the CRC-32 checksum matches. Nothing is deleted on the pod unless you send `delete-synced YES`.

### Decoding a run

```bash
cd analysis
python3 -m runpod.decode ../data/raw/pods/pod1-left/RUN0001.BIN --parquet run1.parquet
```

Prints the header and a summary (samples, duration, rate, gaps, percentage kept). Python needs numpy, pandas and pyserial (pyarrow for Parquet).

## Data and privacy

Raw sensor files and personal health data are not committed (`.gitignore`). Secrets (Wi-Fi, API keys) go in an untracked `secrets.h` copied from `firmware/secrets.h.example`.

## AI use

Parts of this repository were written with Claude Code. AI use is declared in the project report.

## Licence

TBC.
