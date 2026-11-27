#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Local receiver for the Sensor Logger HTTP Push test (Linear CTI-6).

Start it, then in Sensor Logger set HTTP Push to the URL it prints (laptop and phone on
the same Wi-Fi), batch period 1 s. Record as usual; press Ctrl+C here to stop and print
the summary.

    uv run tools/push_receiver.py               # port 8000
    uv run tools/push_receiver.py --port 8010
    uv run tools/push_receiver.py --summarise data/raw/push-test/<date>/<time>   # re-summarise a saved test

The payload format is not known in advance, so nothing about it is assumed: every body is
saved as received (after gzip decoding, if sent compressed) to
data/raw/push-test/<date>/<start time>/NNNNN.json (git-ignored), with one row per request
in batches.csv. The log line per request shows the top-level keys, samples per sensor name
(if the body holds objects with a "name" field), any ID-like fields, and whether an
Authorization header was sent (never its value). With several phones pushing to one
receiver, the summary is split per phone (first 8 characters of `deviceId`), including
missing `messageId` numbers per recording session.

Standard library only, so it needs no install.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import signal
import socket
import sys
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GAP_S = 2.0  # a gap between batches longer than this is reported


def lan_ip() -> str:
    """The laptop's address on the local network (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def find_samples(body) -> list[dict]:
    """Objects with a "name" field, wherever they sit: a top-level list, or a list
    inside a top-level object (e.g. under a key such as "payload")."""
    if isinstance(body, list):
        return [x for x in body if isinstance(x, dict) and "name" in x]
    if isinstance(body, dict):
        out = []
        for v in body.values():
            if isinstance(v, list):
                out += [x for x in v if isinstance(x, dict) and "name" in x]
        return out
    return []


def id_fields(body) -> dict:
    """Top-level fields whose key looks like an identifier (deviceId, sessionId, ...)."""
    if not isinstance(body, dict):
        return {}
    return {k: v for k, v in body.items() if "id" in k.lower() and not isinstance(v, (list, dict))}


def time_unit(span: float) -> tuple[str, float]:
    """Guess the unit of a sample timestamp from its size (flagged as a guess in the summary)."""
    if span > 1e17:
        return "ns", 1e9
    if span > 1e14:
        return "us", 1e6
    if span > 1e11:
        return "ms", 1e3
    return "s", 1.0


class Stats:
    def __init__(self, out: Path, write: bool = True):
        self.out = out
        self.lock = threading.Lock()
        self.n = 0
        self.arrivals: list[float] = []
        self.raw_bytes = 0
        self.gz_bytes = 0
        self.per_sensor: Counter = Counter()          # (device, sensor) -> samples
        self.sensor_times: dict[tuple, list[float]] = defaultdict(lambda: [float("inf"), float("-inf")])
        self.dev_arrivals: dict[str, list[float]] = defaultdict(list)
        self.dev_bytes: Counter = Counter()
        self.msg_ids: dict[tuple, list[int]] = defaultdict(list)   # (device, session) -> messageIds
        self.keys_seen: Counter = Counter()
        self.ids_seen: dict[str, set] = defaultdict(set)
        self.paths: Counter = Counter()
        self.bad_json = 0
        self.auth_seen = 0
        self.write = write
        if write:
            self.csv = open(out / "batches.csv", "w", newline="")
            self.writer = csv.writer(self.csv)
            self.writer.writerow(["n", "arrival_unix", "path", "content_encoding", "bytes_on_wire",
                                  "bytes_raw", "bytes_gzip", "json_ok", "samples", "auth_header", "file"])

    def add(self, t: float, path: str, enc: str, wire_len: int, raw: bytes, auth: bool) -> str:
        """Record one request (live, or replayed from a saved test). Returns the log line."""
        gz = len(gzip.compress(raw, 6))
        try:
            body = json.loads(raw)
            ok = True
        except ValueError:
            body, ok = None, False
        samples = find_samples(body) if ok else []
        dev = str(body.get("deviceId", "-"))[:8] if isinstance(body, dict) else "-"
        names = Counter(str(x.get("name")) for x in samples)
        with self.lock:
            self.n += 1
            n = self.n
            self.arrivals.append(t)
            self.raw_bytes += len(raw)
            self.gz_bytes += gz
            self.paths[path] += 1
            self.auth_seen += auth
            self.bad_json += not ok
            is_test = set(names) == {"test"}       # Sensor Logger's "test" button, not a recording
            if not is_test:
                self.dev_arrivals[dev].append(t)
                self.dev_bytes[dev] += len(raw)
                if isinstance(body, dict) and isinstance(body.get("messageId"), int):
                    self.msg_ids[(dev, str(body.get("sessionId", "-"))[:8])].append(body["messageId"])
            for name, c in names.items():
                self.per_sensor[(dev, name)] += c
            for x in samples:
                ts = x.get("time")
                if isinstance(ts, (int, float)) or (isinstance(ts, str) and ts.isdigit()):
                    v = float(ts)
                    lo_hi = self.sensor_times[(dev, str(x.get("name")))]
                    lo_hi[0], lo_hi[1] = min(lo_hi[0], v), max(lo_hi[1], v)
            keys = list(body.keys()) if isinstance(body, dict) else [f"<{type(body).__name__}>"]
            self.keys_seen.update(keys)
            for k, v in id_fields(body).items():
                self.ids_seen[k].add(str(v))
            if self.write:
                fname = f"{n:05d}.json" if ok else f"{n:05d}.bin"
                (self.out / fname).write_bytes(raw)
                self.writer.writerow([n, f"{t:.3f}", path, enc or "", wire_len, len(raw), gz,
                                      ok, len(samples), auth, fname])
                self.csv.flush()
        sensors = ", ".join(f"{k} {v}" for k, v in names.most_common()) or "no named samples"
        ids = ", ".join(f"{k}={v}" for k, v in id_fields(body).items()) if ok else ""
        return (f"{datetime.fromtimestamp(t):%H:%M:%S.%f}"[:-3]
                + f"  #{n:<5} {path}  {len(raw):>8,} B (gzip {gz:,} B){' [sent gzip]' if enc else ''}"
                + f"  auth={'yes' if auth else 'no'}  keys={keys}"
                + (f"  {ids}" if ids else "") + f"  | {sensors}" + ("" if ok else "  NOT JSON"))


def make_handler(stats: Stats):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # quiet: we print our own line
            pass

        def _reply(self, code: int, body: dict):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # lets you check the URL from the phone's browser
            self._reply(200, {"ok": True, "service": "push_receiver", "post_to": "/data"})

        def do_POST(self):
            t = time.time()
            length = int(self.headers.get("Content-Length") or 0)
            wire = self.rfile.read(length) if length else b""
            enc = (self.headers.get("Content-Encoding") or "").lower()
            raw = gzip.decompress(wire) if enc == "gzip" or wire[:2] == b"\x1f\x8b" else wire
            auth = "Authorization" in self.headers
            print(stats.add(t, self.path, enc, len(wire), raw, auth), flush=True)
            self._reply(200, {"ok": True, "n": stats.n})

    return Handler


def summary(stats: Stats) -> None:
    a = stats.arrivals
    print("\n" + "=" * 60 + "\nSummary\n" + "=" * 60)
    if not a:
        print("No batches received.")
        return
    dur = a[-1] - a[0]
    gaps = [(a[i - 1], a[i] - a[i - 1]) for i in range(1, len(a)) if a[i] - a[i - 1] > GAP_S]
    mins = dur / 60 if dur > 0 else None
    print("All requests, all phones (includes Sensor Logger's test-button batches; see per phone below)")
    print(f"Batches: {stats.n} over {dur:.1f} s (first to last arrival)")
    print(f"Batches per second: {(stats.n - 1) / dur:.2f}" if dur > 0 else "Batches per second: n/a (one batch)")
    if len(a) > 1:
        iv = sorted(a[i] - a[i - 1] for i in range(1, len(a)))
        print(f"Interval between batches: median {iv[len(iv) // 2]:.2f} s, max {iv[-1]:.2f} s")
    print(f"Gaps over {GAP_S:.0f} s: {len(gaps)}"
          + (f" (longest {max(g for _, g in gaps):.1f} s)" if gaps else ""))
    for start, g in gaps[:10]:
        print(f"  {datetime.fromtimestamp(start):%H:%M:%S} +{g:.1f} s")
    print(f"Data: {stats.raw_bytes / 1e6:.2f} MB raw, {stats.gz_bytes / 1e6:.2f} MB gzip"
          + (f"  ->  {stats.raw_bytes / 1e6 / mins:.2f} MB/min raw, {stats.gz_bytes / 1e6 / mins:.2f} MB/min gzip"
             if mins else ""))
    print(f"Paths: {dict(stats.paths)};  Authorization header on {stats.auth_seen} of {stats.n};"
          f"  not JSON: {stats.bad_json}")
    print(f"Top-level keys seen: {dict(stats.keys_seen)}")
    for k, vals in stats.ids_seen.items():
        print(f"ID field {k}: {len(vals)} distinct value(s)")
    if not stats.per_sensor:
        print("No objects with a \"name\" field found: open a saved file to see the format.")
    for dev in sorted(stats.dev_arrivals):
        da = stats.dev_arrivals[dev]
        span = da[-1] - da[0]
        iv = sorted(b - c for c, b in zip(da, da[1:], strict=False))
        dgaps = [g for g in iv if g > GAP_S]
        print(f"\nPhone {dev}: {len(da)} batches over {span:.1f} s"
              + (f", interval median {iv[len(iv) // 2]:.2f} s, max {iv[-1]:.2f} s" if iv else "")
              + f", gaps over {GAP_S:.0f} s: {len(dgaps)}"
              + (f", {stats.dev_bytes[dev] * (len(da) - 1) / len(da) / 1e6 / (span / 60):.2f} MB/min raw"
                 if span > 0 else ""))
        for (d, sess), ids in sorted(stats.msg_ids.items()):
            if d == dev:
                missing = sorted(set(range(min(ids), max(ids) + 1)) - set(ids))
                print(f"  session {sess}: messageId {min(ids)} to {max(ids)}, {len(ids)} received, "
                      f"{len(missing)} missing" + (f" {missing[:20]}" if missing else ""))
        print("  sensor                        samples   by arrival   by sample timestamps (unit guessed)")
        for (d, name), count in sorted(stats.per_sensor.items(), key=lambda x: -x[1]):
            if d != dev:
                continue
            by_arrival = f"{count * (len(da) - 1) / len(da) / span:7.1f} /s" if span > 0 else "    n/a  "
            lo, hi = stats.sensor_times.get((d, name), (float("inf"), float("-inf")))
            if hi > lo:
                unit, per_s = time_unit(hi)
                by_time = f"{(count - 1) / ((hi - lo) / per_s):7.1f} /s (time in {unit}?)"
            else:
                by_time = "n/a"
            print(f"  {name:<28} {count:>8,}   {by_arrival}   {by_time}")
    print(f"Saved to {stats.out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--summarise", type=Path, metavar="FOLDER",
                    help="re-summarise a saved test folder instead of listening")
    args = ap.parse_args()

    if args.summarise:
        folder = args.summarise
        stats = Stats(folder, write=False)
        for row in csv.DictReader(open(folder / "batches.csv")):
            stats.add(float(row["arrival_unix"]), row["path"], row["content_encoding"],
                      int(row["bytes_on_wire"]), (folder / row["file"]).read_bytes(),
                      row["auth_header"] == "True")
        summary(stats)
        return

    now = datetime.now()
    out = REPO / "data" / "raw" / "push-test" / f"{now:%Y-%m-%d}" / f"{now:%H%M%S}"
    out.mkdir(parents=True, exist_ok=True)
    stats = Stats(out)
    server = ThreadingHTTPServer(("0.0.0.0", args.port), make_handler(stats))
    # Ctrl+C or a plain `kill` both end with the summary (a shell can start background
    # jobs with Ctrl+C ignored, so the handler is set explicitly).
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))

    ip = lan_ip()
    print(f"Push receiver listening on port {args.port}")
    print(f"  In Sensor Logger, HTTP Push URL:  http://{ip}:{args.port}/data")
    print(f"  Check from the phone's browser:   http://{ip}:{args.port}/")
    print(f"  Saving to {out.relative_to(REPO)}/   (Ctrl+C to stop and summarise)\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        stats.csv.close() if stats.write else None
        summary(stats)


if __name__ == "__main__":
    sys.exit(main())
