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

Stages built (pipeline 0.4.1, 14 Nov 2026): 1 readers, 2 quality, 3 sync (`sync.py`), 4 running mask, cadence and segments (`cadence.py`, `segments.py`), 5 gait events after Falbriard et al. 2018 (`gait.py`; tested on synthetic pod data only), 6 metrics (`metrics.py`), 7 findings and `llm_input` (`findings.py`). Also: foot pitch angles (MSDI, Falbriard 2020), contact time vs HR cross-correlation (`relationships.py`), across-run table (`python3 -m runpod compare`, `compare.py`), run-notes template `config/run_notes.example.json`. Remaining work: `docs/analysis-design.md` section 6.

## Run

From this folder (Python 3.11; versions in `requirements.txt`):

```bash
python3 -m runpod run "<Sensor Logger export folder, its .zip, or a run folder>" --rpe 6 --phone-position "thigh pocket (compression tights)"
```

Writes `../data/processed/runs/<run_id>/<run_id>.analysis.json` (git-ignored) and prints a quality summary. Raw folders are only read. Options: `--notes run_notes.json`, `--run-id`, `--config`, `--out`.

## Test

```bash
python3 -m pytest tests -q
```

Real-run tests read the Sensor Logger exports from `RUNPOD_RAW` (default: the Cowork OS project `data/raw` folder) and are skipped if it is missing. Raw data and outputs are never committed: they contain personal health data.
