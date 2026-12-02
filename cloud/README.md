# cloud/ (hosting)

Decided 25 Nov (project log, Decisions): **everything on Railway**, one project, Trial first and Hobby before the first real laced-in run. **On Hobby since 27 Nov.** Built in CTI-14 (27 Nov). The server code is in `../server/`; this file says how it is hosted.

## What runs where

The whole Railway project is defined in code: `.railway/railway.ts` (Railway "Infrastructure as Code", TypeScript, package `railway` pinned in `.railway/package.json`). It replaced `railway.json` ("Config as Code"), which the Railway CLI says stops being read on 2026-12-01 and which new services cannot use.

| Railway resource | What | In `.railway/railway.ts` |
| :--- | :--- | :--- |
| `MongoDB` | Railway's MongoDB template (`mongo:8`, single node, region `iad`) with volume `mongodb-volume` (1 GB) | Pulled from Railway with `railway config pull` |
| `api` | `server/` built from GitHub `imranrizkiputranto/running-pod`, branch `main`, with `server/Dockerfile` and the repo root as build context (the server runs the Pipeline from `analysis/` in-process); health check `/`; restart on failure (5 retries) | Added 27 Nov |
| `api-data` | Volume mounted on `api` at `/data` (raw push batches, uploaded exports); 3 GB | Added 27 Nov |
| `dashboard` | The React dashboard, built from `dashboard/Dockerfile` (Node build, then Caddy serving the static files), read-only for visitors; rebuilds only on `dashboard/**` changes, so it never restarts the API; about 13 MB of memory in a local check | Added 2 Dec |

Every push to `main` that touches `server/`, `analysis/runpod/`, `analysis/config/` or `.railway/` redeploys the API (`watchPatterns`). Dashboard-only changes do not. Railway does not read `.railway/` on deploy: changes to the file take effect through `railway config plan` and `railway config apply`.

Variables are managed by the file. Plain values (`MONGO_DB`, `PIPELINE_MODE`) and the reference to MongoDB's `MONGO_URL` are written in it; secrets (`PHONE_KEYS`, `API_KEY`, `OPENROUTER_API_KEY`) are `preserve()`, so their values live only in the Railway dashboard. A variable added in the dashboard but missing from the file is removed by the next apply.

Phones reach the API over HTTPS at its Railway domain: Sensor Logger HTTP Push posts to `https://<domain>/ingest` with the phone's key in the Auth Header (see `server/README.md`, "Streaming ingest").

## Set-up and changes (Imran: account, logins and secret values are never handled by an agent)

1. Railway CLI 4.x is too old for `railway config`; install the current one with `npm install -g @railway/cli`.
2. `railway login`, then `railway link` (workspace, project `running-pod`, environment `production`; skip the service question).
3. `cd .railway && npm install` (the `railway` package the file imports).
4. `railway config plan`: read the plan; stop if it shows anything to destroy.
5. `railway config apply`.
6. In the dashboard, on the `api` service: set `PHONE_KEYS` = `left:<key>,right:<key>,hr:<key>` and `API_KEY` = `<key>` (each key from `openssl rand -hex 16`; `API_KEY` locks `/api`, which holds health data, until the dashboard login, CTI-19), optionally `OPENROUTER_API_KEY`; then Networking, generate a public domain (generated domains are not kept in the file).
7. Health check: `https://<domain>/` returns `{"ok": true, ...}`.

**Hosted dashboard (2 Dec):** after `railway config apply` creates the `dashboard` service, generate its domain under Networking (and rename it, e.g. `running-pod`), then set `CORS_ORIGINS` on the `api` service to `https://<dashboard domain>` so browsers may call the API from it, and redeploy the API. The dashboard's build variables are in the file: `VITE_API_BASE` (the API's URL; change it there if the API's domain changes) and `VITE_READ_ONLY=true`.

**What is public on the hosted dashboard (Imran's decision, 2 Dec; to be taken down after marking):** every run, its analysis, overview and charts, the evaluation tables and the system log, i.e. the runner's heart rate, RPE, run times and name, and the LLM's text about them. Visitors may ask follow-up questions (at most `PUBLIC_QUESTIONS_PER_HOUR` = 20 model calls an hour across the server). Every other change (RPE, notes, uploads, re-analysis, regenerate, ratings, deletes, regroup) needs `API_KEY`; the owner makes them from the local dashboard, whose dev proxy adds the key. A real deployment would need the login in CTI-19.

## Limits that matter (Railway docs, read 27 Nov)

| | Trial | Hobby |
| :--- | :--- | :--- |
| Volume per service | 0.5 GB | 5 GB |
| RAM per service | 1 GB | more (check plan page) |
| Credit | one-time $5 | $5 a month included |

Measured locally in a container capped at 1 GB (27 Nov): analysing the 22 Nov Foot Run (three phones, 31 min) peaked at 596 MiB, so the Pipeline fits Trial's RAM with some margin.

Storage per run (estimate from the 26 Nov home push test, worklog): about 6.3 MB/min raw for three phones with only the streams the Pipeline reads, about 1.7 MB/min gzipped, so about 67 MB per 40 min run on the volume. Trial's 0.5 GB holds about 7 streamed runs (fewer if export zips are also uploaded, 45 to 150 MB per run); Hobby's 5 GB about 70. Decision: Railway volume, no Cloudflare R2 for now.

**Why Hobby came early (27 Nov):** the first deploy on Trial crashed at startup. MongoDB refuses to build indexes with less than 500 MB free (its default `indexBuildMinAvailableDiskSpaceMB`), but its own Trial volume was 500 MB in total with about 223 MiB free; the API created its indexes at startup, so it crashed and the health check never answered. Imran upgraded to Hobby; the volumes are now MongoDB 1 GB and `api-data` 3 GB (`.railway/railway.ts`), and the server now logs a warning and keeps running if index creation fails.

Sources (read 27 Nov): docs.railway.com/infrastructure-as-code and its reference; type definitions of the `railway` package 3.19.1 (`build.dockerfilePath`, `build.watchPatterns`, `deploy.healthcheckPath`, `deploy.restartPolicyType`); docs.railway.com/reference/volumes (volume sizes per plan).
