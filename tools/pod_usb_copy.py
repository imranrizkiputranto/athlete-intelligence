#!/usr/bin/env python3
"""Copy run files from a pod to the laptop over the USB cable (test T7).

Talks to firmware/pod_logger over USB serial:
  list              -> LIST BEGIN / FILE NAME SIZE synced|unsynced / LIST END
  get NAME          -> DATA NAME SIZE, SIZE raw bytes, CRC xxxxxxxx
  ack NAME CRC      -> SYNCED NAME   (pod marks the file synced; nothing is deleted)

A file is saved under data/raw/pods/<pod id>/ only if its CRC-32 matches the
pod's, and only then is the pod told to mark it synced.

Usage:
  python3 tools/pod_usb_copy.py                  # copy all unsynced files
  python3 tools/pod_usb_copy.py --all            # copy every file again
  python3 tools/pod_usb_copy.py --file RUN0003.BIN
  python3 tools/pod_usb_copy.py --list           # only list what is on the pod
  python3 tools/pod_usb_copy.py --port /dev/cu.usbmodem14201

Needs pyserial (pip install pyserial). Close the Arduino Serial Monitor first:
only one program can hold the port.

Written by Claude Code (AI), 2026-11-08. See docs/ai-use.md.
"""

import argparse
import glob
import shlex
import sys
import time
import zlib
from pathlib import Path

import serial  # pyserial

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO_ROOT / "data" / "raw" / "pods"


def find_port() -> str:
    ports = sorted(glob.glob("/dev/cu.usbmodem*"))
    if len(ports) == 1:
        return ports[0]
    if not ports:
        sys.exit("No /dev/cu.usbmodem* port found. Is the pod plugged in? Use --port.")
    sys.exit(f"Several ports found {ports}; choose one with --port.")


def open_port(port: str) -> serial.Serial:
    # Keep DTR and RTS low when opening: on the ESP32-C6's USB serial they can
    # reset the chip, which would interrupt a recording.
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = 115200
    ser.timeout = 5
    ser.dtr = False
    ser.rts = False
    ser.open()
    time.sleep(0.3)
    ser.reset_input_buffer()
    return ser


def send(ser: serial.Serial, line: str) -> None:
    ser.write((line + "\n").encode("ascii"))
    ser.flush()


def read_line(ser: serial.Serial, timeout: float = 10.0) -> str:
    """Read one line, skipping anything that is not part of the protocol reply."""
    end = time.time() + timeout
    while time.time() < end:
        raw = ser.readline()
        if raw:
            return raw.decode("ascii", errors="replace").strip()
    raise TimeoutError("no reply from the pod")


def wait_for(ser: serial.Serial, prefixes, timeout: float = 10.0) -> str:
    end = time.time() + timeout
    while time.time() < end:
        line = read_line(ser, max(0.1, end - time.time()))
        if line.startswith(tuple(prefixes)) or line.startswith("ERR"):
            return line
    raise TimeoutError(f"no {prefixes} reply")


def status(ser: serial.Serial) -> dict:
    send(ser, "status")
    line = wait_for(ser, ["STATUS"])
    fields = {}
    for part in shlex.split(line)[1:]:   # shlex keeps fw="pod_logger v0.1" together
        if "=" in part:
            k, v = part.split("=", 1)
            fields[k] = v
    return fields


def list_files(ser: serial.Serial):
    send(ser, "list")
    line = wait_for(ser, ["LIST BEGIN"])
    if line.startswith("ERR"):
        sys.exit(f"Pod refused: {line}")
    files = []
    while True:
        line = read_line(ser)
        if line == "LIST END":
            return files
        if line.startswith("FILE "):
            _, name, size, sync = line.split()
            files.append((name, int(size), sync == "synced"))


def get_file(ser: serial.Serial, name: str, expected_size: int):
    send(ser, f"get {name}")
    header = wait_for(ser, ["DATA "], timeout=15)
    if header.startswith("ERR"):
        raise RuntimeError(header)
    _, got_name, size_text = header.split()
    size = int(size_text)
    if got_name != name or size != expected_size:
        raise RuntimeError(f"unexpected header {header!r}")

    data = bytearray()
    t0 = time.time()
    ser.timeout = 10
    while len(data) < size:
        chunk = ser.read(min(65536, size - len(data)))
        if not chunk:
            raise TimeoutError(f"transfer stalled at {len(data)} of {size} bytes")
        data.extend(chunk)
        pct = 100 * len(data) / size if size else 100
        print(f"\r  {name}: {len(data)/1e6:6.2f} of {size/1e6:.2f} MB ({pct:5.1f}%)", end="", flush=True)
    seconds = time.time() - t0
    trailer = read_line(ser)
    print()
    if not trailer.startswith("CRC "):
        raise RuntimeError(f"missing CRC trailer, got {trailer!r}")
    pod_crc = trailer.split()[1].lower()
    our_crc = f"{zlib.crc32(data) & 0xFFFFFFFF:08x}"
    return bytes(data), pod_crc, our_crc, seconds


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", help="serial port, e.g. /dev/cu.usbmodem14201")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="destination folder")
    ap.add_argument("--all", action="store_true", help="copy files already marked synced too")
    ap.add_argument("--file", help="copy only this file")
    ap.add_argument("--list", action="store_true", help="list files and exit")
    ap.add_argument("--no-ack", action="store_true", help="do not mark files synced on the pod")
    args = ap.parse_args()

    ser = open_port(args.port or find_port())
    st = status(ser)
    pod = st.get("pod", "pod")
    print(f"Pod {pod}, firmware {st.get('fw', '?')}, state {st.get('state')}, battery {st.get('vbat')} V")
    if st.get("state") == "recording":
        sys.exit("The pod is recording. Stop the run (button or 'stop') before copying.")

    files = list_files(ser)
    for name, size, synced in files:
        print(f"  {name:14s} {size/1e6:8.2f} MB  {'synced' if synced else 'unsynced'}")
    if args.list:
        return

    todo = [f for f in files if (args.file == f[0]) or (not args.file and (args.all or not f[2]))]
    if not todo:
        print("Nothing to copy.")
        return

    dest = args.out / pod
    dest.mkdir(parents=True, exist_ok=True)
    total_bytes, total_s, failures = 0, 0.0, 0
    for name, size, _ in todo:
        try:
            data, pod_crc, our_crc, secs = get_file(ser, name, size)
        except Exception as exc:  # noqa: BLE001 - report and continue with the next file
            print(f"  FAILED {name}: {exc}")
            failures += 1
            ser.reset_input_buffer()
            continue
        if pod_crc != our_crc:
            print(f"  FAILED {name}: CRC mismatch (pod {pod_crc}, laptop {our_crc}); not saved")
            failures += 1
            continue
        tmp = dest / (name + ".part")
        tmp.write_bytes(data)
        tmp.replace(dest / name)
        rate = len(data) / 1024 / secs if secs else 0
        total_bytes += len(data); total_s += secs
        msg = f"  saved {dest / name}  {len(data)} bytes in {secs:.1f} s ({rate:.0f} KB/s), CRC {our_crc}"
        if not args.no_ack:
            send(ser, f"ack {name} {our_crc}")
            reply = wait_for(ser, ["SYNCED", "ERR"])
            msg += "  [marked synced]" if reply.startswith("SYNCED") else f"  [pod: {reply}]"
        print(msg)

    if total_s:
        print(f"Done: {total_bytes/1e6:.2f} MB in {total_s:.1f} s, {total_bytes/1024/total_s:.0f} KB/s average; "
              f"{failures} failed.")
    ser.close()
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
