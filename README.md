# running-pod: Load-Aware Run Coach

Code and documentation for a term project in DESE71003 Sensing and Internet of Things (MSc Cleantech Innovation, Imperial College London, 2026-27).

Three phones record each run. Two iPhone 16 Pro strapped to the feet in running armbands (laced in under the laces) record foot motion with Sensor Logger at about 100 Hz; an iPhone 13 in the thigh pocket records heart rate from a COROS strap (about 1 Hz). Three jumps at the start and end of each run align the three phones. With a post-session effort rating, the system measures within-run fatigue (contact time, left vs right asymmetry, heart-rate drift), explains the results in plain language with every number checked, and recommends the next session. Scope v0.5 (25 Nov): record, process, explain, recommend.

The ESP32-C6 foot pods this repo started with (firmware in `firmware/`) are **future work**: pod 1 passed bench tests, but the pods could not be soldered in time (19 Nov), so the phones became the sensors on 23 Nov.

| RQ | Question |
| :--- | :--- |
| RQ1 | Can phones strapped to the feet (about 100 Hz) measure cadence and ground contact time well enough for within-run analysis? (No independent contact-time reference; relies on the method's published validation.) |
| RQ2 | Within a run, do contact time and left vs right asymmetry rise towards the end, and do they move with heart-rate drift? |
| RQ3 | Do the objective fatigue markers agree with how hard the runner rated the session (RPE × minutes)? |
| RQ4 | Can an LLM explain the computed metrics accurately and usefully? |
| RQ5 | Does the system collect, transfer and store the data reliably? |

**Status (25 Nov 2026):**

- **Pipeline** (`analysis/`, version 0.6.1, commit `eb4a558`, 54 tests): reads foot-phone exports as pods; gait events, contact time, asymmetry, foot angles, HR drift, contact time vs HR cross-correlation; handles set-up time, stops and slipping phones. All six runs (22 and 27 Oct thigh phone; 22 Nov Test, Foot and Shin; 24 Nov) re-run at that version.
- **Server and dashboard:** local API, storage, the Pipeline call, LLM explanations with a number check, and an evaluation page with CSV exports. **Not yet updated for foot phones:** every Sensor Logger export is passed to the Pipeline as a heart-rate file, so foot-phone runs get no gait results through the dashboard yet; no November run imported. Next-session recommendation (Pipeline flags plus LLM) not built yet.
- **Pods and firmware:** future work (`docs/report-notes/firmware.md`).

Day-by-day detail in `docs/worklog.md`, decisions in `docs/decisions.md`, report notes per part in `docs/report-notes/`.

## How it fits together

```
foot phones x2 + HR phone (Sensor Logger exports) --zip upload on the dashboard-->  server (FastAPI, MongoDB, files on disk)
server  --analyse_run()-->  Pipeline (analysis/runpod)  -->  one analysis JSON per run
dashboard (React)  <--/api-->  server  --llm_input only-->  OpenRouter (free model)
pods (future work: 500 Hz IMU, SD)  --HTTP PUT + CRC-32-->  server
```

Each link has a written contract in `docs/contracts/`: `analysis-output.md` (Pipeline to server, dashboard and LLM; in force), `pod-data-file.md` and `upload.md` (pods; future work).

## Repository layout

| Folder | Contents |
| :--- | :--- |
| `firmware/` | Pod firmware, future work (Arduino C++, ESP32-C6). `bench_test/` (tests T1 to T4), `pod_logger/` (run logger with USB copy and Wi-Fi upload) |
| `analysis/` | The Pipeline (Python): readers, quality checks, sync, segments, gait events, metrics, findings and the LLM input. See `analysis/README.md` |
| `server/` | FastAPI API and MongoDB (local, Docker): pod uploads, runs, RPE, LLM explanations, evaluation log. See `server/README.md` |
| `dashboard/` | React + Vite + TypeScript site: overview, training feed, run pages (findings, charts, Ask, effort, data), evaluation (RQ3 to RQ5 with CSV exports), system log |
| `cloud/` | Online hosting notes (option A or B; not started; only if time allows) |
| `docs/` | Wiring, test plan, analysis design, decisions, worklog; `contracts/` (pod data file, upload, analysis output) |
| `data/` | Local data only; git-ignored except its README |
| `tools/` | `build.sh` (compile/upload), `pod_usb_copy.py` (copy runs by cable), `pod_receiver.py` (receive runs over Wi-Fi) |

## Run the system locally

Tested on macOS with Docker (OrbStack), [uv](https://docs.astral.sh/uv/) 0.8, Python 3.11 or later and Node 22. Everything runs on one laptop; nothing is hosted online.

1. **Database** (MongoDB 7, bound to 127.0.0.1 only):

   ```bash
   cd server && docker compose up -d
   ```

2. **Settings:** copy `server/.env.example` to `server/.env`. Set `POD_KEYS` (one key per pod, the same as `POD_API_KEY` in each pod's `secrets.h`). For explanations, add an `OPENROUTER_API_KEY`; without one, everything else works and questions on the Ask tab return a "not configured" message. `server/.env` is git-ignored.

3. **API server** (installs its Python dependencies, including the Pipeline's, on first run):

   ```bash
   cd server && uv sync && uv run uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
   ```

   Health check `http://localhost:8080/`, all endpoints `http://localhost:8080/docs`.

4. **Dashboard** (in a second terminal):

   ```bash
   cd dashboard && npm install && npm run dev
   ```

   Open `http://localhost:5173`. Vite forwards `/api` to the server on port 8080.

**Adding a run by hand** (phone-only session): Training, then New session; on the run's Effort tab enter the run notes (session type, surface, treadmill speed schedule) and RPE; on the Data tab upload the Sensor Logger export zip (up to 200 MB). The Pipeline runs in the background and the run page fills in when it finishes, usually within about 10 s.

> Foot-phone exports are not yet passed to the Pipeline as feet by the server (status above); until the App is updated, analyse them with the Pipeline directly.

**Pod runs** (future work) arrive by themselves: with `RECEIVER_URL` in the pod's `secrets.h` set to `http://<laptop IP>:8080`, holding the pod's Boot button for 3 s uploads its new runs. Files from both pods starting within 10 min of each other are grouped into one run. Details in `server/README.md` and `docs/contracts/upload.md`.

## Reproduce the analysis without the server

The Pipeline also runs on its own, from a Sensor Logger export (folder or zip) or a run folder:

```bash
cd analysis
python3 -m pip install -r requirements.txt
python3 -m runpod run "<export folder or .zip>" --rpe 6 --notes my_run_notes.json
python3 -m runpod compare        # one row per analysed run (RQ3 table)
```

Copy the run notes from the template `config/run_notes.example.json` (session type, surface, treadmill speed schedule); without notes, the Pipeline splits the run at stops and compares early and late by cadence.

Outputs go to `data/processed/` (git-ignored): `runs/<run_id>/<run_id>.analysis.json` and `summary/runs_summary.csv`. Every threshold is in `analysis/config/pipeline.toml`, and its SHA-256 is written into each output, so a result can be traced to the exact settings. The evaluation tables used in the report download from the dashboard's Evaluation page (`/api/eval/tables/<name>.csv`).

## Tests

| Part | Command | Needs |
| :--- | :--- | :--- |
| Pipeline | `cd analysis && python3 -m pytest tests -q` | Nothing; tests on the real phone runs run only if `RUNPOD_RAW` points to the raw exports |
| Server | `cd server && uv run pytest` | MongoDB running (uses a throwaway `runpod_test` database) |
| Dashboard | `cd dashboard && npm run typecheck` | Nothing |
| Firmware | Bench tests T1 to T4 on the board, below | A pod |

The server tests use `server/fixtures/example-analysis.json`, an invented example in the contract's shape, so they never need real data.

## Hardware (per pod, future work)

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

## Recording a run with a pod (pod_logger, future work)

1. Optional, for Wi-Fi: copy `firmware/secrets.h.example` to `firmware/pod_logger/secrets.h` and fill it in (one or two networks, upload key, receiver URL). Without it everything except Wi-Fi works.
2. Upload `firmware/pod_logger/pod_logger.ino` with the same IDE settings as the bench test **plus Tools > Partition Scheme > "Huge APP (3MB No OTA/1MB SPIFFS)"**.
3. Once per board, in the Serial Monitor: `setid pod1` (right foot) or `setid pod2` (left foot). Stored on the board, so it survives firmware updates.
4. On the pod (v0.2):
   - **Short press Boot:** start a run, short press again to stop.
   - **Hold Boot 3 s:** deep sleep (a run in progress is stopped and saved first). **Reset** wakes the pod.
   - At wake and after each run the pod tries Wi-Fi for up to 8 s (clock by NTP, upload of unsynced runs). No network is normal. A short press during the attempt cancels it and starts a run at once.
5. Do 3 sync jumps after standing still for a few seconds, at the start and at the end.

| NeoPixel | Meaning | Red LED |
| :--- | :--- | :--- |
| Green blink every 2 s (amber if battery below 3.6 V) | Idle | Short blink every 2 s |
| Red | Recording | Blink every 0.5 s |
| Blue | Wi-Fi (clock, upload) | On/off every 0.25 s |
| Amber, 3 quick flashes | Fault (IMU or SD missing, battery too low to start) | 3 quick flashes |
| White flash, then off | Going to sleep | Off |

Files on the SD chip: `/RUNS/RUNnnnn.BIN` (format v3: header, samples, footer with counters and CRC), `RUNLOG.CSV` (one line per run), `SYNCLOG.CSV` (one line per transfer or Wi-Fi attempt), `BATTLOG.CSV` (battery once a minute during runs). Specification: `docs/contracts/pod-data-file.md`.

### Getting runs onto the laptop

By cable (close the Serial Monitor first):

```bash
uv run tools/pod_usb_copy.py          # add --logs to also copy RUNLOG, SYNCLOG and BATTLOG (v0.2.1+)
```

By Wi-Fi (laptop and pod on the same network): start the receiver (or the App server, `server/README.md`), then wake the pod with Reset or finish a run; for testing, type `wifi` in the Serial Monitor.

```bash
RUNPOD_KEY='same as POD_API_KEY in secrets.h' uv run tools/pod_receiver.py
```

Both save to `data/raw/pods/<pod id>/` and mark a file synced on the pod only after the CRC-32 checksum matches. The USB copy works in 8 KB blocks, each CRC-checked and re-requested if damaged, because the ESP32-C6's USB serial driver can silently drop bytes (needs pod_logger v0.1.1 or later). Nothing is deleted on the pod unless you send `delete-synced YES`.

### Decoding a run

```bash
cd analysis
uv run --with-requirements requirements.txt python -m runpod.decode ../data/raw/pods/pod1/RUN0001.BIN
```

Prints the header, footer and a summary (samples, duration, rate, gaps, percentage kept), and writes the samples table (Parquet; `--csv` for CSV) and a metadata JSON to `data/interim/pods/<pod id>/` (contract sections 6 and 7). Reads format v1, v2 and v3.

## Data and privacy

Raw sensor files and personal health data are not committed (`.gitignore`). Secrets (Wi-Fi, API keys) go in an untracked `secrets.h` copied from `firmware/secrets.h.example`, and server keys in the untracked `server/.env`.

- **What leaves the laptop:** only the `llm_input` block of an analysis, when someone presses a question on the Ask tab. It holds the Pipeline's findings, the metrics behind them and the caveats: no raw samples, time series, device IDs or times beyond the date. It goes to OpenRouter and the free model's host, which may log it.
- **Published data:** none yet. Planned (Imran, 25 Nov): the raw run exports are published with the code, with identifiers (device IDs and names) stripped first; how and where (Git LFS or a GitHub Release) will be listed in `docs/worklog.md` and `data/README.md`.

## AI use

Parts of this repository were written with Claude Code. AI use is declared in the project report.

## Licence

TBC.
