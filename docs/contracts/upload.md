# Contract: upload (pod to server)

| | |
| :--- | :--- |
| **Status** | DRAFT v0.1, 13 Nov 2026. Not approved |
| **Owner** | App thread (Claude Code, `server/`, `dashboard/`) |
| **Reviewer** | Firmware thread (`firmware/`) |
| **Approver** | Imran |
| **Related** | `docs/contracts/pod-data-file.md` (what the file contains), `docs/contracts/analysis-output.md` (what the Pipeline returns; not yet drafted) |

This file says how a pod sends a run file to the server over Wi-Fi, what the server replies, and what the server logs for the evaluation (RQ5). It formalises the protocol the firmware already uses with `tools/pod_receiver.py` (decision D9), so **the firmware needs no code change**: only `RECEIVER_URL` in `secrets.h` points at the server instead of the receiver script.

Written by Claude Code (AI) for Imran.

---

## 1. Summary

```mermaid
sequenceDiagram
  participant P as Pod (ESP32-C6)
  participant S as Server (FastAPI)
  participant D as Disk data/raw/pods
  participant M as MongoDB
  P->>S: PUT /upload/pod1/RUN0003.BIN (X-Pod-Key, X-CRC32, body)
  S->>D: stream to RUN0003.BIN.part, compute CRC-32
  alt CRC and length match
    S->>D: rename .part to RUN0003.BIN
    S->>M: pod_files + runs + upload_events
    S-->>P: 200 {"ok":true,"crc32":"7086cc05",...}
    P->>P: mark file synced (SYNCED.TXT)
    S->>S: background: run the Pipeline, save analysis JSON
  else mismatch or error
    S->>D: delete .part
    S->>M: upload_events (failed)
    S-->>P: 4xx {"ok":false,"error":...}
    Note over P: file stays unsynced, re-sent at next sync
  end
```

- **Transport:** HTTP/1.1 over TCP/IP, over Wi-Fi (802.11, 2.4 GHz) on the home network or a phone hotspot. Plain HTTP for the local server; HTTPS before any online hosting (section 8).
- **One request per file.** The pod uploads every unsynced file in turn during a Wi-Fi sync (hold Boot, or the `wifi` serial command).
- **The server replies as soon as the file is safely on disk.** Processing (Pipeline, then optionally the LLM) runs afterwards, so the pod's radio is on only for the transfer.

## 2. Why HTTP PUT (for the report)

| Option | Fit for this pod | Verdict |
| :--- | :--- | :--- |
| **HTTP PUT over TCP** (request/response, REST) | One whole file (about 7 to 45 MB) after the run; needs reliable, acknowledged delivery; one reply per file confirms the CRC; built into the esp32 core (`HTTPClient`); trivial to test with `curl` | **Chosen** |
| MQTT over TCP (publish/subscribe, broker) | Designed for many small messages from many devices; a whole run file would have to be chunked into messages and reassembled; needs a broker; no natural "file saved, CRC matches" reply | Not chosen: extra broker and chunking for no gain with one or two pods |
| CoAP over UDP | For constrained, lossy devices; block-wise transfer exists, but the pod has Wi-Fi and enough power for TCP; little library support for large files on the C6 | Not chosen |
| BLE to the phone | Lower power, but the phone would then need an app to forward files; about 10 times slower | Not chosen (Wi-Fi is on the board, see the architecture page) |

Source for the protocol trade-offs: Lecture 3 (Comms), s.48 to 52, notes in `Week 4/SIoT Wk4 Communications and Networking.md` ("it depends on what it is you're trying to achieve").

**TCP/IP layer mapping:** link and physical = Wi-Fi 802.11 (2.4 GHz); network = IPv4 (DHCP on the home network); transport = TCP; application = HTTP/1.1 PUT, JSON reply.

## 3. Request

```
PUT /upload/{pod_id}/{file_name} HTTP/1.1
Host: <server>:8080
Content-Type: application/octet-stream
Content-Length: <file size in bytes>
X-Pod-Key: <this pod's key>
X-CRC32: <CRC-32 of the whole file, 8 lowercase hex digits>

<file bytes>
```

| Part | Rule |
| :--- | :--- |
| `pod_id` | `^[A-Za-z0-9_-]{1,12}$`; the same `POD_ID` written into the file header (e.g. `pod1`, `pod2`, or the older `pod1-left`) |
| `file_name` | `RUNnnnn.BIN` (a run) or `TESTnnnn.BIN` (a transfer test, T5 and T7: stored and logged, never processed) |
| `Content-Length` | Required; at most 200 MB (a 90-minute run is about 43 MB) |
| `X-Pod-Key` | Required. **One key per pod**, set on the server in the `POD_KEYS` environment variable, compared in constant time. Never committed |
| `X-CRC32` | Required. CRC-32 (IEEE 802.3, same as Python `zlib.crc32`) of every byte of the file, as the firmware already computes it |
| Optional headers | `X-Pod-Fw` (firmware version), `X-Pod-Rssi` (dBm), `X-Pod-Vbat` (V). Stored in the upload log if present (RQ5). **Proposed to the Firmware thread; not required** |

## 4. Response

Always JSON. The firmware treats a file as synced only if the status is **200 and the body contains the CRC hex string** it sent (current firmware check: `code == 200 && resp.indexOf(crc) >= 0`).

| Status | When | Body |
| :--- | :--- | :--- |
| **200** | File saved and CRC-32 matches (or the identical file was already saved) | `{"ok": true, "crc32": "7086cc05", "bytes": 7200128, "file_id": "...", "run_id": "...", "duplicate": false}` |
| 400 | Bad path, pod ID or file name | `{"ok": false, "error": "bad path, expected /upload/<pod>/<RUNnnnn.BIN>"}` |
| 401 | Missing or wrong key, or unknown pod | `{"ok": false, "error": "bad key"}` |
| 411 | No `Content-Length`, or over 200 MB | `{"ok": false, "error": "Content-Length required (max 200 MB)"}` |
| 422 | Body shorter than `Content-Length`, or CRC-32 mismatch | `{"ok": false, "error": "incomplete or CRC mismatch", "crc32": "<server's value>"}` |
| 500 | Server fault (disk, database) | `{"ok": false, "error": "server error"}` |

## 5. Duplicates, retries and file naming

- **Same file again** (same pod, name and CRC): reply 200 with `"duplicate": true`, nothing changes. This makes a retry safe when the pod never received the first reply.
- **Same name, different CRC** (for example run numbers restarting after the SD chip was wiped): the new file is kept beside the old one as `RUNnnnn_<crc>.BIN`, reply 200. Nothing is overwritten.
- **Retries:** the pod does not retry within a sync; a failed file stays unsynced and is sent again at the next sync (D10). Nothing is ever deleted on the pod unless Imran sends `delete-synced YES`. Pod timeouts (current firmware): Wi-Fi connect 20 s, HTTP 30 s.
- **Partial uploads:** written to `<name>.part` and renamed only after the CRC matches; a failed `.part` is deleted.
- **Storage path:** `data/raw/pods/<pod_id>/<file_name>` (git-ignored, same as the USB copy and the receiver script, so the Pipeline sees one layout whichever route was used).

## 6. What the server does after a 200

1. Reads the 64-byte header (`pod-data-file.md` section 4.1): format version, run number, `start_unix`, pod ID, foot (v3).
2. **Groups files into a run.** A run is one session: left pod, right pod and the heart-rate file. If `start_unix` is set (clock from NTP), the file joins an existing run whose files started within **±10 minutes**; otherwise a new run is created. Imran can move a file to another run on the dashboard. The three sync jumps at the start and end then align the files in the Pipeline.
3. Heart rate (Sensor Logger export, COROS strap) is not sent by the pod: it is uploaded on the dashboard to a run (`POST /api/runs/{run_id}/hr`).
4. Starts the Pipeline in the background on all of the run's files; the run's status goes `received` → `processing` → `processed` (or `failed`, with the error). Adding a file to a run re-runs the Pipeline.

## 7. Evaluation logging (RQ5)

Every upload attempt that reaches the server, including failures, is one document in the `upload_events` collection:

| Field | Meaning |
| :--- | :--- |
| `received_at`, `finished_at` | UTC times the request started and the reply was sent |
| `pod_id`, `file_name`, `client_ip` | Who sent what |
| `bytes_expected`, `bytes_received` | From `Content-Length` and the stream |
| `duration_ms`, `throughput_kbps` | Server-side transfer time (first byte to last byte) and KB/s |
| `crc_claimed`, `crc_computed` | Both CRC values |
| `status_code`, `result`, `error` | `saved`, `duplicate` or `rejected`, with the reason |
| `pod_fw`, `pod_rssi_dbm`, `pod_vbat_v` | Optional headers, if sent |

Each run also records `first_upload_at`, `processing_started_at`, `processed_at` and **`upload_to_processed_s`** (time from the last upload to a finished analysis). The pod's own log (`/RUNS/SYNCLOG.CSV`, `pod-data-file.md` section 8) can be cross-checked by file name and CRC. `GET /api/eval/uploads` returns the log for the report.

## 8. Security and privacy

- **Now (local):** plain HTTP on the home network; per-pod key in a header; keys only in environment variables on the server and the untracked `secrets.h` on the pod. The key is visible to anyone sniffing the same Wi-Fi: acceptable for a home test, stated as a limitation in the report.
- **MongoDB** listens on `127.0.0.1` only (Docker port binding), never on the network.
- **The dashboard API has no login yet** and the server listens on the local network so the pod can reach it. Open question 3.
- **Before online hosting (option A or B):** HTTPS (TLS) for the pod (the larger app partition, D11, leaves room), per-pod key rotation, dashboard behind a login, private bucket for raw files.
- Raw IMU and heart-rate files never leave the laptop. Only the analysis JSON (no raw data) is sent to the LLM provider (OpenRouter, free models), which is a third party: covered in the RQ4 and RQ5 evaluation.

## 9. Testing with curl

```bash
f=data/raw/pods/pod1/RUN0001.BIN
crc=$(python3 -c "import zlib,sys;print(f'{zlib.crc32(open(sys.argv[1],\"rb\").read()):08x}')" "$f")
curl -sS -X PUT --data-binary @"$f" -H "X-Pod-Key: $KEY" -H "X-CRC32: $crc" \
  -H "Content-Type: application/octet-stream" http://localhost:8080/upload/pod1/RUN0001.BIN
```

## 10. Change process

1. Propose the change under "Open questions" with a reason.
2. Firmware thread reviews (anything on the pod side); Pipeline thread reviews if it changes what reaches `analysis/`.
3. Imran approves; status line and version change, with a dated note in section 12.

## 11. Open questions

1. **Optional headers** `X-Pod-Fw`, `X-Pod-Rssi`, `X-Pod-Vbat`: Firmware thread to accept or decline (small change to `wifiSync()`).
2. **Grouping window** of ±10 minutes between pods: fine, or tighter? Imran (after the first two-pod run).
3. **Dashboard login:** none while local (proposed), or a simple token now? Imran.
4. **Server port 8080** (same as the receiver script) so `RECEIVER_URL` stays the same apart from the IP: fine? Firmware thread.

## 12. Change log

- 2026-11-13: v0.1 drafted by the App thread from the existing firmware and `tools/pod_receiver.py`. Imran asked for it and approved writing it; contract content not yet approved.
- 2026-11-14: section 6, item 3: the dashboard upload takes the whole Sensor Logger export zip (up to 200 MB; 62 to 89 MB seen), not only the HR file, as agreed with the Pipeline thread (analysis-output.md section 9). Phone-only runs are created on the dashboard (`POST /api/runs`). Still draft v0.1.
