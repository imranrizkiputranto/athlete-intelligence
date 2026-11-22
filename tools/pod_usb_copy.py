#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyserial>=3.5"]
# ///
"""Copy run files from a pod to the laptop over the USB cable (test T7).

Talks to firmware/pod_logger over USB serial:
  list              -> LIST BEGIN / FILE NAME SIZE synced|unsynced / LIST END
  blk NAME OFF LEN  -> BLK NAME OFF N CRC, then N raw bytes (8 KB blocks, each
                       CRC-checked and re-requested if damaged; v0.1.1+)
  ack NAME CRC      -> SYNCED NAME   (pod marks the file synced; nothing is deleted)

A file is saved under data/raw/pods/<pod id>/ after every block passes its CRC-32;
the pod then checks the whole-file CRC on 'ack' before marking it synced.
Blocks exist because the ESP32-C6 USB serial driver can silently drop bytes
(docs/worklog.md, 15 Nov).

Usage:
  uv run tools/pod_usb_copy.py                  # copy all unsynced files
  uv run tools/pod_usb_copy.py --all            # copy every file again
  uv run tools/pod_usb_copy.py --file RUN0003.BIN
  uv run tools/pod_usb_copy.py --list           # only list what is on the pod
  uv run tools/pod_usb_copy.py --logs           # also copy the SD logs (v0.2.1+)
  uv run tools/pod_usb_copy.py --port /dev/cu.usbmodem14201

uv installs pyserial from the header above. Close the Arduino Serial Monitor first:
only one program can hold the port.

Written by Claude Code (AI), 2026-11-08.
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


def status(ser: serial.Serial, wait_s: float = 180) -> dict:
    """Pod status. Waits while the pod is busy with Wi-Fi (v0.2 tries Wi-Fi at wake)."""
    end = time.time() + wait_s
    told = False
    while True:
        send(ser, "status")
        line = wait_for(ser, ["STATUS"])
        if not line.startswith("ERR busy_syncing"):
            break
        if time.time() > end:
            sys.exit("The pod stayed busy with Wi-Fi; try again, or press Reset and copy before it connects.")
        if not told:
            print("Pod is busy with Wi-Fi (uploading or setting the clock); waiting...")
            told = True
        time.sleep(2)
        drain(ser)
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


BLOCK = 8192        # bytes per block (pod maximum 8192)
BLOCK_RETRIES = 10  # attempts per block before giving up on the file


def drain(ser: serial.Serial, quiet: float = 0.2) -> None:
    """Discard input until the line has been quiet for `quiet` seconds."""
    old = ser.timeout
    ser.timeout = quiet
    while ser.read(65536):
        pass
    ser.timeout = old


def get_block(ser: serial.Serial, name: str, off: int, length: int) -> bytes:
    """One block: 'blk NAME OFF LEN' -> 'BLK NAME OFF N CRC' + N bytes, CRC-checked."""
    send(ser, f"blk {name} {off} {length}")
    head = wait_for(ser, ["BLK "], timeout=5)
    if head.startswith("ERR"):
        raise RuntimeError(head)
    parts = head.split()
    if len(parts) != 5 or parts[1] != name or int(parts[2]) != off:
        raise ValueError(f"bad block header {head!r}")
    n, crc = int(parts[3]), parts[4].lower()
    ser.timeout = 1   # an 8 KB block takes about 20 ms; a short block means bytes were dropped
    data = ser.read(n)
    if len(data) != n:
        raise ValueError(f"block at {off}: {len(data)} of {n} bytes")
    if f"{zlib.crc32(data) & 0xFFFFFFFF:08x}" != crc:
        raise ValueError(f"block at {off}: CRC mismatch")
    return data


def get_file(ser: serial.Serial, name: str, expected_size: int):
    """Fetch a file block by block, re-requesting damaged blocks (firmware v0.1.1+).

    Returns (data, our_crc, seconds, retries). The pod checks our whole-file CRC on 'ack'.
    """
    data = bytearray()
    retries = 0
    t0 = time.time()
    while len(data) < expected_size:
        off = len(data)
        for attempt in range(BLOCK_RETRIES):
            try:
                block = get_block(ser, name, off, min(BLOCK, expected_size - off))
                break
            except (ValueError, TimeoutError) as exc:
                retries += 1
                print(f"\n  retry {attempt + 1}: {exc}", end="")
                drain(ser)
        else:
            raise RuntimeError(f"block at {off} failed {BLOCK_RETRIES} times")
        if not block:
            raise RuntimeError(f"file ended early at {off} of {expected_size} bytes")
        data.extend(block)
        pct = 100 * len(data) / expected_size if expected_size else 100
        print(f"\r  {name}: {len(data)/1e6:6.2f} of {expected_size/1e6:.2f} MB ({pct:5.1f}%)", end="", flush=True)
    print()
    our_crc = f"{zlib.crc32(data) & 0xFFFFFFFF:08x}"
    return bytes(data), our_crc, time.time() - t0, retries


LOG_FILES = ("RUNLOG.CSV", "SYNCLOG.CSV", "BATTLOG.CSV", "SYNCED.TXT")


def copy_logs(ser: serial.Serial, dest: Path) -> None:
    """Copy the pod's SD logs (they keep growing, so each copy replaces the last)."""
    dest = dest / "logs"
    dest.mkdir(parents=True, exist_ok=True)
    for name in LOG_FILES:
        send(ser, f"size {name}")
        line = wait_for(ser, ["SIZE "])
        if line.startswith("ERR"):
            print(f"  logs: the pod does not support log download ({line}); needs firmware v0.2.1 or later")
            return
        size = int(line.split()[2])
        if size < 0:
            print(f"  {name}: not on the pod yet")
            continue
        data, crc, secs, retries = get_file(ser, name, size)
        tmp = dest / (name + ".part")
        tmp.write_bytes(data)
        tmp.replace(dest / name)
        print(f"  saved {dest / name}  {size} bytes, CRC {crc}, {retries} block retries")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", help="serial port, e.g. /dev/cu.usbmodem14201")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="destination folder")
    ap.add_argument("--all", action="store_true", help="copy files already marked synced too")
    ap.add_argument("--file", help="copy only this file")
    ap.add_argument("--list", action="store_true", help="list files and exit")
    ap.add_argument("--no-ack", action="store_true", help="do not mark files synced on the pod")
    ap.add_argument("--logs", action="store_true",
                    help="also copy RUNLOG.CSV, SYNCLOG.CSV, BATTLOG.CSV and SYNCED.TXT into <pod>/logs/ (firmware v0.2.1+)")
    args = ap.parse_args()

    ser = open_port(args.port or find_port())
    st = status(ser)
    pod = st.get("pod", "pod")
    print(f"Pod {pod}, firmware {st.get('fw', '?')}, state {st.get('state')}, battery {st.get('vbat')} V")
    if st.get("fw", "") in ("pod_logger v0.1", "?"):
        sys.exit("This script needs pod_logger v0.1.1 or later (block transfer). Upload the new firmware first.")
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
        if args.logs:
            copy_logs(ser, args.out / pod)
        return

    dest = args.out / pod
    dest.mkdir(parents=True, exist_ok=True)
    total_bytes, total_s, failures = 0, 0.0, 0
    for name, size, _ in todo:
        try:
            data, our_crc, secs, retries = get_file(ser, name, size)
        except Exception as exc:  # noqa: BLE001 - report and continue with the next file
            print(f"\n  FAILED {name}: {exc}")
            failures += 1
            drain(ser)
            continue
        target = dest / name
        if target.exists() and f"{zlib.crc32(target.read_bytes()) & 0xFFFFFFFF:08x}" != our_crc:
            # Same name, different file (e.g. a new SD card restarting at RUN0001): keep both,
            # as the App server does (upload.md section 5). Never overwrite a different run.
            target = dest / f"{Path(name).stem}_{our_crc}{Path(name).suffix}"
            print(f"  note: {name} already on the laptop with different contents; saving as {target.name}")
        tmp = dest / (target.name + ".part")
        tmp.write_bytes(data)
        tmp.replace(target)
        name_saved = target
        rate = len(data) / 1024 / secs if secs else 0
        total_bytes += len(data); total_s += secs
        msg = (f"  saved {name_saved}  {len(data)} bytes in {secs:.1f} s ({rate:.0f} KB/s), "
               f"CRC {our_crc}, {retries} block retries")
        if not args.no_ack:
            send(ser, f"ack {name} {our_crc}")
            reply = wait_for(ser, ["SYNCED", "ERR"])
            if reply.startswith("SYNCED"):
                msg += "  [pod CRC matches; marked synced]"
            else:
                msg += f"  [pod: {reply}; NOT marked synced]"
                failures += 1
        print(msg)

    if args.logs:                       # last, so SYNCLOG includes this session's copies
        copy_logs(ser, args.out / pod)
    if total_s:
        print(f"Done: {total_bytes/1e6:.2f} MB in {total_s:.1f} s, {total_bytes/1024/total_s:.0f} KB/s average; "
              f"{failures} failed.")
    ser.close()
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
