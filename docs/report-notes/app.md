# Report notes: app (server, storage, dashboard, LLM explanations)

## What's new for the report

- 2 Dec · CTI-19 closed · **No login and no live status panel, both by decision** (Imran): the hosted site is a read-only examiner view taken down a month after marking, and a runner checks the session after the run, not during it; stream health is shown afterwards (System log, RQ5 table). Hosted numbers: 33 min streamed run analysed in 20.9 s on Railway, result on the dashboard 2 min 59 s after the last batch (2 min of that is the end-of-recording wait); run page loads in about 1.2 s from London (first paint 1.5 s, 193 KB script), API replies 0.15 to 0.33 s. **For the Report thread:** security and privacy paragraph in section 2, both decisions in section 3, numbers in section 4 · see sections 2, 3, 4
- 2 Dec · Naming · The app is now called **Athlete Intelligence** (Imran) in the dashboard, page title and LLM prompt (`overview-v0.3`, name only, content as v0.2). Code, repo and Railway names stay `running-pod` / `runpod`. **For the Report thread:** the draft says "Running Pod" and "Load-Aware Run Coach"; align on one name. Hosted address: Railway subdomain or `athleteintelligence.com` once its DNS records are in place · see section 1
- 2 Dec · CTI-19 (part) · **Hosted dashboard for the examiner** (Imran's decision, no login, to be taken down a month after marking; later a static HTML page): a separate Railway service (`dashboard/Dockerfile`, Node build, Caddy, about 13 MB of memory) so dashboard changes never restart the API that receives the phones' data. Reading is public; every change needs `API_KEY` except follow-up questions, which are capped at 20 model calls an hour; the hosted build hides the other controls. **For the Report thread:** this publishes the runner's heart rate, RPE, run times and name, and the LLM's text about them, by choice for assessment; a real deployment needs the login (CTI-19); say so under security and privacy · see section 2
- 2 Dec · CTI-18 · Bug fixed: the stream sweep's 48 h lookback cut a recording's own batches, so 48 h after the 29 Nov run its recordings were re-analysed on every sweep and then labelled false starts (hidden from RQ5). Data and analysis were intact; the lookback now only selects recordings, and a startup repair restores the labels. Worth one line in the report's testing or limitations (found through the Evaluation page) · see section 4
- 2 Dec · CTI-15 · Weekly training load (Imran's decision, Pipeline 0.8.0): `high_session_load` replaced by `high_weekly_load`: this week's load so far (Monday to Sunday, UK time) against the median of the previous 4 complete weeks, at least 2 needed, empty weeks count as 0; a project choice. The server sums the weeks. With runs from 22 Nov only, the 29 Nov run has 1 complete earlier week (flag not evaluated); runs from 30 Nov on have 2. State in the report that the flag could barely be tested with two weeks of history · see section 3
- 2 Dec · CTI-15 (CTI-13 folded in) · Run page simplified: the Pipeline's findings list and the Ask tab are replaced by an automatic **run overview** at the top (how it went, what changed late, what it means, next session and recovery), written when the run is processed and stored per analysis. Prompt `overview-v0.1`: static system prompt with every metric's purpose, each flag's threshold with its source or project choice and limits, and Riazati 2022 for recovery; the session's data only in the user message; thresholds tested against `pipeline.toml`. `high_session_load` now gets earlier runs' loads. Early vs late cards show numbers only; asymmetry chart from Pipeline 0.7.1 · see sections 2, 3
- 2 Dec · CTI-15 · **for the Report thread (Imran's decisions)** · (1) **Flight time: a fatigue marker we cannot measure reliably.** It rose with fatigue in 7 of 9 studies with significant results (Apte et al. 2021, Front Physiol 12:646042, Table 2 p.8; contact time 17 of 20), so it is evidence-backed, but between two phones it needs both feet on one clock to within a few ms; at about 100 Hz (10 ms per sample) and jump-based alignment, the 22 Nov check gave implausibly short medians of 5 to 22 ms (`docs/report-notes/pipeline.md`, Test Run diagnostics). State it as a measurement limitation, citing Apte for the marker. (2) **Recovery wording:** the run overview may say only what Riazati et al. 2022 (Front Sports Act Living 4:830278, Tables 2 to 5, Conclusion) found: after an interval run most masters club runners (n = 20) had recovered within 24 h but some had not, so recovery is judged against the runner's own baseline; no recovery hours are computed. Source read 23 Oct (Foot Pod Evidence Scan) · see sections 3, 6
- 28 Nov · CTI-17 · Mobile data: iOS shows 50.3 MB for Sensor Logger on the HR phone (counter since install; its only mobile push was the 10 min walk, 39.3 MB raw at the server), so about 5 MB/min with HTTPS overhead, about 200 MB per phone for a 40 min run with five motion streams; screens locked throughout; CTI-12, CTI-14, CTI-17 closed · see section 4
- 28 Nov · CTI-17 · **for the Report thread (later): failure mode to discuss** · On mobile data the phones stalled for seconds (longest gap between batches 5.2, 8.7 and 12.0 s) yet every batch arrived (0 missing messageIds), while about 0.3, 0.8 and 2.2 % of accelerometer samples were missing against the phones' local recordings. So batch counting alone under-reports loss: Sensor Logger appears to deliver every message late but drop samples during a stall (cause not established). Consequences: short gaps inside a run (gait events, cadence and HR there are lost or interpolated), the HR phone worst (thigh pocket, the phone whose loss shifts HR metrics), and a gym with weaker signal could be worse. Mitigations available: per-sensor gap counts in `rq5_streams`, local recording kept as backup and reference, manual export upload as fallback. Discuss under RQ5 and limitations · see sections 4, 6
- 28 Nov · CTI-18 · First live three-phone push (walking at home, mobile data, 10 min after a 3 min Wi-Fi attempt): 0 missing batches on all phones, but up to 12 s stalls on the HR phone and 2 to 4 s on the feet; accelerometer 99.89 (left), 99.17 (right) and 97.4/s (HR) against 99.4 to 100.1/s on Wi-Fi, so samples can be lost while message numbers stay complete. Grouping rule changed from start time to time overlap after the restart split the two walks across three runs · see sections 3, 4
- 28 Nov · CTI-18 · Streamed runs processed automatically: each phone's recording ends after 2 min without batches, is rebuilt into the Sensor Logger export layout, grouped into one run by start time and role (from the phone's key name), analysed and explained; completeness per phone stored for RQ5 (`rq5_streams`). Replaying the 24 Nov steady run as 1,736 one-second batches per phone gave all 40 metrics identical to the original exports. Real streamed run still to check · see sections 2, 3, 4
- 27 Nov · CTI-14 · **for the Report thread (later)** · Railway needs a deep dive in the report: infrastructure (one project: API built from GitHub with `server/Dockerfile`, MongoDB `mongo:8`, volumes 1 GB and 3 GB, region `iad`, Hobby plan, defined as code in `.railway/railway.ts`), security (HTTPS only, per-phone keys for `/ingest`, `API_KEY` on `/api` until the login, constant-time key checks, MongoDB only on Railway's private network, secrets kept out of the repo with `preserve()`), privacy (health data stored on a third-party host, in a US region; who can read it; retention and deletion; what goes to the LLM provider), plus cost and the limits met (Trial volume, MongoDB's 500 MB index rule). First live push: 35 batches in 35 s, none missing, no gaps over 2 s, 2.35 MB raw and 0.62 MB gzipped. Sources: `cloud/README.md`, `.railway/railway.ts`, `server/README.md`, `docs/worklog.md` 27 Nov · see sections 2, 4
- 27 Nov · CTI-14 · **in progress** · First Railway deploy failed: MongoDB needs 500 MB free to build indexes and Trial's 500 MB volume had about 223 MiB free, so the API crashed at startup. Upgraded to Hobby; volumes MongoDB 1 GB, run data 3 GB (about 45 streamed three-phone runs at about 67 MB each); index creation no longer stops the server · see section 4
- 27 Nov · CTI-14 · **in progress** · Server ready for Railway: `POST /ingest` stores each 1 s push batch gzip-compressed with a per-phone key and logs it for RQ5; `/api` locked with an API key until the login; container checked locally (Foot Run analysed in a 1 GB container, peak 596 MiB, results unchanged); storage about 67 MB per 40 min three-phone run, so Trial's 0.5 GB volume holds about 7 runs · see sections 2, 4
- 27 Nov · CTI-7 · Run notes and RPE entered (RPE 3, 4, 3, 7; loads 13, 124, 32, 197 AU); all four November runs now give metrics identical to Pipeline 0.6.1 (Test 20, Foot 37, Shin 13, 24 Nov 37 of 37), 24 Nov matched by speed (contact time L +4.1%, R +0.5%, HR +3 bpm, drift 0.06 bpm/min) · see section 4
- 26 Nov · CTI-7 · Three-phone runs on the dashboard: each Sensor Logger export stored with a role (left, right, HR; `server/app/roles.py`), foot zips sent to the Pipeline as feet; 22 Nov Foot, Test and Shin runs give metrics and findings identical to Pipeline 0.6.1 (Foot Run contact time L 356.3 ms, R 333.7 ms; late vs early +1.1%, +0.8%; HR drift 0.19 bpm/min); · see sections 1, 2, 3, 4
- 26 Nov · CTI-7 · Overlapping analyses: a result whose inputs changed while it ran is dropped (8 dropped while importing the four runs) · see sections 3, 4
- 26 Nov · CTI-7 · RQ3 table now carries `pipeline_version` and `git_commit` and labels foot-phone runs "foot phones", matching the Pipeline's `runpod compare` · see section 4
- 26 Nov · CTI-6 · Sensor Logger HTTP Push home test (one iPhone, Wi-Fi, 16 s): one JSON batch every 1.009 s, 0 of 16 batches missing, 99.4 samples/s per motion stream, 7.1 MB/min raw (all eight motion streams); about 2.35 MB/min per foot phone with only the three streams the Pipeline reads (estimate); locked screen keeps pushing; commit `da5cfdf` · see sections 2, 4
- 26 Nov · CTI-29 (cleanup) · Byline, the 14 Nov "AI use" decision row and section 9 removed from this file; AI-use notes now live outside the repo · see section 3

*17 Nov 2026, status box and marked items updated 26 Nov. Read with the full files listed in section 7; this summary is an index, not a substitute. Every number below names the file or database collection it comes from.*

## 1. Scope and status

> [!important] Status update (App, 28 Nov): automatic data path live on Railway (CTI-14 done, CTI-18 in progress)
> - **Hosted:** server, Pipeline and MongoDB on Railway (Hobby, region `iad`), defined in `.railway/railway.ts`; HTTPS only; reading `/api` is public, every change needs `API_KEY` (no login, by decision, section 3).
> - **Streaming:** three phones push 1 s batches to `POST /ingest` (per-phone keys); a sweep every 30 s ends a recording after 2 min without batches, rebuilds it in the Sensor Logger export layout, groups overlapping recordings into one run (role from the key name), runs the Pipeline and the explanation (`server/app/streams.py`). Live three-phone test 28 Nov: every batch arrived, stalls on mobile data, two runs built correctly after the grouping fix (section 4).
> - **Not yet:** a streamed *run* with metrics (the 28 Nov test was a walk, below the Pipeline's running threshold); recommendation (CTI-13); dashboard recommendation card (CTI-15). Dropped by decision (2 Dec): login and a live status panel (CTI-19, section 3).
> - **Tests:** server 39 of 39, Ruff clean (28 Nov).
>
> The 26 Nov block and the 17 Nov text below are kept as history.

> [!important] Status update (App, 26 Nov): three-phone design, manual fallback built (CTI-7)
> Since 23 Nov the sensors are three phones: two iPhone 16 Pro on the feet (armbands laced in, Sensor Logger about 100 Hz) and an iPhone 13 in the right thigh pocket recording the COROS strap. Pods are future work, so the pod upload API (`upload.md`) is off the main path.
> - **Built (26 Nov, not committed):** each Sensor Logger export is stored with a role, `left`, `right` or `hr` (`server/app/roles.py`). The run page's Data tab has three slots (Left foot, Right foot, HR phone; `POST /api/runs/{id}/phones/{role}`). `analyse()` passes the foot zips to `analyse_run` as `pod_files` (foot `L`/`R`, `forward_axis` `+y`, position "left foot (phone in armband)") and the HR zip as `hr_files`. Foot phones can be marked as worn on the shin (gait then skipped, as the Pipeline intends). Overlapping analyses (three uploads in a row) are handled: a result whose inputs changed while it ran is dropped. Display text for the 0.5 to 0.6 caveats. Server tests 28 of 28 (27 Nov, after review fixes).
> - **Imported (26 Nov):** 22 Nov Foot, Test and Shin runs and the 24 Nov run, through the API from zips of the raw folders (raw data read only). Foot, Test and Shin give metrics and findings identical to the Pipeline's saved 0.6.1 outputs (Foot Run: contact time L 356.3 ms, R 333.7 ms; late vs early L +1.1%, R +0.8%; HR drift 0.19 bpm/min). 24 Nov matches once its run notes carry the speed schedule (checked in memory). Run notes and RPE: Imran enters them on each run's Effort tab.
> - **Next (decided 25 Nov):** streaming route, Sensor Logger HTTP Push to the server on Railway (CTI-14, CTI-18); recommendation card (CTI-13, CTI-15). Payload format from the home test (26 Nov) is in `docs/worklog.md`.
>
> Sections below are the 17 Nov text unless marked.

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
3b. Streaming (decided 25 Nov; `POST /ingest` built 27 Nov in CTI-14, grouping and processing 28 Nov in CTI-18): each phone's Sensor Logger HTTP Push sends JSON batches every 1 s over mobile data to the server on Railway. A background sweep every 30 s treats a phone's recording as ended after 2 min without batches (the payload has no end marker), rebuilds it into the Sensor Logger export layout (`DATA_DIR/streams/<device>/<session>/`), puts it in the run that started within 10 min and has that role free, and, once no other phone of that run is still sending, runs the Pipeline and the LLM explanation (`server/app/streams.py`; diagram in `server/README.md`, "Streamed runs"). Local recording on each phone stays on as backup and as the reference for stream loss (RQ5). Payload format: section 4, "HTTP Push home test".
3a. Three-phone runs (since 26 Nov): one export per phone into the Left foot, Right foot and HR phone slots; the server maps each role to a Pipeline input (`server/app/roles.py`).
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

**Hosted (27 Nov, CTI-14, done 28 Nov):** Railway project with MongoDB and the API built from GitHub (`server/Dockerfile`; project defined in `.railway/railway.ts`); raw push batches on a Railway volume at `/data`; since 2 Dec reading `/api` is public and changes need `X-Api-Key` (see "Security and privacy of the hosted site" below). Details: `cloud/README.md`.

**Local vs hosted (28 Nov):** hosted on Railway for real runs; the same code still runs locally (MongoDB in Docker) for development and tests. The local dashboard can show the hosted data through its dev proxy (`dashboard/vite.config.ts`, `RUNPOD_API` and `RUNPOD_API_KEY` in the git-ignored `dashboard/.env.local`, so the key never reaches the browser). (Until 27 Nov: local only.)

**Security and privacy of the hosted site (2 Dec, CTI-19 closed):**
- *Transport:* HTTPS only, on Railway's domains for both services (API and dashboard).
- *Devices:* each phone has its own key for `POST /ingest` (`PHONE_KEYS`), compared in constant time; a lost phone's key can be revoked alone.
- *Dashboard and API:* no login, by decision. Reading is public; every change (uploads, RPE, notes, moves, reprocessing, deletes, regenerating the overview) needs `API_KEY`, which lives only in Railway variables and the git-ignored `dashboard/.env.local` (added by the local dev proxy, never sent to a browser). The one open write is a follow-up question, capped at 20 model calls an hour for all visitors together (429 beyond). CORS allows only the dashboard's origin.
- *Storage:* MongoDB on Railway's private network only (no public port); raw batches on a private volume; secrets kept out of the repo (`preserve()` in `.railway/railway.ts`).
- *What is published:* the runner's name, run times, heart rate, gait metrics, RPE and the LLM's text about them, readable by anyone with the address. Acceptable here because the data is Imran's own, the address goes only to the examiner and the site is taken down a month after marking (then a static HTML page). A real deployment needs a login, one account per runner, and per-user access on every `/api` route; the API-key check is where that would go (`server/app/main.py`, `api_key_guard`).
- *LLM provider:* only the analysis's `llm_input` and the static system prompt go to OpenRouter (no raw samples, device IDs or wall-clock times); free models may log prompts.
- *Region:* data stored in Railway's `iad` region (US), outside the UK.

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
| 14 Nov | Evaluation tables and CSV exports served by the App; RQ3 columns equal the Pipeline's `runpod compare`; "upload to result" is the first result after the last upload and is not changed by re-analysis | One source for the report's tables; App and Pipeline summaries cannot drift apart | | A9 |
| 15 Nov | Cut-short uploads logged as `incomplete` (422), not as server errors; success rate still counts every attempt | `pod_logger` v0.2 lets a button press end a sync; the server cannot tell that from a dropped link, the pod's `SYNCLOG.CSV` can | | `upload.md` v0.2 change log; worklog 15 Nov |
| 25 Nov | Sensor Logger HTTP Push over mobile data is the main data route, to the server hosted on Railway (Trial, then Hobby); manual export upload becomes the fallback | Guide p.1: the system must acquire, communicate, store and analyse "automatically"; the gym has no Wi-Fi | Cloudflare Worker plus R2 for ingest only; Render free (sleeps after 15 min); Google Cloud Run (stateless) | Project log Decisions, 25 Nov (main thread) |
| 26 Nov | One role per phone export (left, right, HR), mapped to Pipeline inputs in one module, shared by the manual upload and the coming device registry | Three phones since 23 Nov; foot phones must reach the Pipeline as `pod_files` with foot and forward axis | Guessing the role from file contents | `server/app/roles.py`; worklog 26 Nov (CTI-7) |
| 26 Nov | Foot phones can be marked as worn on the shin; the Pipeline then skips gait | The Falbriard foot method does not apply to the shin (Pipeline worklog, 22 Nov) | Hiding shin runs | Worklog 26 Nov (CTI-7) |
| 2 Dec | One automatic run overview replaces the findings list and the Ask tab; static system prompt (metrics, why they matter, thresholds with sources and limits), session data only in the user message | Imran: six findings left the runner asking "now what?"; a static context keeps RQ4 comparable across runs and makes the thresholds explicit | Free-form chat first; a separate recommendation prompt (CTI-13 as planned) | `server/app/llm.py` (`overview-v0.1`); worklog 2 Dec |
| 28 Nov | Streamed recordings that overlap in time form one run; recordings under 60 s are ignored | First live test: a restart 7 min after a 3 min walk put the second walk's feet with the first walk's HR, because each recording joined any run started within 10 min with its slot free; a 17 s false start took the HR slot | Start time within 10 min (kept for pod uploads, which carry no end time) | `server/app/streams.py`; worklog 28 Nov (CTI-18) |
| 28 Nov | A phone's role comes from the name of its key (`PHONE_KEYS`), not a device registry; a recording ends after 2 min without batches; streamed data is rebuilt into the export layout so the Pipeline reads it unchanged | Each phone already sends its own key, so the server knows the role with no extra set-up; Sensor Logger sends no end marker; one reader path for exports and streams means streamed and recorded runs are analysed identically | A device-ID registry edited on the dashboard (an extra step, deferred to stage 2); a new streaming reader in the Pipeline | `server/app/streams.py`; worklog 28 Nov (CTI-18) |
| 2 Dec | No login on the hosted dashboard; reading public, changes need `API_KEY`, follow-up questions open but capped | One user and one reader (the examiner); a month-long examiner link; a login adds a page and a password to hand over for no assessment gain | Single-user login with session cookie (CTI-19 as planned) | `server/app/main.py`, `routes/explain.py`; worklog 2 Dec (CTI-19) |
| 2 Dec | No live status panel during a run | A runner does not look at a dashboard mid-run; what matters is the session appearing after the run and whether every batch arrived, which the System log and RQ5 table show afterwards | Per-phone live panel polling every few seconds (CTI-19 as planned) | Worklog 2 Dec (CTI-19) |
| 26 Nov | An analysis is stored only if the run's inputs (files, roles, notes, RPE) did not change while it ran | Three slot uploads in a row start overlapping analyses; a partial one could finish last | Queueing one analysis at a time | `server/app/services.py`; worklog 26 Nov (CTI-7) |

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
| Hosted processing time (Railway, latest analysis) | 29 Nov 33 min streamed run: 20.9 s; 24 Nov (28.1 min) 11.3 s and 22 Nov (31.0 min) 9.4 s, both uploaded exports | `runs.processing_s` via `GET /api/runs`, 2 Dec |
| Hosted end of run to result | 29 Nov: 2 min 59 s from the last batch to the stored analysis (120 s end-of-recording wait, up to 30 s to the next sweep, then assembly and analysis) | Run page header; `rq5_streams` |
| Hosted page load (run page, from London, warm DNS) | HTML first byte 0.82 s, DOM ready 1.16 s, first paint 1.46 s; script 193 KB, styles 22 KB, six fonts about 22 KB each | Browser Navigation Timing in the browser pane, 2 Dec |
| Hosted request times (5 repeats from London) | Dashboard HTML 0.15 to 0.30 s; `GET /api/runs/{id}` 0.20 to 0.33 s (201 KB with figures); `GET /api/runs` 0.16 to 0.28 s (17 KB) | `curl`, 2 Dec |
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

**HTTP Push home test (CTI-6; Imran, 26 Nov, 22:36; one iPhone, Wi-Fi to the laptop, 1 s batches, about 16 s of recording; receiver `tools/push_receiver.py`):**

| Quantity | Value | Source |
| :--- | :--- | :--- |
| Payload | One JSON object per POST: `messageId` (from 0 per recording), `sessionId`, `deviceId`, `payload` = list of `{name, time, values}`; `time` in ns since the Unix epoch; no gzip, no auth header sent | Saved batches `data/raw/push-test/2026-11-26/223351/` (git-ignored); worklog 26 Nov (CTI-6) |
| Batch interval | median 1.009 s (0.917 to 1.065 s); 16 batches, `messageId` 0 to 15, none missing, no gaps over 2 s | same |
| Sample rate | 99.4 samples/s per motion stream; median spacing 10.06 ms, max 12.5 ms; no duplicate or out-of-order timestamps | same |
| Data volume | 7.1 MB/min raw with all eight motion streams; 1.9 MB/min if the server gzips | same; `--summarise` output |
| With only the streams the Pipeline reads | foot phone (accelerometer, gravity, gyroscope) 2.35 MB/min; HR phone motion (accelerometer, gravity) 1.56 MB/min (estimate: saved batches re-filtered) | worklog 26 Nov; `analysis/runpod/readers/sensorlogger.py`, `sync.py` |
| Locked screen | Push continues (Imran) | worklog 26 Nov |
| Not yet measured | Three phones with HR strap; loss against the local recording; mobile data; Railway | CTI-12, CTI-14 |

**Three-phone imports (26 Nov, local laptop; three analyses overlapped per run, so processing times are upper bounds):**

| Run | Three zips | Processing | Upload to result | Result vs Pipeline 0.6.1 | Source |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 22 Nov Foot Run | 148.0 MB | 42.2 s | 42.2 s | 37 of 37 metrics and all findings identical | `runs`, `hr_files`; `data/processed/runs/2026-11-22_2014_foot-run/` |
| 22 Nov Test Run | 23.9 MB | 29.9 s | 29.9 s | 20 of 20 identical | same |
| 22 Nov Shin Run (marked shin) | 55.5 MB | 11.8 s | 29.5 s | 13 of 13 identical | same |
| 24 Nov run | 137.7 MB | 28.5 s | 28.6 s | 37 of 37 identical once the speed schedule was entered (27 Nov); one finding names the block "part 1" (no label) | same |

Run notes and RPE (Imran, 27 Nov): RPE 3, 4, 3 and 7; session load 13, 124, 32 and 197 AU (Test, Foot, Shin, 24 Nov). Source: MongoDB `runs.rpe`, analysis `run.session_load_au`.

**Hosting checks (CTI-14, 27 Nov, local container; `docs/worklog.md` 27 Nov, `cloud/README.md`):** image 1.1 GB; 22 Nov Test Run analysed in the container in 8.2 s (Pipeline 0.7.0); 22 Nov Foot Run in a container capped at 1 GB (Railway Trial RAM) peaked at 596 MiB, 14.4 s, results identical. Storage estimate: about 1.7 MB/min gzipped for three phones, about 67 MB per 40 min run; Trial volume 0.5 GB, Hobby 5 GB (docs.railway.com/reference/volumes, read 27 Nov).

**Streamed-run assembly check (CTI-18, 28 Nov; replay, not a live stream):** the 24 Nov steady run's three exports (left foot, right foot, HR phone) were cut into 1 s push batches in the measured payload format (accelerometer, gravity, gyroscope, uncalibrated accelerometer, strap heart rate), 1,736 batches per phone, then assembled by `server/app/streams.py`. Rebuilt rates 100.09, 99.85 and 99.42 samples/s; the Pipeline gave all 40 metrics identical to its run on the original exports (duration 28.1 min both, same findings). Analysis time 5.4 s on the rebuilt folders, 7.2 s on the zips (laptop). Unit tests (`server/tests/test_streams.py`, synthetic three-phone batches): a lost message shows as 1 missing (3.33 % of 30) and one sample gap; an out-of-order and a resent message are counted and do not change the data; a fourth key that is not a role is stored but not processed; a run waits for its last phone. Live check with the three phones: below.

**First live three-phone push (CTI-14 and CTI-18; Imran, 28 Nov, walking back and forth at home; source `rq5_push_sessions` and `rq5_streams`, 28 Nov):** a 3 min attempt on Wi-Fi, then a 10 min recording on mobile data started 7 min later. Five motion streams were on (Accelerometer, Gravity, Gyroscope and both uncalibrated streams, not the three planned), so about 4.0 MB/min raw and 1.07 MB/min gzipped per phone.

| 10 min, mobile data | Left foot | Right foot | HR phone |
| :--- | :--- | :--- | :--- |
| Batches (messageId span) | 569 (190 to 758) | 585 (194 to 778) | 546 (211 to 756) |
| Missing, duplicate messages | 0, 0 | 0, 0 | 0, 0 |
| Longest interval between batches | 5.23 s | 8.7 s | 11.98 s |
| Intervals over 2 s | 2 | 1 | 15 |
| Accelerometer rate | 99.89/s | 99.17/s | 97.4/s |
| Median, max delay | 0.21, 4.6 s | 0.20, 7.8 s | 0.24, 11.6 s |
| Median receive time at the server | 145 ms | 185 ms | 259 ms |

On the 3 min Wi-Fi attempt the same phones gave 100.09, 99.85 and 99.43/s, longest interval 1.11 s and 18 to 20 ms receive time. So on mobile data no batch was lost, but stalls of seconds occurred and the sample rate fell by up to 2 % on the HR phone: samples seem to be dropped during a stall while the message numbers stay complete (to confirm against the phones' local recordings). Note: messageId continues across a phone's recordings (HR 0 to 16, 17 to 210, 211 to 756), it does not restart at 0. Stream end to processed result: 125 to 153 s, of which 120 s is the end-of-recording wait. The heart-rate strap's push name is `bluetooth-data-hrs-<strap id>`, as in the export; `bluetoothmetadata` and `bluetooth-<id>` (signal strength) also arrive.

## 5. Figures available or worth making

**Appendix screenshots (2 Dec), `docs/figures/appendix/`:** taken from the hosted, read-only dashboard as the examiner sees it (Railway data of 2 Dec), at 2× resolution; evaluation tables at 1920 px with `?capture=wide` so every column shows. Suggested captions:

| File | Caption |
| :--- | :--- |
| `A01-landing-hero.png` | Landing page: project summary and the latest session (29 Nov) |
| `A02-landing-how-it-works.png` | The six stages: record, stream, store, analyse, explain, rate |
| `A03-landing-check-a-run.png` | Latest run checked: top finding, left contact time +6.3 % late vs early |
| `A04-landing-research-questions.png` | The five research questions (v0.5) |
| `A05-landing-architecture.png` | Data flow and protocol stack with the reason for each layer |
| `A06-training-feed.png` | Training feed: runs newest first, with totals and session load |
| `A07-run-29nov-header-stats.png` | 29 Nov tempo run: headline metrics (contact time per foot, HR, drift, cadence) |
| `A08` | Reserved: the run overview (LLM), to capture once the overviews are regenerated under `overview-v0.3` |
| `A09-run-29nov-early-vs-late.png` | Early vs late at matched speed (10.5 km/h), with 95 % intervals |
| `A10`, `A11`, `A12`, `A13` (`run-29nov-*`) | Contact time per foot, asymmetry (right vs left), heart rate and cadence over the run, early and late windows shaded |
| `A14-run-24nov-heart-rate-stops.png`, `A15-run-24nov-contact-time-stops.png` | 24 Nov run with five stops (phones re-strapped): stops shaded; windows split around them |
| `A16-run-29nov-data-files.png` | The three streamed recordings rebuilt into files (about 88 MB each) |
| `A17-run-29nov-data-quality.png` | Quality per stream: samples, duration, rate (99.4 to 99.8 Hz motion, 1.0 Hz HR), samples kept |
| `A18-evaluation-exports.png` | CSV exports for RQ3 to RQ5 |
| `A19-evaluation-rq3.png` | RQ3: late-vs-early change against session load, three runs (descriptive only) |
| `A20-evaluation-rq4.png` | RQ4: LLM calls by model and prompt version: 13 calls, 337 numbers checked, 2 rounded, 0 invented |
| `A21-evaluation-rq5.png` | RQ5: the 29 Nov streamed run: 0 of 5,815 batches lost, median delay 0.20 s, 2 min 59 s from end of run to result; left foot 4 gaps (8.72 s) |
| `A22-system-log.png` | System log: manual uploads (22 and 24 Nov) and processing times |

Not shown on purpose: write controls (hidden on the hosted site). Older figures in `docs/figures/` (1 and 2 Dec) predate the hosted build; `2026-12-02-run-29nov-desktop.png` shows the superseded `overview-v0.1` text.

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

- (28 Nov) **Failure mode, streaming over mobile data:** stalls of up to 12 s with no lost batches but 0.3 to 2.2 % of samples missing (10 min walk, section 4). Still open: exact streamed vs local counts per sensor (`acc_samples` in `rq5_streams`), whether this happens while running in the gym, and why the samples go (phone buffer, app behaviour or network). For the Report thread: RQ5 and the limitations section.
- (26 Nov) Run notes and RPE for the four November runs (Imran, Effort tab); streaming ingest on Railway (CTI-14, CTI-18); recommendation card (CTI-13, CTI-15).

- **Waiting for pod data:** first real pod upload over Wi-Fi (transfer time, throughput, success rate, RSSI and battery headers); contact time and asymmetry on the dashboard; RQ3 with more than one plotted run; cross-check of the server log against the pod's `SYNCLOG.CSV`.
- **Firmware thread to confirm:** whether the pod's 30 s HTTP timeout applies per socket operation or to the whole upload (`upload.md` open question 5).
- **Contract approvals:** `upload.md` v0.2 is a draft awaiting Imran's approval; grouping window (±10 min) to review after the first two-pod run.
- **RQ4:** more explanations on real runs, with ratings; possibly a paid model for comparison.
- **Chat assistant:** free-typed questions not built (kickoff item 6); deferred to keep RQ4 comparable.
- **Privacy decisions (Imran):** whether any run data is published with the code link; whether free models (which may log prompts) are acceptable for the final evaluation.
- **Hosting:** live on Railway since 27 Nov (CTI-14). Hosted read-only dashboard live since 2 Dec (CTI-19 closed; login and live panel dropped by decision). Still open: the API key exposed in a chat on 28 Nov to be rotated (Imran).
- **Streaming, still to show:** a streamed run with metrics compared against the local exports (CTI-18 acceptance 2, on the first laced-in run, CTI-21).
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
| `running-pod/server/app/services.py` | Run grouping for uploads, background processing, RQ5 timings, shared explanation call |
| `running-pod/server/app/streams.py` | (28 Nov) Streamed runs: recording end, assembly into the export layout, grouping by time overlap, processing, regroup; completeness per recording |
| `running-pod/server/app/routes/ingest.py` | (27 Nov) `POST /ingest`: phone keys, gzip storage, per-batch log |
| `running-pod/server/app/routes/streams.py` | (28 Nov) List recordings, sweep now, regroup |
| `running-pod/server/Dockerfile`, `running-pod/.railway/railway.ts` | (27 Nov) Container and Railway project as code |
| `running-pod/server/app/roles.py` | (26 Nov) Phone roles (left, right, HR) and how each becomes a Pipeline input; foot or shin placement |
| `running-pod/server/app/pipeline.py` | Adapter to `analyse_run`, run notes, contract check, fixture mode |
| `running-pod/server/app/llm.py` | System prompt (`explain-v0.3`), preset questions, `llm_input`-only view, number checker, OpenRouter call |
| `running-pod/server/app/routes/upload.py` | Pod upload endpoint and RQ5 event logging |
| `running-pod/server/app/routes/runs.py` | Runs, RPE, notes, HR upload, file moves, card summaries, eval summary |
| `running-pod/server/app/routes/explain.py` | Explanation and rating endpoints |
| `running-pod/server/app/routes/evaluation.py` | RQ3 to RQ5 tables and CSV exports (28 Nov: `rq5_push_sessions`, `rq5_push_batches`, `rq5_streams`) |
| `running-pod/server/tests/test_api.py`, `test_streams.py` | 39 tests (28 Nov): uploads, roles, ingest, keys, streamed runs (lost, late and resent batches, restart, regroup) |
| `running-pod/server/.env.example` | Settings template (no secrets); never read or quote `server/.env` |
| `running-pod/server/docker-compose.yml` | MongoDB 7 container bound to 127.0.0.1 |
| `running-pod/dashboard/src/pages/Home.tsx`, `RunsList.tsx`, `RunPage.tsx`, `Evaluation.tsx`, `SystemLog.tsx` | The five pages |
| `running-pod/dashboard/src/components/Assistant.tsx` | Ask tab: thinking steps, number marks, rating |
| `running-pod/dashboard/src/components/MetricCards.tsx`, `SeriesChart.tsx`, `RpeForm.tsx`, `RunNotesForm.tsx`, `FilesPanel.tsx` | Findings and early vs late cards, charts, effort forms, files |
| `running-pod/dashboard/src/contract.ts` | Contract helpers and plain-English caveat texts |
| `running-pod/docs/contracts/upload.md` | Upload protocol v0.2, why HTTP, TCP/IP layers, RQ5 log fields, security, change log |
| `running-pod/docs/contracts/analysis-output.md` | Analysis contract v0.1, especially section 5 (`llm_input`) and section 9 (run notes) |
| `running-pod/cloud/README.md` | Railway set-up, resources, limits, storage per run, why Hobby came early (27 Nov) |
| `running-pod/docs/setup-guide.html` | Pod bench setup guide (Firmware thread, 6 Nov); context for the upload path |
| `running-pod/docs/decisions.md` | App decisions A1 to A9 |
| `running-pod/docs/worklog.md` | App sections: 26 to 28 Nov (CTI-6, CTI-7, CTI-14, CTI-18: payload format, deploy failure, live tests, grouping fix, mobile-data stalls); 13 Nov ("Upload contract, server, dashboard", "Dashboard redesign", "Dashboard restyle"), 14 Nov ("App aligned", "App: Evaluation page"), 15 Nov ("App: server and upload contract matched to pod_logger v0.2") |
| `Cowork OS/Masters/Modules/Sensing and IoT/Project/00-project-log.md` | Rows written by this thread: Decisions 13 Nov (App stack and upload contract); Tests 13 Nov (App server and dashboard), 14 Nov (end-to-end import), 14 Nov (Evaluation page); also "Cloud store and software architecture" (23 Oct) |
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
