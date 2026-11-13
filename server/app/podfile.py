"""Read the 64-byte header of a pod run file (docs/contracts/pod-data-file.md section 4.1).

Only the fields the server needs to group files into runs. Full decoding is the
Pipeline's job (analysis/runpod/decode.py).
"""

import struct

HEADER_BYTES = 64


def _cstr(b: bytes) -> str:
    return b.split(b"\0", 1)[0].decode("ascii", errors="replace")


def read_header(raw: bytes) -> dict:
    if len(raw) < HEADER_BYTES or raw[:4] != b"RPOD":
        return {"valid": False}
    version = struct.unpack_from("<H", raw, 4)[0]
    h: dict = {"valid": True, "version": version, "sample_hz": struct.unpack_from("<H", raw, 8)[0]}
    if version == 1:
        h.update(run_number=None, start_unix=0, pod_id="", firmware=_cstr(raw[24:64]))
        return h
    run_number = struct.unpack_from("<H", raw, 14)[0]
    start_unix = struct.unpack_from("<I", raw, 24)[0]
    h.update(run_number=run_number, start_unix=start_unix, pod_id=_cstr(raw[28:40]))
    if version >= 3:
        foot = chr(raw[40]) if raw[40] else "U"
        h.update(foot=foot, clock_source=raw[41], start_unix_ms=struct.unpack_from("<H", raw, 44)[0],
                 firmware=_cstr(raw[46:64]))
    else:
        h.update(firmware=_cstr(raw[40:64]))
    return h
