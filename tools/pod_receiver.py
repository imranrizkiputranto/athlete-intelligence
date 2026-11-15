#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Receive run files uploaded by the pods over Wi-Fi (test T5).

Run this on the laptop, on the same Wi-Fi network as the pod. The pod's Wi-Fi
sync (hold the Boot button 3 s, or the 'wifi' serial command) sends each
unsynced file as:

  PUT /upload/<pod id>/<file name>
  X-Pod-Key: <shared key>      X-CRC32: <8 hex digits>      body: the file

The receiver checks the key, streams the body to disk, computes CRC-32 and
replies 200 {"ok": true, "crc32": "..."} only if it matches the pod's value.
The pod marks the file synced only after that reply. Files land in
data/raw/pods/<pod id>/ (git-ignored).

This stands in for the cloud API until option A or B is chosen; the pod side
only needs a different RECEIVER_URL later.

Usage:
  RUNPOD_KEY='same string as POD_API_KEY in secrets.h' uv run tools/pod_receiver.py
  uv run tools/pod_receiver.py --port 8080 --out data/raw/pods

Security (for the report): plain HTTP on the local network, a shared key in a
header, no TLS. Fine for a home network test; the cloud version needs HTTPS and
per-pod keys.

Written by Claude Code (AI), 2026-11-08.
"""

import argparse
import hmac
import json
import os
import re
import socket
import sys
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
POD_RE = re.compile(r"^[A-Za-z0-9_-]{1,12}$")
NAME_RE = re.compile(r"^(RUN\d{4}|TEST\d{4})\.BIN$")
MAX_BYTES = 200 * 1024 * 1024  # refuse anything larger than 200 MB


def lan_ip() -> str:
    """The laptop's address on the local network (no packets are sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class Handler(BaseHTTPRequestHandler):
    out_dir: Path = REPO_ROOT / "data" / "raw" / "pods"
    key: str = ""

    def reply(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # health check: open http://<ip>:<port>/ in a browser
        self.reply(200, {"ok": True, "service": "runpod receiver"})

    def do_PUT(self):
        parts = self.path.strip("/").split("/")
        if len(parts) != 3 or parts[0] != "upload" or not POD_RE.match(parts[1]) or not NAME_RE.match(parts[2]):
            return self.reply(400, {"ok": False, "error": "bad path, expected /upload/<pod>/<RUNnnnn.BIN>"})
        pod, name = parts[1], parts[2]
        if self.key and not hmac.compare_digest(self.headers.get("X-Pod-Key", ""), self.key):
            return self.reply(401, {"ok": False, "error": "bad key"})
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BYTES:
            return self.reply(411, {"ok": False, "error": "Content-Length required (max 200 MB)"})
        claimed = self.headers.get("X-CRC32", "").lower()

        dest = self.out_dir / pod
        dest.mkdir(parents=True, exist_ok=True)
        tmp = dest / (name + ".part")
        crc, got, t0 = 0, 0, time.time()
        with open(tmp, "wb") as f:
            while got < length:
                chunk = self.rfile.read(min(65536, length - got))
                if not chunk:
                    break
                crc = zlib.crc32(chunk, crc)
                f.write(chunk)
                got += len(chunk)
        secs = max(time.time() - t0, 1e-6)
        crc_hex = f"{crc & 0xFFFFFFFF:08x}"

        if got != length or crc_hex != claimed:
            tmp.unlink(missing_ok=True)
            print(f"REJECT {pod}/{name}: got {got} of {length} bytes, crc {crc_hex} vs pod {claimed}", flush=True)
            return self.reply(422, {"ok": False, "error": "incomplete or CRC mismatch", "crc32": crc_hex})

        tmp.replace(dest / name)
        print(f"SAVED  {pod}/{name}: {got} bytes in {secs:.1f} s ({got/1024/secs:.0f} KB/s), crc {crc_hex}", flush=True)
        return self.reply(200, {"ok": True, "crc32": crc_hex, "bytes": got})

    def log_message(self, fmt, *args):  # keep the console to our own lines
        pass


def main() -> None:
    ap = argparse.ArgumentParser(description="Receive pod uploads over Wi-Fi.")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "data" / "raw" / "pods")
    ap.add_argument("--no-key", action="store_true", help="accept uploads without a key (testing only)")
    args = ap.parse_args()

    key = os.environ.get("RUNPOD_KEY", "")
    if not key and not args.no_key:
        sys.exit("Set RUNPOD_KEY to the same value as POD_API_KEY in secrets.h (or use --no-key for a test).")
    Handler.out_dir = args.out
    Handler.key = "" if args.no_key else key

    server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    print(f"Receiver listening. Put this in secrets.h:  #define RECEIVER_URL \"http://{lan_ip()}:{args.port}\"")
    print(f"Saving to {args.out}. Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
