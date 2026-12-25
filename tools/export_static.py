"""Save the hosted dashboard's data as files, so the dashboard can be built as a static site.

Read-only: sends GET requests to the public API and writes the answers to dashboard/public/data/,
mirroring the API's paths (/api/runs/<id> -> data/runs/<id>.json). `npm run build:static` in
dashboard/ then builds a site that reads those files. See docs/static-hosting.md.

What changes on the way:
  - only the fields the dashboard shows are kept (no LLM prompts, provenance or file inventories);
  - device, recording and Bluetooth IDs become left_foot, right_foot, hr_phone, session_<n>,
    coros_strap and other_bluetooth, as in the data release (tools/strip_identifiers.py).
Numbers are copied as they are. Nothing is written if a check still finds an identifier or secret.

Usage (from the repo root, Python 3.11 or later, no packages needed):
  python3 tools/export_static.py https://<API domain>
"""

import csv
import io
import json
import re
import shutil
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "dashboard/public/data"
SNAPSHOT = REPO / "dashboard/src/snapshot.json"  # the date shown on the site

ROLE_NAME = {"left": "left_foot", "right": "right_foot", "hr": "hr_phone"}
TABLES = ["rq3_runs", "rq4_models", "rq4_explanations", "rq5_streams", "rq5_push_sessions", "rq5_runs"]

# The fields the dashboard reads (dashboard/src/types.ts and the pages that use them).
RUN = ["id", "created_at", "started_at", "status", "pods", "rpe", "analysis_id", "analysis_source", "error",
       "upload_to_processed_s", "processing_s", "hr_files", "run_notes", "processed_at", "summary"]
FILE = ["id", "pod_id", "foot", "role", "mount", "original_name", "bytes", "crc32", "uploaded_at"]
ANALYSIS = ["contract", "run", "segments", "segmentation", "metrics", "figures"]
EXPLANATION = ["id", "created_at", "question_id", "analysis_id", "prompt_version", "question", "model",
               "model_requested", "text", "error", "latency_ms", "cost_usd", "rating"]
UPLOAD = ["id", "kind", "role", "received_at", "pod_id", "file_name", "bytes_received", "duration_ms",
          "throughput_kbps", "status_code", "result", "error", "run_id"]
TIMING = ["id", "created_at", "status", "pods", "processing_s", "upload_to_processed_s", "analysis_source", "error"]

# The tables write these with hyphens or underscores, and cut long ones short.
BLUETOOTH = re.compile(r"(bluetooth[-_](?:data[-_]hrs[-_])?)[0-9a-f]{8}[-_][0-9a-f_-]*", re.I)
FORBIDDEN = {
    "device or Bluetooth ID": re.compile(r"[0-9a-f]{8}[-_][0-9a-f]{4}[-_][0-9a-f]{2,4}", re.I),
    "email address": re.compile(r"[\w.+-]+@[\w-]+\.\w+"),
    "IP address": re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"),
    "location": re.compile(r"latitude|longitude|\"lat\"|\"lon\"", re.I),
    "secret": re.compile(r"authorization|bearer |api_key|phone_keys|\bsk-|user_[A-Za-z0-9]{12}", re.I),
    "local path": re.compile(r"/Users/|/home/|/data/raw"),
}


def pick(d: dict, keys: list[str]) -> dict:
    return {k: d[k] for k in keys if k in d}


def id_names(sessions: list[dict], streams: list[dict]) -> dict[str, str]:
    """Real device and recording IDs, whole and as the 8-character prefix the server shows, to names."""
    names: dict[str, str] = {}
    pairs = [(s["phone"], s["device_id"], s["session_id"]) for s in sessions]
    pairs += [(s["phone"], *s["stream_id"].removeprefix("st_").split("_", 1)) for s in streams]
    for phone, device, session in pairs:
        name = ROLE_NAME.get(phone, phone)
        if names.setdefault(device, name) != name:
            sys.exit(f"one device was used as both {names[device]} and {name}: decide how to name it first")
        names.setdefault(session, f"session_{sum(n.startswith('session_') for n in names.values()) + 1}")
    return names


def clean(value, names: dict[str, str]):
    """The same value with every known identifier replaced, in keys and in text."""
    if isinstance(value, dict):
        return {clean(k, names): clean(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v, names) for v in value]
    if not isinstance(value, str):
        return value
    for real, name in names.items():
        value = value.replace(real, name)
        value = re.sub(rf"\b{re.escape(real[:8])}\b", name, value)
    return BLUETOOTH.sub(lambda m: m[1] + ("coros_strap" if "hrs" in m[1] else "other_bluetooth"), value)


def run_detail(d: dict) -> dict:
    doc = d["analysis"]
    if doc:
        a = doc["analysis"]
        doc = {**pick(doc, ["id", "created_at", "source"]), "analysis": {
            **pick(a, ANALYSIS),
            "quality": {"streams": (a.get("quality") or {}).get("streams")},
            "llm_input": {} if a.get("llm_input") else None,  # the page only asks whether there is one
        }}
    explanations = []
    for e in d["explanations"]:
        kept = pick(e, EXPLANATION)
        if e.get("number_check"):
            kept["number_check"] = pick(e["number_check"], ["total", "unmatched", "rounded"])
        explanations.append(kept)
    return {"run": pick(d["run"], RUN), "pod_files": [pick(f, FILE) for f in d["pod_files"]],
            "hr_files": [pick(f, FILE) for f in d["hr_files"]], "analysis": doc, "explanations": explanations}


def to_csv(rows: list[dict]) -> str:
    """Same format as the server's exports (server/app/routes/evaluation.py)."""
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return buf.getvalue()


def main(base: str) -> None:
    def get(path: str):
        with urllib.request.urlopen(f"{base.rstrip('/')}/api/{path}", timeout=90) as r:
            return json.load(r)

    tables = {t: get(f"eval/tables/{t}") for t in TABLES}
    names = id_names(tables["rq5_push_sessions"], tables["rq5_streams"])
    runs = get("runs?limit=1000")
    data = {"runs": [pick(r, RUN) for r in runs],
            "eval/summary": get("eval/summary"),
            "eval/uploads": [pick(u, UPLOAD) for u in get("eval/uploads?limit=100000")],
            "eval/runs": [pick(t, TIMING) for t in get("eval/runs")]}
    data |= {f"runs/{r['id']}": run_detail(get(f"runs/{r['id']}")) for r in runs}
    data |= {f"eval/tables/{t}": rows for t, rows in tables.items()}

    files = {}
    for path, value in data.items():
        value = clean(value, names)
        files[f"{path}.json"] = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        if path.startswith("eval/tables/"):
            files[f"{path}.csv"] = to_csv(value)

    problems = [f"{path}: {what}" for path, text in files.items() for what, rx in FORBIDDEN.items() if rx.search(text)]
    problems += [f"{path}: known ID" for path, text in files.items() if any(real[:8] in text for real in names)]
    if problems:
        sys.exit("Nothing written. Found:\n  " + "\n  ".join(problems))

    shutil.rmtree(OUT, ignore_errors=True)
    for path, text in files.items():
        (OUT / path).parent.mkdir(parents=True, exist_ok=True)
        (OUT / path).write_text(text, encoding="utf-8")
    SNAPSHOT.write_text(json.dumps({"saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n")
    print(f"{len(runs)} runs, {len(files)} files, {sum(len(t.encode()) for t in files.values()) / 1000:.0f} KB in {OUT}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
