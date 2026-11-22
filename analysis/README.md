# analysis/ (Python)

The Pipeline: raw run files in, one analysis JSON per run out (`docs/contracts/analysis-output.md`). Design and methods: `docs/analysis-design.md`.

| Path | What | Owner |
| :--- | :--- | :--- |
| `runpod/decode.py` | Pod binary run file to samples table | Firmware thread |
| `runpod/readers/` | Sensor Logger export (folder or .zip, unpacked safely), lone HR CSV and pod files to `Stream`s with units | Pipeline thread |
| `runpod/quality.py` | Rate, gaps, samples lost, clipping, flat-lines, HR range | Pipeline thread |
| `runpod/pipeline.py` | `analyse_run(...)`, the entry point the server calls; builds the JSON | Pipeline thread |
| `runpod/__main__.py` | Command line | Pipeline thread |
| `config/pipeline.toml` | Every threshold and setting; its SHA-256 goes into each output | Pipeline thread |
| `tests/` | pytest; synthetic data with known answers, plus the real phone runs if present | Pipeline thread |

Stages built (pipeline 0.5.0, 22 Nov 2026): 1 readers, 2 quality, 3 sync (`sync.py`), 4 running mask, cadence and segments (`cadence.py`, `segments.py`), 5 gait events after Falbriard et al. 2018 (`gait.py`; tested on synthetic pod data only), 6 metrics (`metrics.py`), 7 findings and `llm_input` (`findings.py`). Also: foot pitch angles (MSDI, Falbriard 2020), contact time vs HR cross-correlation (`relationships.py`), across-run table (`uv run --with-requirements requirements.txt python -m runpod compare`, `compare.py`), run-notes template `config/run_notes.example.json`. Remaining work: `docs/analysis-design.md` section 6.

## Run

From this folder (Python 3.11; versions in `requirements.txt`):

```bash
uv run --with-requirements requirements.txt python -m runpod run "<Sensor Logger export folder, its .zip, or a run folder>" --rpe 6 --phone-position "thigh pocket (compression tights)"
```

Writes `../data/processed/runs/<run_id>/<run_id>.analysis.json` (git-ignored) and prints a quality summary. Raw folders are only read. Options: `--notes run_notes.json`, `--run-id`, `--config`, `--out`.

## Test

```bash
uv run --with-requirements requirements.txt python -m pytest tests -q
```

Real-run tests read the Sensor Logger exports from `RUNPOD_RAW` (default: the Cowork OS project `data/raw` folder) and are skipped if it is missing. Raw data and outputs are never committed: they contain personal health data.

## Foot phones as a pod fallback (0.5.0)

Two phones strapped to the feet (Sensor Logger: Accelerometer, Gravity, Gyroscope) can stand in for the pods; the HR phone's export goes in `hr_files` as before:

```python
analyse_run(
    pod_files=[{"path": "<Left Pod export folder or zip>", "foot": "L", "pod_id": "phoneL", "forward_axis": "+y"},
               {"path": "<Right Pod export folder or zip>", "foot": "R", "pod_id": "phoneR", "forward_axis": "+y"}],
    hr_files=["<HRM export folder or zip>"], run_notes={...})
```

`forward_axis` is the phone axis pointing to the toes (`+y` = the phone's top edge towards the toes). iOS acceleration is converted to the pods' sign convention (+g on the axis pointing up) by the reader. Contact times from phones carry the caveat `ct_low_rate` (about 100 Hz, method validated at 500 Hz); see `docs/worklog.md` (22 Nov) for what was validated on real runs and what was not.

