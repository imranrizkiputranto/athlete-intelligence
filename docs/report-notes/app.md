# Report notes: app (server, storage, dashboard, LLM explanations)

*Written by the App thread (Claude Code), 17 Nov 2026. Read with the full files listed in section 7; this summary is an index, not a substitute. Every number below names the file or database collection it comes from.*

## 1. Scope and status

> [!warning] Status update by the main thread (25 Nov): behind the three-phone design
> Since 23 Nov the sensors are two iPhone 16 Pro on the feet plus an iPhone 13 recording the COROS strap; pods are future work, so the pod upload API is no longer on the main path. Gap: `server/app/pipeline.py` passes every Sensor Logger export to `analyse_run` as `hr_files`, so foot-phone runs get no contact time or asymmetry, although `analyse_run` (Pipeline 0.6.1) accepts foot-phone zips as `pod_files`. No November run is in MongoDB. Next (App thread): foot-phone upload and import of the 22 and 24 Nov runs; then the next-session recommendation card (Pipeline flags plus LLM, in scope since 25 Nov). The rest of this file is the App thread's 17 Nov text.

- **Owns:** the server (`server/`), storage, the pod upload API and its contract (`docs/contracts/upload.md`), the dashboard (`dashboard/`), the LLM explanations (RQ4), and the evaluation logging and exports (RQ3 to RQ5). The Pipeline (`analysis/`) is the Pipeline thread's; the server only calls it.
- **Status (17 Nov):** everything below runs locally on Imran's laptop. Both phone runs (22 and 27 Oct, Sensor Logger) have been imported through the API and analysed by the real Pipeline (0.4.1). **No pod has uploaded to the server yet** (waiting on assembled pods); the upload path is tested with synthetic pod files and a simulated dropped connection only.

| Part | Built | Planned or not built |
| :--- | :--- | :--- |
| Server (FastAPI) | Upload endpoint, runs, RPE, run notes, heart-rate (Sensor Logger zip) upload, file moves, reprocessing, explanations, evaluation tables; 21 automated tests | Login (none while local) |
| Storage | Raw files on disk under `data/raw/`; records in MongoDB 7 (Docker, OrbStack, bound to 127.0.0.1) | Hosted storage (`cloud/README.md`, not started) |
| Upload API | `PUT /upload/{pod}/{file}` with per-pod key and CRC-32 (contract v0.2 draft, matches `pod_logger` v0.2) | First real pod upload; HTTPS |
| Dashboard pages | Overview (landing), Training (run feed), run page (Overview, Ask, Effort, Data tabs), Evaluation, System log; dark and light themes | Accessibility and performance audit |
| LLM explanation | Three fixed questions through OpenRouter's free-model router; every number in each reply checked against the data sent | More calls on real runs (one so far) |
| Assistant | Chat-style panel on the run page's Ask tab, fixed suggested questions only | Free-typed questions (kickoff item 6): shows "coming soon" |
| Evaluation page and CSV | RQ3 scatter and table, RQ4 per-model table, RQ5 per-run table; five CSV exports | RQ3 needs more runs with RPE; contact time needs pod data |

## 2. Architecture

**Stack and why** (decision A1, `docs/decisions.md`):

| Layer | Choice | Reason recorded |
| :--- | :--- | :--- |
| API | FastAPI (Python 3.13 via uv), uvicorn | The Python API can call the Pipeline directly in-process |
| Database | MongoDB 7 in Docker, run with OrbStack on the laptop | Suggested by Dr Boyle for unstructured data (project log, 23 Oct); a local server meets "data storage and/or publishing via APIs" (coursework guide p.1) with no cloud account |
| Dashboard | React 18, Vite 5, TypeScript, React Router, Recharts | TS/React is Imran's learning goal |
| LLM | OpenRouter, model `openrouter/free`, called directly with `httpx` (no LangChain, Agno or Vercel AI SDK) | Free models first (Imran); direct calls let the prompt, response, usage and timing be logged for RQ4 (`docs/worklog.md`, 13 Nov) |

**Data flow (upload to dashboard):**

1. A pod sends `PUT /upload/pod1/RUNnnnn.BIN` with `X-Pod-Key`, `X-CRC32` and the file. The server streams it to a `.part` file, computes CRC-32, and renames it only if length and CRC match. The reply contains the CRC, which the firmware checks before marking the file synced (`upload.md` sections 3 to 5).
2. Files whose header start times are within ±600 s join the same run (`server/app/services.py`, `group_window_s` in `config.py`).
3. Phone sessions: the runner creates a run on the dashboard, enters run notes and RPE, and uploads the Sensor Logger export zip (up to 200 MB).
4. A background task calls `runpod.pipeline.analyse_run(pod_files, hr_files, run_notes, run_id, label)` (`server/app/pipeline.py`) and stores the returned analysis JSON. The server rejects contract versions other than `analysis-output v0.1`.
5. The dashboard reads `/api/...` (Vite proxies to port 8080) and draws findings, early vs late comparisons, charts and caveats from the contract fields.
6. On request, the Ask tab sends one fixed question plus the analysis's `llm_input` to OpenRouter; the reply is stored with its number check.

**What is stored where** (`server/README.md`, "Storage"):

| What | Where |
| :--- | :--- |
| Raw pod files | `data/raw/pods/<pod_id>/RUNnnnn.BIN` (git-ignored) |
| Sensor Logger exports | `data/raw/hr/<run_id>/<file>` (git-ignored) |
| Records | MongoDB database `runpod`: `runs`, `pod_files`, `hr_files`, `analyses`, `explanations`, `upload_events` |

Raw 500 Hz samples never go into MongoDB (decision A3: no time-series collection; charts use the down-sampled `figures` inside the analysis JSON).

**What is sent to the LLM:** only the `llm_input` block of the analysis, not the whole analysis JSON (since 14 Nov, decision A8; before that, on the invented sample run only, the analysis without its series). `llm_input` holds the run date, session type, duration, RPE and load, the Pipeline's findings, the metrics those findings use plus three headline metrics, caveat texts, what was not measured, and rules (`docs/contracts/analysis-output.md` section 5). It has no raw samples, time series, device IDs or wall-clock times beyond the date. For the 27 Oct run it is 6,067 characters (measured from the stored analysis, 17 Nov). It is still health data going to OpenRouter and the model's host, and free models may log prompts (`server/.env.example`, `README.md` "Data and privacy").

**Auth:** one key per pod in the `X-Pod-Key` header, compared in constant time, keys only in the untracked `server/.env` and the pod's untracked `secrets.h`. Plain HTTP on the home network, so a key is visible to anyone sniffing the same Wi-Fi (stated limitation). The dashboard API has no login while local (`upload.md` section 8, open question 3). MongoDB listens on 127.0.0.1 only.

**Local vs hosted:** local only. Hosting options (all-Railway, or Railway plus MongoDB Atlas) are described in `cloud/README.md` and the project log (23 Oct) but not started; no account is created without Imran's approval.

## 3. Decisions with reasons

| Date | Decision | Reason | Alternatives rejected | Recorded in |
| :--- | :--- | :--- | :--- | :--- |
| 23 Oct | MongoDB as the database; raw files kept as files, never documents | Dr Boyle suggested MongoDB for unstructured data; one pod gives about 1.8 million samples per hour | Google Cloud Storage or AWS S3 as separate providers (not needed; a Railway bucket is S3-compatible). QuestDB was not used or evaluated in any project file | Project log, "Cloud store and software architecture" |
| 13 Nov | Stack: FastAPI, MongoDB 7 in Docker (OrbStack), raw files on disk, React + Vite + TypeScript | See section 2 | Hosted cloud for now (Railway options kept for later) | `docs/decisions.md` A1; project log Decisions, 13 Nov |
| 13 Nov | Upload = HTTP PUT with per-pod key and CRC-32, reply after the file is on disk, process in the background | No firmware change; radio on only for the transfer; acknowledged delivery with an integrity check | MQTT (broker, chunking, no natural "saved" reply), CoAP over UDP, BLE to the phone | A2; `upload.md` section 2 |
| 13 Nov | No MongoDB time-series collection for now | Raw 500 Hz data stays in files | Per-step records in MongoDB (possible later) | A3 |
| 13 Nov | Group files into runs by header start time (±10 min); three sync jumps align data in the Pipeline | Pods have no real-time clock unless NTP ran | | A4 |
| 13 Nov | LLM via OpenRouter free models; prompt, model, response, usage, cost and latency stored; every number checked automatically | RQ4 needs checkable numbers and cost and time per explanation | Paid models (free first, Imran); LLM frameworks (Agno, LangChain, Vercel AI SDK) | A5; worklog 13 Nov |
| 13 Nov | Fixed suggested questions only | Keeps RQ4 comparable across runs | Free-typed chat (deferred) | Worklog 13 Nov ("Dashboard redesign") |
| 13 Nov | Dashboard as a public-facing project site, then restyled with its own sporty theme | Imran wanted it polished and distinct from his portfolio | First version on his personal-website design system | A6, A7 |
| 14 Nov | Real Pipeline in the server (`PIPELINE_MODE=runpod`); only `llm_input` to the LLM (prompt `explain-v0.3`: refine the Pipeline's findings, add or round no numbers, add no causes); run notes and RPE entered on the dashboard and passed to `analyse_run`; zips up to 200 MB | Contract sections 5 and 9; keeps the LLM a thin, checkable layer and sends a third party the least data | Sending the whole analysis JSON | A8 |
| 14 Nov | AI use declared only in the report; separate repo AI-use record removed from git history | Dr Boyle's guidance (via Imran) | | Project log Decisions, 14 Nov; worklog 14 Nov |
| 14 Nov | Evaluation tables and CSV exports served by the App; RQ3 columns equal the Pipeline's `runpod compare`; "upload to result" is the first result after the last upload and is not changed by re-analysis | One source for the report's tables; App and Pipeline summaries cannot drift apart | | A9 |
| 15 Nov | Cut-short uploads logged as `incomplete` (422), not as server errors; success rate still counts every attempt | `pod_logger` v0.2 lets a button press end a sync; the server cannot tell that from a dropped link, the pod's `SYNCLOG.CSV` can | | `upload.md` v0.2 change log; worklog 15 Nov |

## 4. Numbers

All from local runs on one laptop. **No Wi-Fi transfer from a pod has happened yet**, so none of the upload numbers below say anything about pod-to-server performance (RQ5).

| Quantity | Value | Source |
| :--- | :--- | :--- |
| Sensor Logger zip, 27 Oct | 65,374,508 bytes; server-side stream time 91 ms; 0.36 s as measured by the client | MongoDB `upload_events`; worklog 14 Nov ("App aligned") |
| Sensor Logger zip, 22 Oct | 88,598,887 bytes; server-side 731 ms; 2.6 s client-side | Same |
| Upload to analysed result | 27 Oct 10.9 s; 22 Oct 8.4 s (from the last upload to the stored analysis) | `runs.upload_to_processed_s`; worklog 14 Nov ("Evaluation page") |
| Server processing time (latest re-analysis, Pipeline 0.4.1) | 8.8 s and 8.9 s | `runs.processing_s` |
| Pipeline's own analysis time, 27 Oct | 3.08 s (0.4.1); 3.6 s reported for 0.4.0 | `analysis.provenance.processing_s`; worklog 14 Nov ("Pipeline 0.4.0") |
| Synthetic pod file (test upload) | 480,064 bytes, saved | `upload_events` (RUN0999, 13 Nov) |
| Dropped connection (simulated) | 3,000 of 100,000 bytes, logged `incomplete`, no traceback | Worklog 15 Nov |
| Automated tests | Server 21 of 21 (15 Nov); Pipeline 40 of 40 (14 Nov, as run by this thread); dashboard type-check clean | Worklog 15 Nov; `server/tests/test_api.py` |
| `llm_input` size, 27 Oct | 6,067 characters (about 7,000 under Pipeline 0.2.x) | Stored analysis (measured 17 Nov); worklog 14 Nov |
| **RQ4 explanation calls** | 5 stored: 1 failed (wrong API key, 401), 4 answered | `explanations` collection; Evaluation page `rq4_models` |
| Call 1 (sample run, `explain-v0.1`) | `recursive/flint-v1.0:free`, 46.7 s, 4,623 tokens (823 in, 3,800 out), $0, 24 numbers, 0 not found (3 date digits flagged before a checker fix, then re-checked) | `explanations`; worklog 13 Nov |
| Call 2 (sample run, `explain-v0.2`) | `baidu/ernie-5.5-flash-preview:free`, 6.0 s, 2,331 tokens, $0, 21 numbers, 0 not found | `explanations` |
| Call 3 (sample run, `explain-v0.2`) | `recursive/flint-v1.0:free`, 33.1 s, 6,797 tokens, $0, 22 numbers, 0 not found; rated 5 of 5 for usefulness | `explanations` |
| Call 4 (real 27 Oct run, `explain-v0.3`) | `liquid/lfm-3-1.7b:free`, 13.5 s, 5,220 tokens (2,888 in, 2,332 out), $0, 29 numbers, 29 found, 0 rounded, 0 not found; not rated | `explanations` |
| RQ4 totals | 96 numbers checked, 0 rounded, 0 not found; total cost $0 | Evaluation page; worklog 14 Nov ("Evaluation page") |
| RQ3 rows (Pipeline 0.4.1) | 27 Oct: load 246 AU (RPE 6 × 41.0 min), HR late vs early +0.4 bpm, HR drift 0.24 bpm/min, cadence +0.8%, matched by speed. 22 Oct: no RPE so no load; cadence +0.7%, matched by cadence. Contact time and asymmetry empty (phone, not pods) | `rq3_runs` table; worklog 14 Nov |
| RQ5 samples kept | 100% on every stream of both phone runs | `rq5_runs` table |

**Caveats for the report:** calls 1 to 3 were on an **invented** sample analysis (`server/fixtures/example-analysis.json`), not real data, and used older prompts that sent the whole analysis without series. Only call 4 is on real data under the current design. The checker shows numbers were *found* in the data sent, not that the sentences using them are correct; meaning and usefulness still need Imran's review and rating. The worklog (13 Nov, "Dashboard redesign") also mentions a `late_change` answer of about 55 s seen during a browser check; it is not among the five stored rows, so do not cite it.

## 5. Figures available or worth making

None are saved yet. Worth capturing from `http://localhost:5173` in both themes:

- Training feed (`/runs`): run cards with headline metrics and sparkline.
- Run page, Overview tab (27 Oct): findings, early vs late cards, heart rate and cadence charts with early and late windows.
- Run page, Effort tab: run notes with the speed-schedule editor and the CR-10 RPE scale.
- Run page, Ask tab: an answered question with number highlighting and the "numbers found" badge (call 4).
- Evaluation page (`/evaluation`): RQ3 scatter and tables; the CSV list.
- System log (`/system`): upload events, including a rejected or incomplete attempt.
- Diagram worth drawing: the data flow in section 2 and the upload sequence (Mermaid in `upload.md` section 1).
- Report tables can be generated straight from the CSVs: `/api/eval/tables/{rq3_runs,rq4_models,rq4_explanations,rq5_uploads,rq5_runs}.csv`.

## 6. Open items (leave as placeholders in the report)

- **Waiting for pod data:** first real pod upload over Wi-Fi (transfer time, throughput, success rate, RSSI and battery headers); contact time and asymmetry on the dashboard; RQ3 with more than one plotted run; cross-check of the server log against the pod's `SYNCLOG.CSV`.
- **Firmware thread to confirm:** whether the pod's 30 s HTTP timeout applies per socket operation or to the whole upload (`upload.md` open question 5).
- **Contract approvals:** `upload.md` v0.2 is a draft awaiting Imran's approval; grouping window (±10 min) to review after the first two-pod run.
- **RQ4:** more explanations on real runs, with ratings; possibly a paid model for comparison.
- **Chat assistant:** free-typed questions not built (kickoff item 6); deferred to keep RQ4 comparable.
- **Privacy decisions (Imran):** whether any run data is published with the code link; whether free models (which may log prompts) are acceptable for the final evaluation.
- **Hosting:** not started; HTTPS for the pod and a dashboard login would be needed first.
- **Housekeeping:** the old invented sample run (`RUN0999`) is still in the database (kept on Imran's instruction); accessibility and performance audit not done; repo not pushed.

## 7. Source index (read these in full)

| File | What is in it |
| :--- | :--- |
| `running-pod/README.md` | System overview, run locally, reproduce the analysis, tests per part, data and privacy |
| `running-pod/server/README.md` | Run instructions, storage table, every endpoint, LLM section |
| `running-pod/server/app/main.py` | App setup, routers, CORS, health check |
| `running-pod/server/app/config.py` | Settings: limits (200 MB), grouping window, pipeline mode, pod feet, OpenRouter model and timeout |
| `running-pod/server/app/db.py` | MongoDB connection, collections and indexes |
| `running-pod/server/app/podfile.py` | Pod file header parser (v1 to v3) |
| `running-pod/server/app/services.py` | Run grouping, background processing, RQ5 timings |
| `running-pod/server/app/pipeline.py` | Adapter to `analyse_run`, run notes, contract check, fixture mode |
| `running-pod/server/app/llm.py` | System prompt (`explain-v0.3`), preset questions, `llm_input`-only view, number checker, OpenRouter call |
| `running-pod/server/app/routes/upload.py` | Pod upload endpoint and RQ5 event logging |
| `running-pod/server/app/routes/runs.py` | Runs, RPE, notes, HR upload, file moves, card summaries, eval summary |
| `running-pod/server/app/routes/explain.py` | Explanation and rating endpoints |
| `running-pod/server/app/routes/evaluation.py` | RQ3 to RQ5 tables and CSV exports |
| `running-pod/server/tests/test_api.py` | 21 tests: what is checked and how |
| `running-pod/server/.env.example` | Settings template (no secrets); never read or quote `server/.env` |
| `running-pod/server/docker-compose.yml` | MongoDB 7 container bound to 127.0.0.1 |
| `running-pod/dashboard/src/pages/Home.tsx`, `RunsList.tsx`, `RunPage.tsx`, `Evaluation.tsx`, `SystemLog.tsx` | The five pages |
| `running-pod/dashboard/src/components/Assistant.tsx` | Ask tab: thinking steps, number marks, rating |
| `running-pod/dashboard/src/components/MetricCards.tsx`, `SeriesChart.tsx`, `RpeForm.tsx`, `RunNotesForm.tsx`, `FilesPanel.tsx` | Findings and early vs late cards, charts, effort forms, files |
| `running-pod/dashboard/src/contract.ts` | Contract helpers and plain-English caveat texts |
| `running-pod/docs/contracts/upload.md` | Upload protocol v0.2, why HTTP, TCP/IP layers, RQ5 log fields, security, change log |
| `running-pod/docs/contracts/analysis-output.md` | Analysis contract v0.1, especially section 5 (`llm_input`) and section 9 (run notes) |
| `running-pod/cloud/README.md` | Hosting options, not started |
| `running-pod/docs/setup-guide.html` | Pod bench setup guide (Firmware thread, 6 Nov); context for the upload path |
| `running-pod/docs/decisions.md` | App decisions A1 to A9 |
| `running-pod/docs/worklog.md` | App sections: 13 Nov ("Upload contract, server, dashboard", "Dashboard redesign", "Dashboard restyle"), 14 Nov ("History rewrite", "App aligned", "App: Evaluation page"), 15 Nov ("App: server and upload contract matched to pod_logger v0.2") |
| `Cowork OS/Masters/Modules/Sensing and IoT/Project/00-project-log.md` | Rows written by this thread: Decisions 13 Nov (App stack and upload contract) and 14 Nov (AI use in the report only); Tests 13 Nov (App server and dashboard), 14 Nov (end-to-end import), 14 Nov (Evaluation page); also "Cloud store and software architecture" (23 Oct) |
| `Cowork OS/Masters/Modules/Sensing and IoT/HANDOVER.md` | Log lines from this thread, 13 to 17 Nov |

## 8. Literature or documentation used

| Source | Used for | Access |
| :--- | :--- | :--- |
| DESE71003 Lecture 3 (Communications), slides 48 to 52, and notes `Week 4/SIoT Wk4 Communications and Networking.md` | Protocol trade-offs (HTTP vs MQTT vs CoAP vs BLE) in `upload.md` section 2 | Full (course material) |
| `SIOT_2026-27_Guide_CourseworkOutline_v1.1.pdf` p.1 to p.4 | Storage and API requirement; evaluation themes for RQ5; AI attribution | Full |
| OpenRouter, "openrouter/free" model page (https://openrouter.ai/openrouter/free) | Free-model router behaviour, request format | Full page, read 13 Nov |
| Railway and MongoDB documentation (pricing, storage buckets, MongoDB template; MongoDB time-series manual) | Hosting options (read 23 Oct by an earlier thread) | Vendor pages; prices change |
| esp32 Arduino core `HTTPClient` | Reading of `setTimeout` as per socket operation (`upload.md` section 5) | Background knowledge; not verified against the core source, so not for citation until the Firmware thread confirms |
| FastAPI, pymongo, React, Vite, Recharts | Implementation only | Not cited |

No research papers were read by this thread; the Pipeline's sources (Falbriard 2018 and 2020, Siebers 2021 and others) are in the Pipeline thread's notes.

## 9. AI use (for the AI notice)

Claude Code (this thread) wrote the server, the upload contract, the dashboard, the prompt and number checker, the tests and these notes, and ran the local end-to-end checks. Imran chose the stack, the LLM provider and approach, the design direction and the scope, supplied the API key and the phone runs, triggered the live explanations, and approved each commit.
