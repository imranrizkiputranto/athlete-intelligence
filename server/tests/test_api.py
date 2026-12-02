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
os.environ["STREAM_SWEEP_S"] = "0"  # no background sweep; test_streams.py calls it
os.environ["AUTO_OVERVIEW"] = "false"  # never call OpenRouter from tests (server/.env may hold a key)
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
    assert detail["analysis"]["analysis"]["contract"] == "analysis-output v0.1"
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


def test_check_numbers_uses_llm_input_only():
    analysis = {"llm_input": {"findings": [{"id": "F2", "text": "Heart rate was 7.2 bpm higher: 155 vs 148 bpm.",
                                            "metric_ids": ["hr_mean_bpm.seg43.both"]}],
                              "metrics": [{"id": "cadence_spm.whole.both", "value": 171.7, "ci95": [170.9, 172.4]}]},
                "figures": {"hr_bpm": {"values": [999]}}}
    c = check_numbers("HR rose 7.2 bpm (148 to 155); cadence 171.7, rounded 172, invented 999 and 43.", analysis)
    by = {i["text"]: i for i in c["numbers"]}
    assert by["7.2"]["matched"] and by["148"]["matched"] and by["171.7"]["matched"]
    assert by["172"]["matched"] and by["172"]["rounded"]          # rounding breaks the rule, but is not invented
    assert not by["999"]["matched"]                                # figures are never sent
    assert not by["43"]["matched"]                                 # "seg43" is an identifier, not a number
    assert c["unmatched"] == 2 and c["rounded"] == 1


def test_check_numbers_reads_text_fields():
    analysis = {"llm_input": {"run": {"date_local": "2026-11-14"}, "metrics": [{"value": 252.0}]}}
    c = check_numbers("Your run on 14/11/2026 averaged 252 ms; 77 is invented.", analysis)
    by = {i["text"]: i for i in c["numbers"]}
    assert by["2026"]["matched"] and by["14"]["matched"]
    assert by["2026"]["json_path"] == "run.date_local (text)"
    assert not by["77"]["matched"]


def test_llm_needs_llm_input():
    from app.llm import NoLlmInput, build_messages
    with pytest.raises(NoLlmInput):
        build_messages({"contract": "analysis-output v0.1", "llm_input": None})
    msgs = build_messages({"llm_input": {"findings": []}, "figures": {"hr_bpm": [1, 2]}})
    assert "figures" not in msgs[1]["content"] and "hr_bpm" not in msgs[1]["content"]


def test_unknown_contract_rejected():
    from app.pipeline import UnknownContract, check_contract
    check_contract({"contract": "analysis-output v0.1"})
    with pytest.raises(UnknownContract):
        check_contract({"contract": "analysis-output v9"})


def test_run_notes_reach_the_pipeline(client):
    run_id = client.post("/api/runs").json()["run_id"]
    notes = {"session_type": "threshold 2x15", "surface": "treadmill", "phone_position": "right thigh pocket",
             "speed_schedule": [{"from_min": 0, "to_min": 7.5, "speed_kmh": 7.2}], "notes": "felt strong"}
    assert client.put(f"/api/runs/{run_id}/notes", json=notes).status_code == 200
    bad = {**notes, "speed_schedule": [{"from_min": 5, "to_min": 2, "speed_kmh": 7}]}
    assert client.put(f"/api/runs/{run_id}/notes", json=bad).status_code == 422
    client.put(f"/api/runs/{run_id}/rpe", json={"rpe": 6, "duration_min": 30})
    from app.pipeline import run_notes
    run = client.get(f"/api/runs/{run_id}").json()["run"]
    sent = run_notes(run)
    assert sent["rpe"] == 6 and sent["session_type"] == "threshold 2x15"
    assert sent["speed_schedule"][0]["speed_kmh"] == 7.2


def test_pod_feet_from_config():
    from app.pipeline import pod_foot
    assert pod_foot({"pod_id": "pod1", "header": {"version": 2}}) == "R"
    assert pod_foot({"pod_id": "pod2", "header": {"version": 3, "foot": "L"}}) == "L"
    assert pod_foot({"pod_id": "pod9", "header": {}}) is None


def test_hr_limit_is_200_mb():
    from app.config import settings
    assert settings.max_hr_bytes == 200 * 1024 * 1024


def test_eval_summary_and_questions(client):
    s = client.get("/api/eval/summary").json()
    assert s["uploads"]["attempts"] >= 1 and 0 <= s["uploads"]["success_rate"] <= 1
    assert s["latest_run"]["id"].startswith("run_")
    ids = [q["id"] for q in client.get("/api/questions").json()]
    assert "overview" in ids
    run_id = s["latest_run"]["id"]
    assert client.post(f"/api/runs/{run_id}/explanations", json={"question_id": "nope"}).status_code == 400


def test_runs_list_has_card_summary(client):
    processed = [r for r in client.get("/api/runs").json() if r["status"] == "processed" and r["summary"]]
    s = processed[0]["summary"]
    assert s["source"] == "fixture" and s["duration_min"] == 30.0 and s["contract"] == "analysis-output v0.1"
    assert [m["id"] for m in s["headline"]][0] == "cadence_spm.whole.both"
    assert s["top_finding"]["id"] == "F1" and len(s["changes"]) == 4
    assert s["spark"]["id"] == "contact_time_ms_left" and 0 < len(s["spark"]["values"]) <= 200


def test_eval_tables_and_csv(client):
    rq3 = client.get("/api/eval/tables/rq3_runs").json()
    assert rq3 and rq3[0]["movement_source"] in ("phone", "foot pods") and "session_load_au" in rq3[0]
    from app.routes.evaluation import RQ3_COLUMNS
    assert [c for c, _, _ in RQ3_COLUMNS] == [k for k in rq3[0] if k not in ("run_id", "analysis_source")]
    for name in ("rq4_models", "rq4_explanations", "rq5_uploads", "rq5_runs"):
        assert client.get(f"/api/eval/tables/{name}").status_code == 200
    up = client.get("/api/eval/tables/rq5_uploads").json()
    assert any(r["result"] not in ("saved", "duplicate") for r in up)  # failures stay in the export
    r = client.get("/api/eval/tables/rq5_runs.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    assert r.text.splitlines()[0].startswith("run_id,created_at,status")
    assert client.get("/api/eval/tables/nope.csv").status_code == 404


def test_rq3_columns_match_pipeline():
    import sys
    from app.config import REPO_ROOT
    sys.path.insert(0, str(REPO_ROOT / "analysis"))
    from runpod.compare import COLUMNS
    from app.routes.evaluation import RQ3_COLUMNS
    assert RQ3_COLUMNS == COLUMNS


def test_reanalysis_keeps_upload_to_result(client):
    import time
    run = next(r for r in client.get("/api/eval/tables/rq5_runs").json() if r["status"] == "processed")
    before = run["upload_to_processed_s"]
    time.sleep(1.2)
    client.post(f"/api/runs/{run['run_id']}/process")
    after = next(r for r in client.get("/api/eval/tables/rq5_runs").json() if r["run_id"] == run["run_id"])
    assert after["upload_to_processed_s"] == before


def test_short_upload_is_incomplete_not_rejected(client):
    """A sync cut short by the button (pod_logger v0.2) arrives with fewer bytes than announced."""
    body = run_file("pod1", 7, 0)
    crc = f"{zlib.crc32(body) & 0xFFFFFFFF:08x}"
    r = client.put("/upload/pod1/RUN0007.BIN", content=body[:500],
                   headers={"X-Pod-Key": "key-one", "X-CRC32": crc, "Content-Length": str(len(body)),
                            "X-Pod-Fw": "pod_logger 0.2", "X-Pod-Rssi": "-61", "X-Pod-Vbat": "3.912"})
    assert r.status_code == 422 and r.json()["ok"] is False
    ev = client.get("/api/eval/uploads").json()[0]
    assert ev["file_name"] == "RUN0007.BIN" and ev["result"] == "incomplete"
    assert ev["pod_fw"] == "pod_logger 0.2" and ev["pod_rssi_dbm"] == -61 and ev["pod_vbat_v"] == 3.912
    s = client.get("/api/eval/summary").json()["uploads"]
    assert s["incomplete"] >= 1 and s["accepted"] + s["incomplete"] + s["rejected"] == s["attempts"]
    # the full file at the next sync is saved normally
    assert put(client, "pod1", "RUN0007.BIN", body, "key-one").json()["ok"] is True


def test_roles_map_to_pipeline_inputs():
    from app.roles import pipeline_inputs
    files = [{"path": "/x/hr.zip", "role": "hr"}, {"path": "/x/r.zip", "role": "right"},
             {"path": "/x/l.zip", "role": "left"}, {"path": "/x/old.zip"}]
    pods, hr = pipeline_inputs(files)
    assert [(p["foot"], p["pod_id"], p["forward_axis"]) for p in pods] == [("L", "phoneL", "+y"), ("R", "phoneR", "+y")]
    assert pods[0]["position"] == "left foot (phone in armband)"
    assert [h["path"] for h in hr] == ["/x/hr.zip", "/x/old.zip"]   # no role = HR phone (before 26 Nov)


def test_three_slot_upload_and_replace(client):
    run_id = client.post("/api/runs").json()["run_id"]
    def up(role, name, body=b"PK\x03\x04 fake"):
        return client.post(f"/api/runs/{run_id}/phones/{role}", files={"file": (name, body)})
    assert up("left", "Left.zip").json()["role"] == "left"
    assert up("right", "Right.zip").status_code == 200
    assert up("hr", "HRM.zip").status_code == 200
    assert up("left", "left.csv").status_code == 400          # foot slots take export zips only
    assert up("knee", "x.zip").status_code == 404
    again = up("left", "Left2.zip").json()                     # replaces the left slot
    assert len(again["replaced"]) == 1
    files = client.get(f"/api/runs/{run_id}").json()["hr_files"]
    assert sorted((f["role"], f["original_name"]) for f in files) == [("hr", "HRM.zip"), ("left", "Left2.zip"),
                                                                      ("right", "Right.zip")]


def test_analyse_sends_foot_phones_as_pod_files(monkeypatch):
    import json as _json
    import sys
    import types
    from app import pipeline
    from app.config import settings
    seen = {}

    def fake_analyse_run(**kw):
        seen.update(kw)
        return _json.loads(pipeline.FIXTURE.read_text())

    pkg, mod = types.ModuleType("runpod"), types.ModuleType("runpod.pipeline")
    mod.analyse_run = fake_analyse_run
    monkeypatch.setitem(sys.modules, "runpod", pkg)
    monkeypatch.setitem(sys.modules, "runpod.pipeline", mod)
    monkeypatch.setattr(settings, "pipeline_mode", "runpod")
    run = {"_id": "run_x", "run_notes": {"session_type": "foot run"}}
    files = [{"path": "/d/L.zip", "role": "left"}, {"path": "/d/R.zip", "role": "right"},
             {"path": "/d/H.zip", "role": "hr"}]
    _, source = pipeline.analyse(run, [], files)
    assert source == "runpod"
    assert [(p["foot"], p["path"]) for p in seen["pod_files"]] == [("L", "/d/L.zip"), ("R", "/d/R.zip")]
    assert seen["hr_files"] == [{"path": "/d/H.zip"}] and seen["run_id"] == "run_x"


def test_stale_analysis_is_dropped(client, monkeypatch):
    """An analysis whose inputs changed while it ran (another slot uploaded) is not stored."""
    from app import services
    db = MongoClient(os.environ.get("MONGO_URL", "mongodb://127.0.0.1:27017"))["runpod_test"]
    run_id = client.post("/api/runs").json()["run_id"]
    real = services.pipeline.analyse
    calls = []

    def analyse_then_second_upload(run, pods, hrs, history=None):
        calls.append(len(hrs))
        if len(calls) == 1:  # a second phone lands while the first analysis runs
            db.hr_files.insert_one({"_id": "hr_late", "run_id": run_id, "role": "right", "path": "/x/R.zip",
                                    "original_name": "R.zip", "bytes": 1})
        return real(run, pods, hrs, history)

    monkeypatch.setattr(services.pipeline, "analyse", analyse_then_second_upload)
    client.post(f"/api/runs/{run_id}/phones/left", files={"file": ("L.zip", b"PK fake")})
    assert calls == [1]
    assert client.get(f"/api/runs/{run_id}").json()["run"].get("analysis_id") is None   # dropped
    client.post(f"/api/runs/{run_id}/process")
    assert calls == [1, 2]
    doc = client.get(f"/api/runs/{run_id}").json()
    assert doc["run"]["status"] == "processed" and len(doc["analysis"]["inputs"]["hr_files"]) == 2


def test_shin_mount_changes_position(client):
    from app.roles import pipeline_inputs
    pods, _ = pipeline_inputs([{"path": "/x/l.zip", "role": "left", "mount": "shin"}])
    assert pods[0]["position"] == "left front shin (phone pointing down)"
    run_id = client.post("/api/runs").json()["run_id"]
    fid = client.post(f"/api/runs/{run_id}/phones/right?mount=shin",
                      files={"file": ("R.zip", b"PK fake")}).json()["file_id"]
    assert client.get(f"/api/runs/{run_id}").json()["hr_files"][0]["mount"] == "shin"
    assert client.patch(f"/api/files/{fid}/mount", json={"mount": "foot"}).json()["mount"] == "foot"
    assert client.patch(f"/api/files/{fid}/mount", json={"mount": "knee"}).status_code == 422


def test_notes_and_rpe_queue_an_analysis_when_files_exist(client):
    """Saving RPE or notes before the first analysis finished must still lead to a fresh one."""
    db = MongoClient(os.environ.get("MONGO_URL", "mongodb://127.0.0.1:27017"))["runpod_test"]
    run_id = client.post("/api/runs").json()["run_id"]
    db.hr_files.insert_one({"_id": "hr_q1", "run_id": run_id, "role": "hr", "path": "/x/H.zip",
                            "original_name": "H.zip", "bytes": 1})
    client.put(f"/api/runs/{run_id}/rpe", json={"rpe": 5, "duration_min": 20})
    assert client.get(f"/api/runs/{run_id}").json()["run"]["status"] == "processed"


def test_moving_a_foot_phone_keeps_one_per_slot(client):
    a = client.post("/api/runs").json()["run_id"]
    b = client.post("/api/runs").json()["run_id"]
    client.post(f"/api/runs/{a}/phones/left", files={"file": ("L_a.zip", b"PK fake")})
    fid = client.post(f"/api/runs/{b}/phones/left", files={"file": ("L_b.zip", b"PK fake")}).json()["file_id"]
    client.patch(f"/api/files/{fid}", json={"run_id": a})
    lefts = [f for f in client.get(f"/api/runs/{a}").json()["hr_files"] if f["role"] == "left"]
    assert [f["original_name"] for f in lefts] == ["L_b.zip"]


# ---------------------------------------------------------------- streaming ingest (CTI-14)
def _batch(msg=0, device="dev-aaaa", session="sess-1", n=100, name="accelerometer"):
    t0 = 1795800000 * 10**9 + msg * 10**9
    return {"messageId": msg, "sessionId": session, "deviceId": device,
            "payload": [{"name": name, "time": t0 + k * 10**7, "values": {"x": 0.1, "y": 0.2, "z": 9.8}}
                        for k in range(n)]}


def test_ingest_rejects_bad_key(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "phone_keys", "left:key-left,hr:key-hr")
    assert client.post("/ingest", json=_batch()).status_code == 401
    assert client.post("/ingest", json=_batch(), headers={"Authorization": "nope"}).status_code == 401
    assert client.post("/ingest", json=_batch(), headers={"Authorization": "Bearer key-hrx"}).status_code == 401
    r = client.post("/ingest", json=_batch())
    assert r.json()["error"] == "bad key: no Authorization header received"
    r = client.post("/ingest", json=_batch(), headers={"Authorization": "x"})
    assert r.json()["error"] == "bad key: key not recognised"
    monkeypatch.setattr(settings, "phone_keys", "")
    assert "no PHONE_KEYS" in client.post("/ingest", json=_batch(), headers={"Authorization": "x"}).json()["error"]


def test_ingest_stores_gzip_and_logs(client, monkeypatch):
    import gzip
    import json as _json
    from pathlib import Path
    from app.config import settings
    monkeypatch.setattr(settings, "phone_keys", "left:key-left,hr:key-hr")
    db = MongoClient(os.environ.get("MONGO_URL", "mongodb://127.0.0.1:27017"))["runpod_test"]
    for i, auth in enumerate(["key-left", "Bearer key-left"]):     # both header forms
        r = client.post("/ingest", json=_batch(msg=i), headers={"Authorization": auth})
        assert r.status_code == 200 and r.json() == {"ok": True}
    # a gzip-encoded body is accepted too
    body = gzip.compress(_json.dumps(_batch(msg=2, device="dev-bbbb")).encode())
    r = client.post("/ingest", content=body, headers={"Authorization": "key-hr", "Content-Encoding": "gzip",
                                                      "Content-Type": "application/json"})
    assert r.status_code == 200
    rows = list(db.ingest_batches.find({"result": "saved"}).sort("message_id", 1))
    assert [(x["phone"], x["device_id"], x["message_id"]) for x in rows] == [
        ("left", "dev-aaaa", 0), ("left", "dev-aaaa", 1), ("hr", "dev-bbbb", 2)]
    first = rows[0]
    assert first["samples"] == 100 and first["bytes_gzip"] < first["bytes_raw"]
    assert first["last_sample_ns"] - first["first_sample_ns"] == 99 * 10**7
    stored = Path(first["path"])
    assert stored.name == "000000.json.gz" and stored.parts[-3:-1] == ("dev-aaaa", "sess-1")
    assert _json.loads(gzip.decompress(stored.read_bytes()))["messageId"] == 0


def test_ingest_resend_keeps_both_and_rejects_non_json(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "phone_keys", "right:key-right")
    h = {"Authorization": "key-right"}
    assert client.post("/ingest", json=_batch(msg=5, device="dev-cccc"), headers=h).status_code == 200
    assert client.post("/ingest", json=_batch(msg=5, device="dev-cccc"), headers=h).status_code == 200
    db = MongoClient(os.environ.get("MONGO_URL", "mongodb://127.0.0.1:27017"))["runpod_test"]
    paths = [x["path"] for x in db.ingest_batches.find({"device_id": "dev-cccc"})]
    assert len(paths) == 2 and len(set(paths)) == 2
    assert client.post("/ingest", content=b"not json", headers=h).status_code == 400
    test_batch = _batch(msg=0, device="dev-cccc", session="sess-t", n=1, name="test")
    assert client.post("/ingest", json=test_batch, headers=h).status_code == 200
    assert db.ingest_batches.find_one({"session_id": "sess-t"})["test"] is True


def test_api_key_guard(client, monkeypatch):
    """Hosted and read-only for visitors (2 Dec): reads are public, changes need API_KEY, except
    follow-up questions, which are public but capped per hour."""
    from app.config import settings
    from app.routes import explain
    monkeypatch.setattr(settings, "api_key", "secret-api")
    assert client.get("/api/runs").status_code == 200                       # reading is public
    run_id = client.post("/api/runs", headers={"X-Api-Key": "secret-api"}).json()["run_id"]
    assert client.post("/api/runs").status_code == 401                      # creating needs the key
    assert client.post("/api/runs", headers={"X-Api-Key": "wrong"}).status_code == 401
    assert client.put(f"/api/runs/{run_id}/rpe", json={"rpe": 5}).status_code == 401
    assert client.delete(f"/api/runs/{run_id}").status_code == 401
    assert client.post(f"/api/runs/{run_id}/process").status_code == 401
    assert client.post("/api/streams/sweep").status_code == 401

    # Follow-ups are open (this run has no analysis yet, so the route itself answers 409), the
    # overview is not, and visitors share a cap per hour.
    monkeypatch.setattr(explain, "_public_calls", explain.deque())
    monkeypatch.setattr(settings, "public_questions_per_hour", 2)
    ask = lambda q, **h: client.post(f"/api/runs/{run_id}/explanations", json={"question_id": q}, headers=h)  # noqa: E731
    assert ask("late_change").status_code == 409
    assert ask("overview").status_code == 401
    assert ask("next_session").status_code == 409
    assert ask("late_change").status_code == 429                            # third public call this hour
    assert ask("late_change", **{"X-Api-Key": "secret-api"}).status_code == 409   # the key holder is not capped

    assert client.get("/").status_code == 200                      # health check stays open
    monkeypatch.setattr(settings, "phone_keys", "hr:key-hr")         # ingest keeps its own key
    r = client.post("/ingest", json=_batch(msg=9, device="dev-g"), headers={"Authorization": "key-hr"})
    assert r.status_code == 200


def test_startup_survives_index_failure(monkeypatch):
    """Railway, 27 Nov: MongoDB refused index builds (disk nearly full) and the API crashed at startup."""
    import asyncio
    from app import db as dbmod

    async def refuse(_db):
        raise RuntimeError("index build: insufficient disk space")

    monkeypatch.setattr(dbmod, "_create_indexes", refuse)
    monkeypatch.setattr(dbmod, "_client", None)   # restored afterwards, so the shared test client keeps working

    async def run():
        await dbmod.connect()       # must not raise
        assert dbmod.get_db() is not None
        await dbmod.close()

    asyncio.run(run())


def test_push_session_summary(client, monkeypatch):
    """RQ5 table for streamed batches: missing messageIds and gaps per phone recording."""
    from app.config import settings
    monkeypatch.setattr(settings, "phone_keys", "left:k-sum")
    h = {"Authorization": "k-sum"}
    for msg in (0, 1, 3):        # message 2 never arrives
        r = client.post("/ingest", json=_batch(msg=msg, device="dev-sum", session="s-sum"), headers=h)
        assert r.status_code == 200
    test_batch = _batch(msg=0, device="dev-sum", session="s-sum-t", n=1, name="test")
    client.post("/ingest", json=test_batch, headers=h)
    rows = [r for r in client.get("/api/eval/tables/rq5_push_sessions").json() if r["device_id"] == "dev-sum"]
    assert len(rows) == 1                                  # the test-button session is left out
    r = rows[0]
    assert (r["phone"], r["batches"], r["missing_messages"], r["missing_message_ids"]) == ("left", 3, 1, "2")
    assert r["samples"] == 300 and r["mb_gzip"] <= r["mb_raw"]
    # 300 samples over 3.99 s of sample time (messages 0, 1 and 3 of a 100/s stream): the lost second shows
    assert r["sensors"] == "accelerometer 74.9/s"
    assert r["median_receive_ms"] is not None and r["median_server_ms"] is not None
    batches = client.get("/api/eval/tables/rq5_push_batches").json()
    assert any(b["device_id"] == "dev-sum" for b in batches) and "path" not in batches[0]
    assert client.get("/api/eval/tables/rq5_push_sessions.csv").status_code == 200


def test_runs_sorted_by_run_date_not_upload(client):
    """A run added later from an older export (22 Nov uploaded on 1 Dec) sorts below a newer run."""
    from datetime import datetime, timezone
    db = MongoClient(os.environ.get("MONGO_URL", "mongodb://127.0.0.1:27017"))["runpod_test"]
    newer = client.post("/api/runs").json()["run_id"]
    older = client.post("/api/runs").json()["run_id"]   # created second, run earlier
    db.runs.update_one({"_id": newer}, {"$set": {"started_at": datetime(2099, 11, 29, tzinfo=timezone.utc)}})
    db.runs.update_one({"_id": older}, {"$set": {"started_at": datetime(2099, 11, 22, tzinfo=timezone.utc)}})
    ids = [r["id"] for r in client.get("/api/runs").json()]
    assert ids.index(newer) < ids.index(older) and ids[0] == newer
    assert client.get("/api/eval/summary").json()["latest_run"]["id"] == newer


def test_check_numbers_accepts_static_context():
    """Numbers from the system prompt (thresholds, study figures) are sourced, not invented."""
    c = check_numbers("The flag is raised at 1.025; a 5 km race saw 6.66% (Mason et al., 2025); 913 is invented.",
                      {"llm_input": {"metrics": []}})
    by = {i["text"]: i for i in c["numbers"]}
    assert by["1.025"]["matched"] and by["6.66"]["json_path"] == "instructions (static context)"
    assert by["2025"]["matched"] and not by["913"]["matched"]


def test_prompt_thresholds_match_pipeline():
    """The static prompt states each flag threshold; it must say what analysis/config/pipeline.toml says."""
    import re
    import tomllib
    from app.config import REPO_ROOT
    from app.llm import SYSTEM_PROMPT
    flags = tomllib.loads((REPO_ROOT / "analysis/config/pipeline.toml").read_text())["flags"]
    expect = {
        "hr_drift_ratio_onset": r"is {} or more", "hr_drift_ratio_moderate": r"moderate {} to below",
        "hr_drift_ratio_high": r"high {} or more", "hard_session_rpe": r"RPE of {} or more",
        "asymmetry_si_pct": r"{}% or more", "weekly_lookback": r"previous {} complete weeks",
        "weekly_min_weeks": r"at least {} complete earlier weeks", "low_confidence_stops": r"{} or more stops",
        "low_confidence_steady_min": r"under {} minutes",
    }
    assert set(expect) == set(flags), "a flag setting was added or removed: update SYSTEM_PROMPT and this test"
    for key, pattern in expect.items():
        v = flags[key]
        text = f"{v:g}"
        assert re.search(pattern.format(re.escape(text)), SYSTEM_PROMPT), f"{key} = {v} not stated in the prompt"


def test_load_history_is_weekly(client):
    """Pipeline 0.8.0 input: other runs earlier this week, and complete weeks before (0 for an empty
    week), Monday to Sunday UK time; later runs and this run are left out."""
    import asyncio
    from datetime import datetime, timezone
    from app import services
    db = MongoClient(os.environ.get("MONGO_URL", "mongodb://127.0.0.1:27017"))["runpod_test"]
    db.runs.delete_many({}); db.analyses.delete_many({})  # noqa: E702  (only this test's runs count)
    t = lambda m, d, h=10: datetime(2026, m, d, h, tzinfo=timezone.utc)  # noqa: E731
    runs = [(t(11, 4), 50), (t(11, 6), 30),        # week of Mon 3 Nov: 80
            # week of Mon 10 Nov: none, counts 0
            (t(11, 22), 124),                      # week of Mon 17 Nov (22 Nov is a Sunday): 124
            (t(11, 24), 196), (t(11, 25), None),   # this week (Mon 24 Nov): one earlier run with a load
            (t(11, 27), 999)]                      # later this week: left out
    for i, (when, load) in enumerate(runs):
        db.analyses.insert_one({"_id": f"ana_w{i}", "analysis": {"run": {"session_load_au": load}}})
        db.runs.insert_one({"_id": f"run_w{i}", "started_at": when, "analysis_id": f"ana_w{i}"})
    this = {"_id": "run_w_now", "started_at": t(11, 26)}

    async def go():
        from pymongo import AsyncMongoClient
        c = AsyncMongoClient(os.environ.get("MONGO_URL", "mongodb://127.0.0.1:27017"), tz_aware=True)
        try:
            return await services.load_history(c["runpod_test"], this)
        finally:
            await c.close()
    assert asyncio.run(go()) == {"this_week": [196.0], "previous_weeks": [80.0, 0.0, 124.0]}


def test_processing_writes_the_overview(client, monkeypatch):
    from app import llm
    from app.config import settings
    calls = []

    async def fake_explain(analysis, question_id="overview"):
        calls.append(question_id)
        return {"text": "How it went\nSteady.", "prompt_version": llm.PROMPT_VERSION, "question_id": question_id}
    monkeypatch.setattr(llm, "explain", fake_explain)
    monkeypatch.setattr(settings, "auto_overview", True)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    run_id = client.post("/api/runs").json()["run_id"]
    client.post(f"/api/runs/{run_id}/phones/hr", files={"file": ("H.zip", b"PK fake")})
    detail = client.get(f"/api/runs/{run_id}").json()
    assert calls == ["overview"] and detail["explanations"][0]["question_id"] == "overview"
    assert detail["explanations"][0]["analysis_id"] == detail["run"]["analysis_id"]
