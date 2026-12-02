# server/ (Running Pod API)

FastAPI + MongoDB. Receives run files from the pods over Wi-Fi (`docs/contracts/upload.md`), stores them, runs the Pipeline, keeps RPE, LLM explanations and the upload log for the evaluation (RQ4, RQ5). The dashboard in `../dashboard/` talks to it.

## Run it

```bash
cd server
docker compose up -d          # MongoDB 7 on 127.0.0.1:27017 (OrbStack)
cp .env.example .env          # then set POD_KEYS (and OPENROUTER_* for explanations)
uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

Open `http://localhost:8080/` (health) or `http://localhost:8080/docs` (all endpoints). On the pod, set `RECEIVER_URL` in `secrets.h` to `http://<laptop IP>:8080` and `POD_API_KEY` to that pod's key in `POD_KEYS`. Port 8080 is the same as `tools/pod_receiver.py`; stop the receiver script first.

Tests (need MongoDB running; they use a throwaway `runpod_test` database):

```bash
uv run pytest
```

## Storage

| What | Where |
| :--- | :--- |
| Raw pod files | `data/raw/pods/<pod_id>/RUNnnnn.BIN` (git-ignored; same layout as the USB copy and receiver) |
| Heart-rate exports | `data/raw/hr/<run_id>/<file>` |
| Everything else | MongoDB `runpod`: `runs`, `pod_files`, `hr_files`, `analyses`, `explanations`, `upload_events` (see `app/db.py`) |

Raw 500 Hz samples never go into MongoDB. No time series collection for now: the charts come from the summary series inside the analysis JSON.

## Endpoints

| Method | Path | Purpose |
| :--- | :--- | :--- |
| PUT | `/upload/{pod_id}/{file_name}` | Pod upload (contract `upload.md`) |
| GET | `/api/runs`, `/api/runs/{id}` | List runs; one run with files, analysis, explanations |
| POST | `/api/runs` | New empty run (e.g. a phone-only session; add its export on the Data tab) |
| PUT | `/api/runs/{id}/rpe` | Session RPE 0 to 10, minutes, note; session load = RPE × minutes (RQ3); re-analyses |
| PUT | `/api/runs/{id}/notes` | Run notes for the Pipeline (contract section 9); re-analyses |
| POST | `/api/runs/{id}/hr` | Sensor Logger export zip (or a lone HR CSV), up to 200 MB |
| PATCH | `/api/files/{file_id}` | Move a file to another run (`{"run_id": "..."}` or `"new"`) |
| POST | `/api/runs/{id}/process` | Re-run the Pipeline |
| DELETE | `/api/runs/{id}` | Remove a run and its records (e.g. a test recording); raw files stay on disk |
| GET | `/api/streams` | Streamed phone recordings: status, run, completeness (CTI-18) |
| POST | `/api/streams/sweep` | Handle ended recordings now instead of waiting for the background sweep |
| POST | `/api/streams/regroup` | `{"run_ids": [...]}`: detach those runs' streamed recordings, delete the runs, group again |
| POST | `/api/runs/{id}/explanations` | LLM explanation (OpenRouter), stored with prompt, model, response, usage, cost, latency, number check |
| PATCH | `/api/explanations/{id}` | Runner's usefulness rating 1 to 5 (RQ4) |
| GET | `/api/eval/uploads`, `/api/eval/runs` | Upload log and per-run timings (RQ5) |
| GET | `/api/eval/tables/{name}`, `/api/eval/tables/{name}.csv` | Evaluation tables as JSON or CSV: `rq3_runs`, `rq4_models`, `rq4_explanations`, `rq5_uploads`, `rq5_runs`, `rq5_push_sessions`, `rq5_push_batches`, `rq5_streams` |

## Pipeline hook

`PIPELINE_MODE=runpod` (default) calls `runpod.pipeline.analyse_run(pod_files=[{path, pod_id, foot, position}], hr_files=[{path}], run_notes={...}, run_id=..., label=...)` from `../analysis/` in a worker thread and stores the result (`docs/contracts/analysis-output.md` v0.1; unknown contract versions are rejected). `hr_files` is the uploaded Sensor Logger export zip (up to 200 MB); the Pipeline unpacks it. Pod feet come from the file header, else `POD_FEET` (pod1 = right, pod2 = left). Run notes (session type, surface, phone position, treadmill speed schedule, notes) plus the RPE are passed as `run_notes`; saving either re-analyses the run.

`PIPELINE_MODE=fixture` returns `fixtures/example-analysis.json`, an invented contract-shaped example used by the tests.

The server's environment includes the Pipeline's libraries (numpy, pandas, scipy, pyarrow). Checked 14 Nov: with these versions (Python 3.13) both phone runs give exactly the Pipeline thread's metrics and findings.

## LLM explanations (RQ4)

Model: `openrouter/free` (OpenRouter's free-models router, OpenAI-compatible chat completions). It picks a free model at random for each request, so the model that actually answered is stored per explanation and shown on the dashboard; RQ4 results are therefore per model, not for one fixed model. Called directly with `httpx`, no LLM framework, so the exact prompt, response, usage and timing are logged.

Only the analysis's `llm_input` block is sent (the Pipeline's findings, the metrics behind them, caveats and the recommendation flags; no raw data, series or device IDs). Since 2 Dec the prompt (`app/llm.py`, version `overview-v0.2`) has two parts: a **static system prompt**, the same for every run (what each metric is, why it is measured and what a change means, with Mason et al. 2025's race figures for scale; each flag's threshold with its source or "project choice" and its limits; intensity from RPE and load only; recovery judged against the runner's own usual state, with no study figures or recovery times; how to answer questions about reliability; the output format with `##` headings; and a Harvard reference list), and a **user message** holding only the session's `llm_input` and a fixed question. The thresholds in the prompt are tested against `analysis/config/pipeline.toml` (`test_prompt_thresholds_match_pipeline`).

**Run overview:** when a run is processed, the server asks the `overview` question (how it went, what changed late, what it means, next session and recovery) and stores the answer with the analysis it describes (`AUTO_OVERVIEW`, on by default; needs `OPENROUTER_API_KEY`). The run page shows it at the top and reads the stored one instead of calling the model on each visit; Regenerate asks again. Follow-up questions (`late_change`, `next_session`) sit below it; `data_quality` was removed on 2 Dec, since reliability questions are answered from the instructions (the model says it does not analyse the data itself and lists the methods and references). The server also builds the weekly load input for the Pipeline's `high_weekly_load` flag (Pipeline 0.8.0, `services.load_history`): `this_week` = loads of the runner's other runs earlier in this run's week, `previous_weeks` = total load per complete week before it, oldest first, 0 for a week with no runs. Weeks run Monday to Sunday, UK time, by run start. The flag compares this week so far with the median of the last 4 complete weeks and needs at least 2.

Every number in a reply is matched against `llm_input` and the static prompt's own numbers (context and reference list, labelled separately) (`check_numbers`) and reported as found, rounded or not found; the dashboard marks each one. This is health data going to a third party (OpenRouter and the model's host); free models may log prompts. Covered in the evaluation.

## Streaming ingest (Sensor Logger HTTP Push, CTI-14)

`POST /ingest`: each phone posts one JSON batch per second (`{messageId, sessionId, deviceId, payload: [{name, time, values}]}`, format measured 26 Nov, `docs/worklog.md`).

- **Key:** set `PHONE_KEYS=left:<key>,right:<key>,hr:<key>` on the server and type the phone's key into Sensor Logger's "Auth Header". `Authorization: <key>` and `Authorization: Bearer <key>` are both accepted; anything else is 401.
- **Stored:** the body as received, gzip-compressed, at `DATA_DIR/raw/push/<deviceId>/<sessionId>/<messageId>.json.gz`. A resent message is kept beside the first.
- **Logged** (MongoDB `ingest_batches`, one row per batch, RQ5): phone name, device and session IDs, `messageId`, arrival time, samples, samples and time span per sensor, first and last sample time (ns), raw and gzip bytes, receive time (request start to body complete, as seen by the server behind Railway's proxy), server time (decode, gzip, write, log), and whether it was Sensor Logger's test-button batch.
- **Check a recording** (RQ5): `GET /api/eval/tables/rq5_push_sessions` (add `.csv` for a file) gives one row per phone recording: batches, first and last `messageId`, missing messages, gaps over 2 s, samples, the rate of each sensor over the recording (so a lost batch lowers it), MB raw and gzip, MB per minute, median receive and server time, and an indicative delay (phone and server clocks are not synchronised). `rq5_push_batches` lists every batch. On Railway these need the `X-Api-Key` header.
- Grouping the three phones into a run and running the Pipeline: next section (CTI-18).

Test with curl:

```bash
curl -X POST https://<host>/ingest -H "Authorization: <key>" -H "Content-Type: application/json" \
  -d '{"messageId":0,"sessionId":"s1","deviceId":"d1","payload":[{"name":"test","time":0,"values":[]}]}'
```

## Streamed runs (CTI-18)

Batches become a processed run with no manual step (`app/streams.py`):

```
three phones --1 s batches--> POST /ingest --> raw/push/<device>/<session>/<msg>.json.gz
                                           \-> ingest_batches (one row per batch)
background sweep, every STREAM_SWEEP_S (30 s)
  recording = (key name, deviceId, sessionId); ended when no batch for STREAM_END_AFTER_S (120 s)
  key name not left/right/hr, or under STREAM_MIN_S (60 s)  -> "ignored" (stored, logged)
  assemble  -> DATA_DIR/streams/<device>/<session>/  Accelerometer.csv, Gravity.csv, Gyroscope.csv,
               bluetooth-data-hrs-<id>.csv, Metadata.csv  (Sensor Logger export layout)
  group     -> the run whose recordings it overlaps most in time, with that role free, else a new run
  attach    -> hr_files row with the role (left/right = feet, hr = HR phone; app/roles.py)
  process   -> once no other recording in the window is still open: process_run, then the
               LLM explanation (if OPENROUTER_API_KEY is set)
```

- **Roles:** the name before the colon in `PHONE_KEYS` is the phone's role, so no separate device registry is needed. A foot phone is assumed on the foot (move it to the shin on the Data tab if not).
- **Assembly:** batches in `messageId` order, resent messages dropped, samples sorted by time and de-duplicated per sensor. Sensor Logger sends no end-of-recording field, so the end is the 2 min silence. Location samples, if sent, stay only in the raw batches.
- **Grouping by overlap** (since 28 Nov): the first rule, "started within 10 min", failed on the first live test, where a restart 7 min after a first walk mixed the two walks across three runs. Recordings that overlap in time now form one run.
- **Completeness** (MongoDB `streams`, table `rq5_streams`): batches, missing messages and their IDs, loss %, resends, out-of-order arrivals, samples and rate per sensor, accelerometer gaps (longer than 0.5 s or 3 × the usual interval; every motion stream shares its timestamps, so the accelerometer stands for all of them), median and maximum delay, stream end to processed result (includes the 2 min wait).
- **Regroup:** `POST /api/streams/regroup` with the run IDs rebuilds runs made under an older rule from the stored batches.
- **Late batches:** if more batches arrive for a recording already assembled (a phone that reconnects), the next sweep rebuilds it and re-analyses the run.
- **Deleting a test run** (`DELETE /api/runs/{id}`) marks its recordings deleted; the sweep does not bring them back.
- **Check:** replaying the 24 Nov steady run's three exports as 1,736 one-second batches per phone and assembling them gave all 40 metrics identical to the Pipeline run on the original exports (28 Nov).

## Hosting (Railway, CTI-14)

`server/Dockerfile` (build context = repo root, so `analysis/` is included); the Railway project (services, volume, variables, build and health check) is defined in `.railway/railway.ts` (Railway Infrastructure as Code). Set-up, variables and limits: `cloud/README.md`. Build and run the same image locally:

```bash
docker build -f server/Dockerfile -t runpod-server .
docker run -p 8080:8080 -e MONGO_URL=mongodb://host.docker.internal:27017 -e PHONE_KEYS=left:k1 runpod-server
```

Lint: `uv run ruff check . ../tools/push_receiver.py`.

## Security

- MongoDB is bound to `127.0.0.1` locally; on Railway it is reachable only inside the project (no public TCP proxy).
- Pod uploads need the per-pod key; streaming ingest the per-phone key.
- The `/api` routes have **no login** yet (CTI-19). Locally the server listens on the home network, so run it only on a trusted network. On Railway, with `API_KEY` set (since 2 Dec, for the public dashboard): reading is open to anyone; every change (`POST`, `PUT`, `PATCH`, `DELETE`) needs the key in `X-Api-Key`, except follow-up questions (`POST /api/runs/{id}/explanations` with a question other than `overview`), which are open but capped at `PUBLIC_QUESTIONS_PER_HOUR` (20) model calls an hour across the server. `CORS_ORIGINS` must list the hosted dashboard's address. See `cloud/README.md`, "What is public".
