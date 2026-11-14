# server/ (Running Pod API)

FastAPI + MongoDB. Receives run files from the pods over Wi-Fi (`docs/contracts/upload.md`), stores them, runs the Pipeline, keeps RPE, LLM explanations and the upload log for the evaluation (RQ4, RQ5). The dashboard in `../dashboard/` talks to it.

Written by Claude Code (AI) for Imran, 13 Nov 2026.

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
| POST | `/api/runs/{id}/explanations` | LLM explanation (OpenRouter), stored with prompt, model, response, usage, cost, latency, number check |
| PATCH | `/api/explanations/{id}` | Runner's usefulness rating 1 to 5 (RQ4) |
| GET | `/api/eval/uploads`, `/api/eval/runs` | Upload log and per-run timings (RQ5) |
| GET | `/api/eval/tables/{name}`, `/api/eval/tables/{name}.csv` | Evaluation tables as JSON or CSV: `rq3_runs`, `rq4_models`, `rq4_explanations`, `rq5_uploads`, `rq5_runs` |

## Pipeline hook

`PIPELINE_MODE=runpod` (default) calls `runpod.pipeline.analyse_run(pod_files=[{path, pod_id, foot, position}], hr_files=[{path}], run_notes={...}, run_id=..., label=...)` from `../analysis/` in a worker thread and stores the result (`docs/contracts/analysis-output.md` v0.1; unknown contract versions are rejected). `hr_files` is the uploaded Sensor Logger export zip (up to 200 MB); the Pipeline unpacks it. Pod feet come from the file header, else `POD_FEET` (pod1 = right, pod2 = left). Run notes (session type, surface, phone position, treadmill speed schedule, notes) plus the RPE are passed as `run_notes`; saving either re-analyses the run.

`PIPELINE_MODE=fixture` returns `fixtures/example-analysis.json`, an invented contract-shaped example used by the tests.

The server's environment includes the Pipeline's libraries (numpy, pandas, scipy, pyarrow). Checked 14 Nov: with these versions (Python 3.13) both phone runs give exactly the Pipeline thread's metrics and findings.

## LLM explanations (RQ4)

Model: `openrouter/free` (OpenRouter's free-models router, OpenAI-compatible chat completions). It picks a free model at random for each request, so the model that actually answered is stored per explanation and shown on the dashboard; RQ4 results are therefore per model, not for one fixed model. Called directly with `httpx`, no LLM framework, so the exact prompt, response, usage and timing are logged.

Only the analysis's `llm_input` block is sent (the Pipeline's findings, the metrics behind them and the caveats; no raw data, series or device IDs). The prompt (`app/llm.py`, version `explain-v0.3`) asks the model to refine the Pipeline's findings without adding, changing or rounding numbers or adding causes. Every number in the reply is matched against `llm_input` (`check_numbers`) and reported as found, rounded or not found; the dashboard marks each one. This is health data going to a third party (OpenRouter and the model's host); free models may log prompts. Covered in the evaluation.

## Security (local only)

MongoDB is bound to `127.0.0.1`. Pod uploads need the per-pod key. The `/api` routes have **no login** yet and the server listens on the local network: run it only on a trusted network (open question 3 in `upload.md`).
