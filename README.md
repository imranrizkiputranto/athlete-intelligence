# Athlete Intelligence

Code, data and documentation for a term project in DESE71003 Sensing and Internet of Things (MSc Cleantech Innovation, Imperial College London, 2026-27): measuring and explaining changes in gait and heart rate during runs with foot-mounted phones. The code and the Railway services keep the project's earlier working name, `running-pod` (Python package `runpod`).

- **Static copy of the dashboard (read only, no server needed):** https://athlete-intelligence-two.vercel.app/ (see [`docs/static-hosting.md`](docs/static-hosting.md))
- **Hosted dashboard (read only):** https://dashboard-production-ff5eb66a.up.railway.app
- **Video (how the app works):** https://www.youtube.com/watch?v=2F2sycCKh9k
- **Raw data:** [shared Google Drive folder](https://drive.google.com/drive/folders/1ar2kXurITdTQlTCLrYQcF5yQ5inHVIyH?usp=sharing), one zip per run plus the analysis outputs and checksums (see [Data](#data))

Three phones record each run. Two iPhone 16 Pro, laced into running armbands on the feet, record foot motion with Sensor Logger at about 100 Hz; an iPhone 13 in the thigh pocket records heart rate from a COROS strap (about 1 Hz) and its own motion. Three jumps at the start and end of each run align the three clocks. Each phone streams its data to the server in 1 s batches over mobile data; the server rebuilds each recording, runs the analysis pipeline, and writes a plain-language overview of the run with an LLM, with every number checked against the analysis. With the runner's effort rating (RPE), the system measures within-run fatigue (ground contact time, left vs right asymmetry, heart-rate drift) and recommends the next session from yes/no flags that the pipeline decides.

The ESP32-C6 foot pods this repository started with (firmware in `firmware/`) are **future work**: pod 1 passed bench tests, but the pods could not be built in time, so the phones became the sensors on 23 Nov 2026.

| RQ | Question |
| :--- | :--- |
| RQ1 | Can phones strapped to the feet (about 100 Hz) measure cadence and ground contact time well enough for within-run analysis? (No independent contact-time reference; relies on the method's published validation.) |
| RQ2 | Within a run, do contact time and left vs right asymmetry rise towards the end, and do they move with heart-rate drift? |
| RQ3 | Do the objective fatigue markers agree with how hard the runner rated the session (RPE × minutes)? |
| RQ4 | Can an LLM explain the computed metrics accurately and usefully? |
| RQ5 | Does the system collect, transfer and store the data reliably? |

**Status at submission (9 Dec 2026):**

- **Pipeline** (`analysis/`): `runpod` 0.8.0, commit `971b278`, config SHA-256 starting `b2f7c2d20831`, 65 tests. Gait events, contact time, asymmetry, foot angles, heart-rate drift, contact time vs heart rate, and seven recommendation flags; handles set-up time, stops and phones that slip. Every output in `data/processed/` is at this version, including the 29 Nov run from its local recordings; the hosted 29 Nov analysis was made at 0.7.1.
- **Server and dashboard** (`server/`, `dashboard/`, hosted on Railway): streaming ingest from the phones, storage, automatic analysis and run overview (prompt `overview-v0.3`, free models via OpenRouter), evaluation tables with CSV exports. The hosted site is a read-only view for marking, with no login by design.
- **Runs analysed:** 22 and 27 Oct (thigh phone only); 22 Nov Test, Foot and Shin runs; 24 Nov steady run; 29 Nov tempo run (streamed, and re-run from the phones' local recordings: identical results). The 28 Nov walks tested streaming only.
- **Pods and firmware:** future work.

Day-by-day detail in `docs/worklog.md`, decisions in `docs/decisions.md`, report notes per part in `docs/report-notes/`, and the analysis methods in `docs/pipeline-methods.html` and `docs/pipeline-explainer.html`.

## How it fits together

```
foot phones x2 + HR phone (Sensor Logger HTTP Push, 1 s batches, HTTPS)  -->  server /ingest (FastAPI, MongoDB, Railway)
  or Sensor Logger export zips uploaded on the dashboard                 -->  server
server  --analyse_run()-->  Pipeline (analysis/runpod)  -->  one analysis JSON per run
server  --llm_input only-->  OpenRouter (free model)  -->  run overview, numbers checked
dashboard (React)  <--/api-->  server
pods (future work: 500 Hz IMU, SD)  --HTTP PUT + CRC-32-->  server
```

Each link has a written contract in `docs/contracts/`: `analysis-output.md` (Pipeline to server, dashboard and LLM; in force), `pod-data-file.md` and `upload.md` (pods; future work). Streaming ingest is described in `server/README.md` and hosting in `cloud/README.md`.

## Repository layout

| Folder | Contents |
| :--- | :--- |
| `analysis/` | The Pipeline (Python): readers, quality checks, sync, segments, gait events, metrics, findings, flags and the LLM input. See `analysis/README.md` |
| `server/` | FastAPI API and MongoDB: streaming ingest, export uploads, runs, RPE, run overviews, evaluation log. See `server/README.md` |
| `dashboard/` | React + Vite + TypeScript site: overview, training feed, run pages (overview, charts, effort, data), evaluation (RQ3 to RQ5 with CSV exports), system log |
| `cloud/` | Railway set-up: services, volumes and variables defined as code (`railway.ts`). See `cloud/README.md` |
| `docs/` | Analysis design and methods pages, contracts, decisions, test plan, wiring, worklog, report notes, figures |
| `data/` | Local data, git-ignored except `README.md` (what is published and how to reproduce) and `STRIPPING.md` (identifier removal report) |
| `tools/` | `strip_identifiers.py` (prepares the data release), `push_receiver.py` (test receiver for Sensor Logger push), pod tools (`build.sh`, `pod_usb_copy.py`, `pod_receiver.py`) |
| `firmware/` | Pod firmware, future work (Arduino C++, ESP32-C6): `bench_test/`, `pod_logger/` |

## Data

The raw Sensor Logger exports of nine runs (22 Oct to 29 Nov 2026) are published in a [shared Google Drive folder](https://drive.google.com/drive/folders/1ar2kXurITdTQlTCLrYQcF5yQ5inHVIyH?usp=sharing), one zip per run, with `analysis-outputs.zip` (the Pipeline's results, computed from the published copies), `strip-manifest.csv` and `SHA256SUMS.txt`. All health and running data are unchanged; only device and network identifiers were replaced by pseudonyms (`left_foot`, `right_foot`, `hr_phone`, `coros_strap`), the strap's serial suffix removed and an Apple Watch entry dropped. Running the Pipeline on the original and the published copies gives identical metrics, findings, flags and LLM input. Details, per-run changes and the runner's consent: [`data/README.md`](data/README.md) and [`data/STRIPPING.md`](data/STRIPPING.md).

**Re-run the analysis on the published data** (with [uv](https://docs.astral.sh/uv/)):

1. Clone this repository.
2. From the shared folder, download a run's zip, `analysis-outputs.zip` and `SHA256SUMS.txt`; check them with `shasum -a 256 -c SHA256SUMS.txt` (it reports the files you downloaded as OK).
3. Unzip the run and `analysis-outputs.zip`.
4. From the repository root:

   ```bash
   uv run --with-requirements analysis/requirements.txt python tools/strip_identifiers.py reproduce <unzipped run folder> analysis/<run_id>.analysis.json out.json
   ```

   This re-runs the Pipeline with the set-up recorded in the published analysis (run notes, RPE, which folder is which foot) and prints whether the metrics, findings, flags and LLM input match.

## Run the system locally

Tested on macOS with Docker (OrbStack), [uv](https://docs.astral.sh/uv/) 0.8, Python 3.11 or later and Node 22.

1. **Database** (MongoDB 7, bound to 127.0.0.1 only):

   ```bash
   cd server && docker compose up -d
   ```

2. **Settings:** copy `server/.env.example` to `server/.env`. For streaming, set `PHONE_KEYS` (`left:<key>,right:<key>,hr:<key>`; each key goes in that phone's Sensor Logger "Auth Header"). For run overviews, add an `OPENROUTER_API_KEY`; without one everything else works. Leave `API_KEY` empty locally. `server/.env` is git-ignored.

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

**Adding a run by hand:** Training, then New session; on the run's Effort tab enter the run notes (session type, surface, treadmill speed schedule) and RPE; on the Data tab upload each phone's Sensor Logger export zip with its role (left foot, right foot, HR phone). The Pipeline runs in the background and the run page fills in when it finishes.

**Streaming a run:** in Sensor Logger on each phone, enable HTTP Push to `https://<server>/ingest` with that phone's key as the Auth Header (details in `server/README.md`). A recording ends after 2 min without batches; the server then groups the three phones into one run and analyses it.

## Run the Pipeline on its own

From a Sensor Logger export (folder or zip):

```bash
cd analysis
uv run --with-requirements requirements.txt python -m runpod run "<export folder or .zip>" --rpe 6 --notes my_run_notes.json
uv run --with-requirements requirements.txt python -m runpod compare        # one row per analysed run (RQ3 table)
```

Copy the run notes from the template `config/run_notes.example.json` (session type, surface, treadmill speed schedule); without notes, the windows are matched by cadence. The command line treats each export as a phone carried on the body; for runs with foot phones, use `analyse_run(pod_files=..., hr_files=...)` from Python, or the `reproduce` command above. Outputs go to `data/processed/` (git-ignored). Every threshold is in `analysis/config/pipeline.toml`, and its SHA-256 is written into each output, so a result can be traced to the exact settings.

## Tests

| Part | Command | Needs |
| :--- | :--- | :--- |
| Pipeline | `cd analysis && uv run --with-requirements requirements.txt python -m pytest` | Nothing (65 tests) |
| Server | `cd server && uv run pytest` | MongoDB running (uses a throwaway `runpod_test` database) |
| Dashboard | `cd dashboard && npm run typecheck` | Nothing |
| Firmware | Bench tests T1 to T4 on the board (see Future work) | A pod |

The server tests use `server/fixtures/example-analysis.json`, an invented example in the contract's shape, so they never need real data.

## Data and privacy

- **On the server:** the streamed and uploaded runs, including heart rate, RPE and run times, are stored on Railway (US region), reachable only over HTTPS. Each phone has its own key for `/ingest`; every change through `/api` needs `API_KEY`, except follow-up questions to the LLM, which are capped at 20 model calls an hour. The hosted dashboard is public and read only, so it shows the runner's data to anyone with the link; it is to be taken down a month after marking.
- **Sent to the LLM:** only the `llm_input` block of an analysis (findings, the metrics behind them, caveats and flags: no raw samples, time series or device IDs). It goes to OpenRouter and the free model's host, which may log it.
- **Published:** the raw exports in the [shared Google Drive folder](https://drive.google.com/drive/folders/1ar2kXurITdTQlTCLrYQcF5yQ5inHVIyH?usp=sharing), with device and network identifiers pseudonymised (see [Data](#data)).
- **Secrets:** Wi-Fi and pod keys in an untracked `secrets.h` (from `firmware/secrets.h.example`), server keys in the untracked `server/.env` or as Railway variables; none are in the repository.

## Future work: foot pods

The original design used ESP32-C6 foot pods sampling at 500 Hz. Pod 1 passed bench tests T1 to T4; the instructions below are kept for completing them.

### Hardware (per pod)

- Adafruit ESP32-C6 Feather (ADA5933), with MAX17048 battery fuel gauge
- Adafruit LSM6DSOX 6-DoF IMU (ADA4438), ±16 g, ±2000 dps, on STEMMA QT
- Adafruit SPI Flash SD Card, XTSD 2 GB (ADA6038), on SPI
- 500 mAh LiPo (Pimoroni BAT0003)

Wiring: `docs/wiring.md`.

### Build and upload the bench test

Versions are pinned in `firmware/bench_test/sketch.yaml`: esp32 core **3.3.12**, Adafruit LSM6DS 4.7.4, Adafruit MAX1704X 1.0.3 (plus their dependencies Adafruit BusIO 1.17.4 and Adafruit Unified Sensor 1.1.15).

#### Option 1: Arduino IDE

1. Boards Manager: install **esp32 by Espressif Systems, version 3.3.12** (Boards Manager URL `https://espressif.github.io/arduino-esp32/package_esp32_index.json`). Note: this replaces any older esp32 core in the IDE.
2. Library Manager: install **Adafruit LSM6DS** and **Adafruit MAX1704X** (accept the dependencies).
3. Open `firmware/bench_test/bench_test.ino`.
4. Tools menu: Board **Adafruit Feather ESP32-C6**; **USB CDC On Boot: Enabled** (without this the Serial Monitor stays blank); Port: the board's USB serial port.
5. Upload. If it cannot connect: hold **BOOT**, press and release **RESET**, release **BOOT**, then upload again; press **RESET** afterwards to run the sketch.
6. Serial Monitor at **115200** baud. Type `h` for the menu, then `1`, `2`, `4`, `3` (or `a` for all).

#### Option 2: command line (arduino-cli)

```bash
tools/build.sh compile feather_c6
tools/build.sh ports
tools/build.sh upload feather_c6 /dev/cu.usbmodemXXXX
tools/build.sh monitor /dev/cu.usbmodemXXXX
```

For the Arduino Nano Every (wiring checks only) use profile `nano_every`.

### Recording a run with a pod (pod_logger)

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

#### Getting runs onto the laptop

By cable (close the Serial Monitor first):

```bash
uv run tools/pod_usb_copy.py          # add --logs to also copy RUNLOG, SYNCLOG and BATTLOG (v0.2.1+)
```

By Wi-Fi (laptop and pod on the same network): start the receiver (or the App server, `server/README.md`), then wake the pod with Reset or finish a run; for testing, type `wifi` in the Serial Monitor.

```bash
RUNPOD_KEY='same as POD_API_KEY in secrets.h' uv run tools/pod_receiver.py
```

Both save to `data/raw/pods/<pod id>/` and mark a file synced on the pod only after the CRC-32 checksum matches. The USB copy works in 8 KB blocks, each CRC-checked and re-requested if damaged, because the ESP32-C6's USB serial driver can silently drop bytes (needs pod_logger v0.1.1 or later). Nothing is deleted on the pod unless you send `delete-synced YES`.

#### Decoding a run

```bash
cd analysis
uv run --with-requirements requirements.txt python -m runpod.decode ../data/raw/pods/pod1/RUN0001.BIN
```

Prints the header, footer and a summary (samples, duration, rate, gaps, percentage kept), and writes the samples table (Parquet; `--csv` for CSV) and a metadata JSON to `data/interim/pods/<pod id>/` (contract sections 6 and 7). Reads format v1, v2 and v3.

## Licence

TBC.
