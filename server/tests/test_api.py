"""API tests against the local MongoDB (docker compose up -d), using a throwaway database.

    uv run pytest
"""

import os
import struct
import tempfile
import zlib

os.environ["MONGO_DB"] = "runpod_test"
os.environ["POD_KEYS"] = "pod1:key-one,pod2:key-two"
os.environ["PIPELINE_MODE"] = "fixture"
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="runpod-test-")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pymongo import MongoClient  # noqa: E402

from app.llm import check_numbers  # noqa: E402
from app.main import app  # noqa: E402


def run_file(pod_id: str, run_number: int, start_unix: int, n: int = 500) -> bytes:
    """A v2 pod file: 64-byte header (pod-data-file.md 4.1) + n 16-byte records."""
    head = struct.pack("<4sHHHHHHIII", b"RPOD", 2, 16, 500, 8330, 488, run_number, 70000, 0, start_unix)
    head += pod_id.encode().ljust(12, b"\0") + b"pod_logger test".ljust(24, b"\0")
    assert len(head) == 64
    recs = b"".join(struct.pack("<I6h", i * 2000, 1, 2, 3, 4, 5, 2048) for i in range(n))
    return head + recs


def put(client, pod, name, body, key, crc=None):
    crc = crc or f"{zlib.crc32(body) & 0xFFFFFFFF:08x}"
    return client.put(f"/upload/{pod}/{name}", content=body,
                      headers={"X-Pod-Key": key, "X-CRC32": crc, "Content-Type": "application/octet-stream"})


@pytest.fixture(scope="module")
def client():
    MongoClient(os.environ.get("MONGO_URL", "mongodb://127.0.0.1:27017")).drop_database("runpod_test")
    with TestClient(app) as c:
        yield c


def test_health(client):
    assert client.get("/").json()["ok"] is True


def test_bad_key_and_path(client):
    body = run_file("pod1", 1, 0)
    assert put(client, "pod1", "RUN0001.BIN", body, "wrong").status_code == 401
    assert put(client, "pod9", "RUN0001.BIN", body, "key-one").status_code == 401
    assert put(client, "pod1", "notes.txt", body, "key-one").status_code == 400


def test_crc_mismatch(client):
    r = put(client, "pod1", "RUN0002.BIN", run_file("pod1", 2, 0), "key-one", crc="00000000")
    assert r.status_code == 422 and r.json()["ok"] is False


def test_upload_group_process_duplicate(client):
    t = 1_794_560_000
    left, right = run_file("pod1", 3, t), run_file("pod2", 7, t + 4)
    r1 = put(client, "pod1", "RUN0003.BIN", left, "key-one")
    assert r1.status_code == 200
    crc = f"{zlib.crc32(left) & 0xFFFFFFFF:08x}"
    assert crc in r1.text  # the firmware's success check
    r2 = put(client, "pod2", "RUN0007.BIN", right, "key-two")
    assert r2.json()["run_id"] == r1.json()["run_id"]  # grouped by start time

    dup = put(client, "pod1", "RUN0003.BIN", left, "key-one")
    assert dup.status_code == 200 and dup.json()["duplicate"] is True and crc in dup.text

    detail = client.get(f"/api/runs/{r1.json()['run_id']}").json()
    assert detail["run"]["status"] == "processed"
    assert sorted(detail["run"]["pods"]) == ["pod1", "pod2"]
    assert detail["analysis"]["source"] == "fixture"
    assert detail["run"]["upload_to_processed_s"] >= 0


def test_no_clock_makes_new_run_and_move(client):
    a = put(client, "pod1", "RUN0010.BIN", run_file("pod1", 10, 0, 50), "key-one").json()
    b = put(client, "pod2", "RUN0011.BIN", run_file("pod2", 11, 0, 50), "key-two").json()
    assert a["run_id"] != b["run_id"]
    r = client.patch(f"/api/files/{b['file_id']}", json={"run_id": a["run_id"]})
    assert r.status_code == 200
    assert sorted(client.get(f"/api/runs/{a['run_id']}").json()["run"]["pods"]) == ["pod1", "pod2"]


def test_rpe_and_hr(client):
    run_id = put(client, "pod1", "RUN0020.BIN", run_file("pod1", 20, 1_794_600_000, 50), "key-one").json()["run_id"]
    r = client.put(f"/api/runs/{run_id}/rpe", json={"rpe": 6, "duration_min": 30, "note": "felt ok"})
    assert r.json()["session_load"] == 180
    assert client.put(f"/api/runs/{run_id}/rpe", json={"rpe": 11}).status_code == 422
    r = client.post(f"/api/runs/{run_id}/hr", files={"file": ("hr.csv", b"time,bpm\n0,120\n", "text/csv")})
    assert r.status_code == 200
    assert client.get(f"/api/runs/{run_id}").json()["hr_files"][0]["bytes"] == 15


def test_eval_log_has_failures(client):
    results = {e["result"] for e in client.get("/api/eval/uploads").json()}
    assert {"saved", "duplicate", "rejected"} <= results


def test_explanation_without_key_is_503(client):
    run_id = client.get("/api/runs").json()[0]["id"]
    from app.config import settings
    settings.openrouter_api_key = ""
    assert client.post(f"/api/runs/{run_id}/explanations").status_code == 503


def test_check_numbers():
    analysis = {"metrics": [{"value": 252.0, "early": 247.0, "change_pct": 4.0}, {"value": 172.3}],
                "series": [{"t_s": [999]}]}
    c = check_numbers("Contact time rose from 247 ms to 252 ms (4.0%), cadence 172 steps/min, 999 and 5.5", analysis)
    by = {i["text"]: i["matched"] for i in c["numbers"]}
    assert by["247"] and by["252"] and by["4.0"] and by["172"]
    assert not by["999"]  # series are not sent to the model
    assert not by["5.5"]
    assert c["unmatched"] == 2


def test_check_numbers_reads_text_fields():
    analysis = {"run": {"start_utc": "2026-11-14T08:31:02Z"}, "metrics": [{"value": 252.0}]}
    c = check_numbers("Your run on 14/11/2026 at 08:31 averaged 252 ms; 77 is invented.", analysis)
    by = {i["text"]: i for i in c["numbers"]}
    assert by["2026"]["matched"] and by["08"]["matched"] and by["31"]["matched"]
    assert by["2026"]["json_path"] == "run.start_utc (text)"
    assert not by["77"]["matched"]


def test_eval_summary_and_questions(client):
    s = client.get("/api/eval/summary").json()
    assert s["uploads"]["attempts"] >= 1 and 0 <= s["uploads"]["success_rate"] <= 1
    assert s["latest_run"]["id"].startswith("run_")
    ids = [q["id"] for q in client.get("/api/questions").json()]
    assert "explain" in ids
    run_id = s["latest_run"]["id"]
    assert client.post(f"/api/runs/{run_id}/explanations", json={"question_id": "nope"}).status_code == 400


def test_runs_list_has_card_summary(client):
    processed = [r for r in client.get("/api/runs").json() if r["status"] == "processed"]
    s = processed[0]["summary"]
    assert s["source"] == "fixture" and s["duration_s"] == 1800.0
    assert len(s["metrics"]) == 4 and 0 < len(s["spark"]["values"]) <= 61
