#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
G9 V-Log permanent activation — PRIMING writes (RAM only).

Performs the two RAM writes that prime permanent V-Log L activation:
    0x06140000 (u16) = 0x0001     V-Log live gate ON
    0x081BFC68 (u32) = 0x00000001 config "dirty" flag -> block will be saved

BOTH writes are to DRAM and are REVERSIBLE (a battery pull reverts them).
This tool does NOT and CANNOT power the camera off. The irreversible commit
(the firmware flushing the block to flash) happens only when YOU power the
camera OFF *normally with the switch* afterwards.

Safety:
  * Requires --confirm-permanent or it refuses.
  * Pre-checks state (gate must be 0, magic 0x1234, dirty 0); aborts otherwise.
  * Each write uses read-expected -> write -> read-back-verify.
  * Hard-coded to exactly these two addresses/values. No arbitrary writes.

Run with the G9 in service mode (04DA:2370, WinUSB via Zadig):
    python g9_vlog_activate.py --confirm-permanent
"""
from __future__ import annotations

import argparse
import sys
import time

import usb.core
import usb.util

VID, PID = 0x04DA, 0x2370
EP_OUT, EP_IN = 0x01, 0x82
REQ_OP, REP_OP = 0x48, 0x49

GATE_ADDR, GATE_VAL = 0x06140000, 0x0001          # u16
DIRTY_ADDR, DIRTY_VAL = 0x081BFC68, 0x00000001    # u32
MAGIC_ADDR, MAGIC_VAL = 0x061401FE, 0x1234        # u16 (validity, read-only check)


def _backend():
    try:
        import usb.backend.libusb1 as libusb1
        be = libusb1.get_backend()
        if be is not None:
            return be
    except Exception:
        pass
    try:
        import libusb_package
        return libusb_package.get_libusb1_backend()
    except Exception:
        return None


def _csum(f: bytes) -> int:
    return sum(f[1:14]) & 0xFF


def _frame(addr: int, value: int, u32: bool, write: bool) -> bytes:
    f = bytearray(16)
    f[0], f[1], f[2], f[3] = 0x08, 0x00, 0xFF, REQ_OP
    f[4] = 0x01 if write else 0x00
    f[5] = 0x01 if u32 else 0x00
    f[6] = addr & 0xFF
    f[7] = (addr >> 8) & 0xFF
    f[8] = (addr >> 16) & 0xFF
    f[9] = (addr >> 24) & 0xFF
    f[10] = value & 0xFF
    f[11] = (value >> 8) & 0xFF
    if u32:
        f[12] = (value >> 16) & 0xFF
        f[13] = (value >> 24) & 0xFF
    f[14] = _csum(f)
    f[15] = 0x00
    return bytes(f)


class Client:
    def __init__(self, pause: float = 0.004):
        dev = usb.core.find(idVendor=VID, idProduct=PID, backend=_backend())
        if dev is None:
            raise SystemExit("No 04DA:2370 device - put the G9 in service mode first.")
        self.dev = dev
        self.pause = pause
        try:
            dev.set_configuration()
        except usb.core.USBError:
            pass
        usb.util.claim_interface(dev, 0)

    def _prep(self, idx):
        self.dev.ctrl_transfer(0x40, 0, 0, idx, None, timeout=1500)

    def _tx(self, req: bytes) -> bytes:
        self._prep(0)
        self.dev.write(EP_OUT, req, timeout=1500)
        time.sleep(self.pause)
        self._prep(1)
        head = bytes(self.dev.read(EP_IN, 1, timeout=1500))
        if head != b"\x08":
            raise ValueError(f"bad head {head.hex()}")
        self._prep(1)
        rep = bytes(self.dev.read(EP_IN, 16, timeout=1500))
        if rep[3] != REP_OP or rep[14] != _csum(rep):
            raise ValueError("bad reply frame")
        return rep

    def read(self, addr: int, u32: bool = False) -> int:
        rep = self._tx(_frame(addr, 0, u32, False))
        if u32:
            return rep[5] | rep[6] << 8 | rep[7] << 16 | rep[8] << 24
        return rep[5] | rep[6] << 8

    def write(self, addr: int, value: int, u32: bool = False) -> int:
        self._tx(_frame(addr, value, u32, True))
        return self.read(addr, u32)   # read-back

    def close(self):
        usb.util.release_interface(self.dev, 0)
        usb.util.dispose_resources(self.dev)


def main() -> int:
    ap = argparse.ArgumentParser(description="G9 V-Log priming writes (RAM, reversible).")
    ap.add_argument("--confirm-permanent", action="store_true",
                    help="required: you understand the normal power-off after this is a permanent flash write")
    args = ap.parse_args()

    if not args.confirm_permanent:
        print(__doc__)
        print(">> Refusing: re-run with --confirm-permanent to perform the two RAM writes.")
        return 1

    c = Client()
    try:
        g = c.read(GATE_ADDR); m = c.read(MAGIC_ADDR); d = c.read(DIRTY_ADDR, u32=True)
        print(f"pre-check: gate 0x{g:04x}  magic 0x{m:04x}  dirty 0x{d:08x}")
        if not (g == 0 and m == MAGIC_VAL and d == 0):
            print("ABORT: state is not the clean/unactivated baseline. No writes performed.",
                  file=sys.stderr)
            return 2

        g2 = c.write(GATE_ADDR, GATE_VAL, u32=False)
        print(f"wrote GATE  0x{GATE_ADDR:08x} <- 0x{GATE_VAL:04x}   read-back 0x{g2:04x}  "
              + ("OK" if g2 == GATE_VAL else "MISMATCH!"))
        if g2 != GATE_VAL:
            print("ABORT after gate write mismatch. (RAM only; battery pull reverts.)", file=sys.stderr)
            return 3

        d2 = c.write(DIRTY_ADDR, DIRTY_VAL, u32=True)
        print(f"wrote DIRTY 0x{DIRTY_ADDR:08x} <- 0x{DIRTY_VAL:08x}  read-back 0x{d2:08x}  "
              + ("OK" if d2 == DIRTY_VAL else "MISMATCH!"))
        if d2 != DIRTY_VAL:
            print("ABORT after dirty write mismatch. (RAM only; battery pull reverts.)", file=sys.stderr)
            return 4

        print("\nPRIMED (RAM only, still reversible by battery pull).")
        print("To COMMIT permanently: wait ~30 s, then power the camera OFF *normally with the switch*")
        print("(do NOT battery-pull as the first shutdown). Then power on normally and check")
        print("Photo Style -> V-Log L.")
    finally:
        c.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
