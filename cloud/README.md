# cloud/ (placeholder)

The local server is in `../server/` (13 Nov 2026). This folder is for online hosting only, which is optional and not started. The cloud provider is not decided:

- Option A: all on Railway (Python API, MongoDB from Railway's template with backups on, Railway S3-compatible bucket).
- Option B: Railway API + MongoDB Atlas free cluster + Railway bucket.

Rule for both: raw 500 Hz IMU files live in the bucket as files, never as database documents. MongoDB holds records (sessions, per-step metrics, nightly recovery, weather, effort, recommendations).

No accounts are created and nothing is deployed until Imran approves it.
