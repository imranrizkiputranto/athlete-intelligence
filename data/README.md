# data/

Everything in this folder except this file is git-ignored.

- `raw/`: files copied off the pods (binary logs) and Sensor Logger exports. Never edited.
- `interim/`: decoded and aligned tables produced by `analysis/`.
- `processed/`: per-step and per-run features used by the coach.

Raw IMU logs and personal health data (heart rate, sleep, HRV) are not committed. If a subset is published for the report (reproducibility), it will be chosen explicitly, documented in `docs/worklog.md`, and stripped of anything personal beyond what the report needs.
