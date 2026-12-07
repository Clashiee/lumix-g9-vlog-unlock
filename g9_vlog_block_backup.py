#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
G9 V-Log config-block backup — READ-ONLY.

Dumps the 512-byte V-Log config block (primary 0x06140000 + backup 0x06140200,
= 0x06140000..0x061403FF, 1024 bytes) from the G9 service interface to a file,
so the exact original bytes are preserved before anyone ever contemplates a write.

It reuses ServiceRO from g9_vlog_readonly_verify.py, which has NO write method.
This file, too, contains no write capability. Reads are non-destructive.

Run with the G9 in service mode (04DA:2370, WinUSB via Zadig):
    python g9_vlog_block_backup.py
"""
from __future__ import annotations

import datetime
import hashlib
import sys

from g9_vlog_readonly_verify import ServiceRO  # read-only client (no write method)

PRIMARY = 0x06140000
LEN = 0x400            # cover primary (0x200) + backup (0x200)
FLASH_PRIMARY = 0x42500000   # exploratory read-only probe only


def dump_region(svc: ServiceRO, start: int, length: int) -> bytes:
    out = bytearray()
    for off in range(0, length, 4):
        w = svc.read_word(start + off, u32=True)
        out += bytes((w & 0xFF, (w >> 8) & 0xFF, (w >> 16) & 0xFF, (w >> 24) & 0xFF))
    return bytes(out)


def hexdump(data: bytes, base: int) -> str:
    lines = []
    for i in range(0, len(data), 16):
        chunk = data[i:i + 16]
        hexs = " ".join("%02x" % b for b in chunk)
        asci = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append("%08x  %-47s  %s" % (base + i, hexs, asci))
    return "\n".join(lines)


def main() -> int:
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    binpath = f"g9_vlog_block_backup_{ts}.bin"
    logpath = f"g9_vlog_block_backup_{ts}.txt"

    svc = ServiceRO()
    try:
        print(f"Reading 0x{PRIMARY:08x}..0x{PRIMARY+LEN-1:08x} ({LEN} bytes), read-only...")
        data = dump_region(svc, PRIMARY, LEN)

        # exploratory: is the flash-backed copy directly readable? (read-only, best effort)
        flash_note = ""
        try:
            fw = [svc.read_word(FLASH_PRIMARY + i * 4, u32=True) for i in range(4)]
            flash_note = "flash 0x%08x first 4 words: %s" % (
                FLASH_PRIMARY, " ".join("%08x" % w for w in fw))
        except Exception as exc:  # noqa: BLE001
            flash_note = f"flash 0x{FLASH_PRIMARY:08x} not directly readable via service iface ({exc})"
    finally:
        svc.close()

    with open(binpath, "wb") as fh:
        fh.write(data)

    sha = hashlib.sha256(data).hexdigest()
    gate = data[0] | (data[1] << 8)
    magic = data[0x1FE] | (data[0x1FF] << 8)
    bk_gate = data[0x200] | (data[0x201] << 8)
    bk_magic = data[0x3FE] | (data[0x3FF] << 8)

    report = []
    report.append(f"G9 V-Log config-block backup  ({ts})")
    report.append(f"region : 0x{PRIMARY:08x}..0x{PRIMARY+LEN-1:08x} ({LEN} bytes)")
    report.append(f"sha256 : {sha}")
    report.append(f"primary gate  [+0x000] = 0x{gate:04x}   (0 = V-Log off)")
    report.append(f"primary magic [+0x1fe] = 0x{magic:04x}   (expect 0x1234)")
    report.append(f"backup  gate  [+0x200] = 0x{bk_gate:04x}")
    report.append(f"backup  magic [+0x3fe] = 0x{bk_magic:04x}")
    report.append(flash_note)
    report.append("")
    report.append(hexdump(data, PRIMARY))
    text = "\n".join(report)

    with open(logpath, "w", encoding="utf-8") as fh:
        fh.write(text + "\n")

    print(text)
    print()
    print(f"Saved raw bytes : {binpath}")
    print(f"Saved hexdump   : {logpath}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
