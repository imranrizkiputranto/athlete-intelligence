"""Streamed runs (CTI-18): synthetic batches from three phones become one processed run.

    uv run pytest tests/test_streams.py
"""

import math
import os
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

os.environ.setdefault("MONGO_DB", "runpod_test")
os.environ.setdefault("PIPELINE_MODE", "fixture")
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="runpod-test-"))
os.environ.setdefault("STREAM_SWEEP_S", "0")
os.environ.setdefault("AUTO_OVERVIEW", "false")

import pandas as pd  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pymongo import MongoClient  # noqa: E402

from app.config import REPO_ROOT, settings  # noqa: E402
from app.main import app  # noqa: E402
from app.streams import _export_name  # noqa: E402

KEYS = "left:k-left,right:k-right,hr:k-hr,spare:k-spare"
T0 = 1_795_900_000 * 10**9  # 28 Nov 2026, ns
HZ = 100


@pytest.fixture(scope="module")
def client():
    MongoClient(os.environ.get("MONGO_URL", "mongodb://127.0.0.1:27017")).drop_database(settings.mongo_db)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def db():
    return MongoClient(os.environ.get("MONGO_URL", "mongodb://127.0.0.1:27017"))[settings.mongo_db]


def batch(msg: int, device: str, session: str, *, hr: bool = False, start_ns: int = T0, hz: int = HZ) -> dict:
    """One 1 s batch as Sensor Logger sends it: motion at 100 Hz sharing timestamps, HR at 1 Hz."""
    out = []
    for k in range(hz):
        t = start_ns + msg * 10**9 + k * (10**9 // hz)
        ph = 2 * math.pi * 2.8 * t / 1e9  # a running-like 2.8 Hz swing
        out += [{"name": "accelerometer", "time": t, "values": {"z": 3 * math.sin(ph), "y": 0.5, "x": 0.1}},
                {"name": "gravity", "time": t, "values": {"z": -9.8, "y": -0.2, "x": 0.0}},
                {"name": "gyroscope", "time": t, "values": {"z": 0.1, "y": 4 * math.cos(ph), "x": 0.2}}]
    if hr:
        out.append({"name": "bluetooth-data-hrs-ABC123", "time": start_ns + msg * 10**9 + 5 * 10**8,
                    "values": {"heartRate": 140 + msg % 5}})
    out.append({"name": "location", "time": start_ns + msg * 10**9, "values": {"latitude": 51.5, "longitude": -0.2}})
    return {"messageId": msg, "sessionId": session, "deviceId": device, "payload": out}


def push(client, key: str, body: dict):
    r = client.post("/ingest", json=body, headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 200, r.text


def test_export_names():
    assert _export_name("accelerometeruncalibrated", {"x": 1}) == ("AccelerometerUncalibrated", None)
    assert _export_name("bluetooth-ABC", {"heartRate": 1}) == ("bluetooth-data-hrs-ABC", "heartRate")
    assert _export_name("bluetooth-data-hrs-ABC", {"heartRate": 1}) == ("bluetooth-data-hrs-ABC", "heartRate")
    assert _export_name("bluetooth-ABC", {"rssi": -60}) == ("bluetooth-ABC", None)
    assert _export_name("bluetoothmetadata", {"name": "COROS"}) == ("BluetoothMetadata", None)
    assert _export_name("heartrate", {"bpm": 1}) == ("HeartRate", None)  # Apple Watch keeps its own file


def test_three_phones_become_one_processed_run(client, db, monkeypatch):
    monkeypatch.setattr(settings, "phone_keys", KEYS)
    monkeypatch.setattr(settings, "stream_min_s", 10)
    n = 30
    for m in range(n):
        if m != 7:                                   # left: message 7 lost
            push(client, "k-left", batch(m, "dev-left", "s-left"))
    for m in [*range(11), 12, 11, *range(13, n)]:    # right: 12 arrives before 11
        push(client, "k-right", batch(m, "dev-right", "s-right", start_ns=T0 + 2 * 10**9))
    for m in [*range(4), 3, *range(4, n)]:           # HR phone: message 3 sent twice
        push(client, "k-hr", batch(m, "dev-hr", "s-hr", hr=True, start_ns=T0 + 4 * 10**9))
    push(client, "k-spare", batch(0, "dev-spare", "s-spare"))  # a key that is not a role

    # Still sending (last batch just now): nothing is assembled yet.
    rep = client.post("/api/streams/sweep").json()
    assert rep["open"] == 4 and not rep["assembled"]

    monkeypatch.setattr(settings, "stream_end_after_s", 0)
    rep = client.post("/api/streams/sweep").json()
    assert len(rep["assembled"]) == 3 and len(rep["processed"]) == 1
    assert rep["ignored"] == ["st_dev-spare_s-spare"]

    run_id = rep["processed"][0]
    detail = client.get(f"/api/runs/{run_id}").json()
    assert detail["run"]["status"] == "processed" and detail["run"]["streamed"] is True
    assert sorted(f["role"] for f in detail["hr_files"]) == ["hr", "left", "right"]
    assert detail["run"]["upload_to_processed_s"] >= 0

    st = {s["phone"]: s for s in client.get("/api/streams").json()}
    left, right, hr = (st[p]["completeness"] for p in ("left", "right", "hr"))
    assert left["missing_messages"] == 1 and left["missing_message_ids"] == [7] and left["batches"] == n - 1
    assert left["sensors"]["accelerometer"]["gaps"] == 1        # the lost second shows as a sample gap
    assert right["out_of_order"] == 1 and right["missing_messages"] == 0
    assert hr["duplicates"] == 1 and hr["batches"] == n and hr["sensors"]["accelerometer"]["samples"] == n * HZ
    assert st["spare"]["status"] == "ignored" and "not a role" in st["spare"]["reason"]

    # The export layout the Pipeline reads; location never written.
    folder = Path(st["hr"]["folder"])
    files = sorted(p.name for p in folder.iterdir())
    assert files == ["Accelerometer.csv", "Gravity.csv", "Gyroscope.csv", "Metadata.csv",
                     "bluetooth-data-hrs-ABC123.csv"]
    hr_csv = pd.read_csv(folder / "bluetooth-data-hrs-ABC123.csv")
    assert list(hr_csv.columns) == ["time", "seconds_elapsed", "heartRate_bpm"] and len(hr_csv) == n
    acc = pd.read_csv(folder / "Accelerometer.csv")
    assert acc["time"].is_monotonic_increasing and acc["time"].is_unique

    rows = {r["phone"]: r for r in client.get("/api/eval/tables/rq5_streams").json() if r["status"] == "assembled"}
    assert rows["left"]["loss_pct"] == pytest.approx(3.33)
    assert rows["left"]["acc_gaps"] == 1 and rows["left"]["acc_gap_total_s"] == pytest.approx(1.01)
    assert rows["hr"]["acc_gaps"] == 0  # the 1 Hz strap does not count as gaps

    # Nothing new: a second sweep leaves it alone.
    rep = client.post("/api/streams/sweep").json()
    assert not rep["assembled"] and not rep["processed"]

    # Deleting the test run removes it, and the sweep does not bring it back.
    assert client.delete(f"/api/runs/{run_id}").json()["removed"]["hr_files"] == 3
    rep = client.post("/api/streams/sweep").json()
    assert not rep["assembled"] and client.get(f"/api/runs/{run_id}").status_code == 404


def test_run_waits_for_the_last_phone(client, db, monkeypatch):
    monkeypatch.setattr(settings, "phone_keys", KEYS)
    monkeypatch.setattr(settings, "stream_min_s", 0)
    start = T0 + 3600 * 10**9  # an hour later: a separate run
    for m in range(5):
        push(client, "k-left", batch(m, "dev-left", "s-left-2", start_ns=start))
        push(client, "k-hr", batch(m, "dev-hr", "s-hr-2", hr=True, start_ns=start))
    # The left phone stopped 5 minutes ago; the HR phone is still sending.
    old = db.ingest_batches.find_one({"session_id": "s-left-2"})["received_at"] - timedelta(minutes=5)
    db.ingest_batches.update_many({"session_id": "s-left-2"}, {"$set": {"received_at": old}})
    monkeypatch.setattr(settings, "stream_end_after_s", 120)
    rep = client.post("/api/streams/sweep").json()
    assert rep["assembled"] == ["st_dev-left_s-left-2"] and len(rep["waiting"]) == 1 and not rep["processed"]
    run_id = rep["waiting"][0]

    db.ingest_batches.update_many({"session_id": "s-hr-2"}, {"$set": {"received_at": old}})
    rep = client.post("/api/streams/sweep").json()
    assert rep["processed"] == [run_id]
    assert sorted(f["role"] for f in client.get(f"/api/runs/{run_id}").json()["hr_files"]) == ["hr", "left"]


def test_restart_makes_two_runs_and_regroup_rebuilds_them(client, db, monkeypatch):
    """28 Nov at home: a 17 s false start on the HR phone, a 3 min walk, then a 10 min walk started
    7 min later. Each walk must be its own run with all three phones; the false start is ignored."""
    monkeypatch.setattr(settings, "phone_keys", KEYS)
    monkeypatch.setattr(settings, "stream_end_after_s", 0)
    base = T0 + 7200 * 10**9
    for m in range(17):
        push(client, "k-hr", batch(m, "dev-hr", "r-false", hr=True, start_ns=base, hz=10))
    walks = [("r-w1", base + 80 * 10**9, 90), ("r-w2", base + 500 * 10**9, 120)]
    for session, start, secs in walks:
        for m in range(secs):
            for key, dev in (("k-left", "dev-left"), ("k-right", "dev-right"), ("k-hr", "dev-hr")):
                push(client, key, batch(m, dev, f"{session}-{dev}", hr=dev == "dev-hr", start_ns=start, hz=10))
    rep = client.post("/api/streams/sweep").json()
    assert rep["ignored"] == ["st_dev-hr_r-false"] and len(rep["processed"]) == 2
    assert "false start" in db.streams.find_one({"_id": "st_dev-hr_r-false"})["reason"]

    def runs_of(run_ids):
        return {r: sorted(f["role"] for f in client.get(f"/api/runs/{r}").json()["hr_files"]) for r in run_ids}

    assert list(runs_of(rep["processed"]).values()) == [["hr", "left", "right"]] * 2
    walk_runs = {w: {d["run_id"] for d in db.streams.find({"session_id": {"$regex": f"^{w}-"}})}
                 for w in ("r-w1", "r-w2")}
    assert all(len(v) == 1 for v in walk_runs.values()) and walk_runs["r-w1"] != walk_runs["r-w2"]

    # Regroup rebuilds the same two runs from the stored batches.
    again = client.post("/api/streams/regroup", json={"run_ids": rep["processed"]}).json()
    assert again["recordings"] == 6 and sorted(again["runs_deleted"]) == sorted(rep["processed"])
    assert len(again["processed"]) == 2 and list(runs_of(again["processed"]).values()) == [["hr", "left", "right"]] * 2


def test_pipeline_reads_an_assembled_foot_phone(client, db):
    """The real Pipeline reader accepts the rebuilt folder as a foot phone (no fixture)."""
    sys.path.insert(0, str(REPO_ROOT / "analysis"))
    from runpod.config import load_config
    from runpod.readers.sensorlogger import read_sensor_logger_pod

    folder = Path(db.streams.find_one({"_id": "st_dev-left_s-left-2"})["folder"])
    s = read_sensor_logger_pod(folder, load_config(), foot="L", pod_id="phoneL")
    assert s.name == "pod_left" and {"ax", "gx", "upz"} <= set(s.data.columns) and len(s.data) == 5 * HZ
    assert s.nominal_hz == pytest.approx(100)


def test_old_recording_is_not_cut_by_the_lookback(client, db, monkeypatch):
    """2 Dec bug: 48 h after a run its oldest batches left the lookback one sweep at a time, so the
    recording was rebuilt on every sweep and finally labelled a false start. The lookback now only
    chooses which recordings to look at."""
    import asyncio
    from app import streams as st
    monkeypatch.setattr(settings, "phone_keys", KEYS)
    monkeypatch.setattr(settings, "stream_end_after_s", 0)
    monkeypatch.setattr(settings, "stream_min_s", 60)
    start = T0 + 3 * 3600 * 10**9
    for m in range(90):
        push(client, "k-left", batch(m, "dev-left", "s-old", start_ns=start, hz=10))
    rep = client.post("/api/streams/sweep").json()
    assert rep["assembled"] == ["st_dev-left_s-old"]
    run_id = db.streams.find_one({"_id": "st_dev-left_s-old"})["run_id"]
    # 47 h later only the last 20 batches would be inside a 48 h window measured from "now".
    times = sorted(b["received_at"] for b in db.ingest_batches.find({"session_id": "s-old"}))
    for i, b in enumerate(db.ingest_batches.find({"session_id": "s-old"}).sort("message_id", 1)):
        db.ingest_batches.update_one({"_id": b["_id"]}, {"$set": {"received_at": times[0] - timedelta(hours=1)
                                                                  + timedelta(seconds=i)}})
    monkeypatch.setattr(settings, "stream_lookback_h", 1)  # the window now holds only the last few batches
    rep = client.post("/api/streams/sweep").json()
    assert not rep["assembled"] and not rep["ignored"] and not rep["processed"]
    assert db.streams.find_one({"_id": "st_dev-left_s-old"})["status"] == "assembled"

    # A recording damaged by the old code is restored without re-analysis.
    db.streams.update_one({"_id": "st_dev-left_s-old"}, {"$set": {"status": "ignored", "batches_logged": 12,
                                                                   "reason": "shorter than 60 s (12 s)"}})
    analysis_before = client.get(f"/api/runs/{run_id}").json()["run"]["analysis_id"]

    async def repair():
        from app import db as dbmod
        return await st.repair_mislabelled() if dbmod._client else None
    fixed = client.portal.call(repair) if hasattr(client, "portal") and client.portal else asyncio.run(repair())
    assert fixed == ["st_dev-left_s-old"]
    doc = db.streams.find_one({"_id": "st_dev-left_s-old"})
    assert doc["status"] == "assembled" and doc["batches_logged"] == 90 and doc["reason"] is None
    assert client.get(f"/api/runs/{run_id}").json()["run"]["analysis_id"] == analysis_before
