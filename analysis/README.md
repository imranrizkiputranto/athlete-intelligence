# analysis/ (Python)

Not started. Planned contents:

- `runpod/`: importable package (decode pod binary logs, align pods and phone with the sync jumps, step-event detection from gyroscope pitch angular velocity, gait metrics, heart-rate drift, readiness, coach rules).
- `notebooks/`: exploratory notebooks that call the package; results that go in the report are produced by scripts, not by hand.

Data paths come from a local config, never hard-coded to a personal folder. Raw data lives in `../data/` (git-ignored).
