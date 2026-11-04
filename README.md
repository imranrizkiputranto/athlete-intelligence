# running-pod: Load-Aware Run Coach

Code and documentation for a term project in DESE71003 Sensing and Internet of Things (MSc Cleantech Innovation, Imperial College London, 2026-27).

Two foot-mounted IMU pods (left and right) record running gait at 500 Hz. Their data is combined with run heart rate, overnight recovery (resting heart rate, HRV, sleep), weather and air quality, and a post-session effort rating, to measure within-run fatigue and form and to recommend the next session with reasons.

**Status (4 Nov 2026):** bench test firmware written and compiled; hardware tests not yet run. See `docs/worklog.md`.

## Repository layout

| Folder | Contents |
| :--- | :--- |
| `firmware/` | Pod firmware (Arduino C++, ESP32-C6). `bench_test/` is the first sketch (tests T1 to T4) |
| `analysis/` | Python: decoding, alignment, gait events and metrics, readiness, coach rules (not started) |
| `cloud/` | Upload API and storage (not started; provider not decided) |
| `docs/` | Wiring, test plan, decisions, worklog, AI-use record |
| `data/` | Local data only; git-ignored except its README |
| `tools/` | Build, upload and serial helper scripts |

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

## Data and privacy

Raw sensor files and personal health data are not committed (`.gitignore`). Secrets (Wi-Fi, API keys) go in an untracked `secrets.h` copied from `firmware/secrets.h.example`.

## AI use

Parts of this repository were written with Claude Code; see `docs/ai-use.md`.

## Licence

TBC.
