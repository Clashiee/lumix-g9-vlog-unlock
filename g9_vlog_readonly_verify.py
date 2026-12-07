#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
G9 V-Log persistence hypothesis — READ-ONLY verification probe.

WHAT THIS IS
------------
A strictly read-only probe of the Panasonic Lumix DC-G9 (firmware v2.7) USB
service interface. It confirms, WITHOUT writing anything, the addresses that a
static Ghidra analysis identified as the V-Log-L persistence mechanism:

    0x06140000  (u16)  V-Log live gate      expected 0  (!=1 => V-Log OFF/unactivated)
    0x061401FE  (u16)  config-block magic   expected 0x1234 (block valid/loaded)
    0x081BFC68  (u32)  save "dirty" flag    expected 0  (clean, nothing pending)

Plus a comms-sanity read of a value the anthtogs project documents:
    0x06418BB0  (u32)  AVIO_FB_PUBLISH      expected 0x0004B570 or 0xB646F257

SAFETY
------
This file implements ONLY the read opcode. The service protocol's write bit is
hard-wired to 0 in build_read_frame(); there is NO function anywhere in this
file that can write camera memory. Reads on this interface are non-destructive
(the same class of read the GH5 "preflight" uses). It still only runs in
service mode and is unofficial community research — use at your own risk.

PROTOCOL (confirmed from anthtogs/lumix-g9-ram-unlocker cli/g9_ram_tool.c)
    USB id 04DA:2370, interface 0 (class 0xFF / sub 0xA0 / proto 0xB0),
    bulk OUT 0x01, bulk IN 0x82. Vendor control 0x40,req0,val0,index=dir
    (0 before OUT, 1 before each IN). 16-byte frame:
      [0]=0x08 [1]=0x00 [2]=0xFF [3]=0x48 [4]=write?(0=read) [5]=u32?(0=16bit)
      [6..9]=addr LE  [10..11]=value LE(0 for read)  [12..13]=upper16(0)
      [14]=checksum=sum(bytes[1:14])&0xFF  [15]=0x00
    Reply: 1-byte 0x08, then 16-byte frame with [3]=0x49, value in [5..6]
    (+[7..8] for 32-bit).

REQUIREMENTS
    pip install pyusb   (and a libusb-1.0 backend)
    Windows: bind the "DC-G9" (04DA 2370) service device to WinUSB via Zadig.

ENTER SERVICE MODE
    Mode dial P, drive dial Single. Hold Playback (>) + AF/AE LOCK while
    switching power ON. Then connect USB.
"""
from __future__ import annotations

import argparse
import sys
import time

try:
    import usb.core
    import usb.util
except ImportError:
    sys.exit("pyusb not installed. Run:  pip install pyusb   (needs a libusb-1.0 backend)")

VID = 0x04DA
PID = 0x2370
EP_OUT = 0x01
EP_IN = 0x82

REQ_OP = 0x48   # memory access request
REP_OP = 0x49   # memory access reply


def _resolve_backend():
    """Find a libusb-1.0 backend; fall back to the bundled one from libusb-package."""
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


# --------------------------------------------------------------- framing (READ ONLY)

def _checksum(frame: bytes) -> int:
    # sum of bytes [1..13] inclusive, modulo 256
    return sum(frame[1:14]) & 0xFF


def build_read_frame(addr: int, u32: bool) -> bytes:
    """Build a 16-byte REQUEST frame. The write bit (index 4) is HARD-WIRED to 0.
    This function cannot produce a write command."""
    f = bytearray(16)
    f[0] = 0x08
    f[1] = 0x00
    f[2] = 0xFF
    f[3] = REQ_OP
    f[4] = 0x00                      # <-- 0 = READ, never anything else
    f[5] = 0x01 if u32 else 0x00     # width
    f[6] = addr & 0xFF
    f[7] = (addr >> 8) & 0xFF
    f[8] = (addr >> 16) & 0xFF
    f[9] = (addr >> 24) & 0xFF
    # [10..13] stay 0 (value / upper16 unused for reads)
    f[14] = _checksum(f)
    f[15] = 0x00
    return bytes(f)


def validate_reply(frame: bytes) -> None:
    if len(frame) != 16:
        raise ValueError(f"reply length {len(frame)} != 16")
    if frame[0] != 0x08:
        raise ValueError(f"reply[0]={frame[0]:#04x} != 0x08")
    if frame[2] != 0xFF:
        raise ValueError(f"reply[2]={frame[2]:#04x} != 0xFF")
    if frame[3] != REP_OP:
        raise ValueError(f"reply[3]={frame[3]:#04x} != {REP_OP:#04x} (not a read reply)")
    if frame[15] != 0x00:
        raise ValueError("reply missing terminator")
    if frame[14] != _checksum(frame):
        raise ValueError("reply checksum mismatch")


# --------------------------------------------------------------- transport

class ServiceRO:
    """Read-only service client. Deliberately exposes no write method."""

    def __init__(self, pause: float = 0.004):
        dev = usb.core.find(idVendor=VID, idProduct=PID, backend=_resolve_backend())
        if dev is None:
            raise SystemExit(
                f"No {VID:04x}:{PID:04x} device found.\n"
                "  - Is the G9 in SERVICE mode? (P / Single, hold Playback+AF/AE LOCK, power ON)\n"
                "  - Windows: bind 'DC-G9' to WinUSB via Zadig.")
        self.dev = dev
        self.pause = pause
        try:
            dev.set_configuration()
        except usb.core.USBError:
            pass
        usb.util.claim_interface(dev, 0)

    def _prepare(self, index: int) -> None:
        self.dev.ctrl_transfer(0x40, 0, 0, index, None, timeout=1500)

    def _transact(self, request: bytes) -> bytes:
        self._prepare(0)
        self.dev.write(EP_OUT, request, timeout=1500)
        time.sleep(self.pause)
        self._prepare(1)
        head = bytes(self.dev.read(EP_IN, 1, timeout=1500))
        if head != b"\x08":
            raise ValueError(f"response head {head.hex()} != 08")
        self._prepare(1)
        frame = bytes(self.dev.read(EP_IN, 16, timeout=1500))
        validate_reply(frame)
        return frame

    def read_word(self, addr: int, u32: bool = False, retries: int = 3) -> int:
        last = None
        for attempt in range(1, retries + 1):
            try:
                rep = self._transact(build_read_frame(addr, u32))
                if u32:
                    return rep[5] | (rep[6] << 8) | (rep[7] << 16) | (rep[8] << 24)
                return rep[5] | (rep[6] << 8)
            except Exception as exc:  # noqa: BLE001
                last = exc
                try:
                    self.dev.clear_halt(EP_IN)
                    self.dev.clear_halt(EP_OUT)
                except Exception:
                    pass
                time.sleep(0.012)
        raise RuntimeError(f"read {addr:#010x} failed after {retries} tries: {last}")

    def close(self) -> None:
        usb.util.release_interface(self.dev, 0)
        usb.util.dispose_resources(self.dev)


# --------------------------------------------------------------- checks

CHECKS = [
    # (label, addr, u32, predicate, expectation-text)
    ("comms sanity  AVIO_FB_PUBLISH", 0x06418BB0, True,
     lambda v: v in (0x0004B570, 0xB646F257), "0x0004B570 or 0xB646F257"),
    ("V-Log live gate",              0x06140000, False,
     lambda v: v != 1, "0 / not 1  (V-Log OFF = unactivated)"),
    ("config-block magic",           0x061401FE, False,
     lambda v: v == 0x1234, "0x1234  (block valid/loaded)"),
    ("save 'dirty' flag",            0x081BFC68, True,
     lambda v: v == 0, "0  (clean)"),
]


def run_checks(svc: ServiceRO) -> int:
    print("G9 V-Log persistence — READ-ONLY verification (no writes performed)\n")
    all_ok = True
    for label, addr, u32, pred, exp in CHECKS:
        try:
            v = svc.read_word(addr, u32=u32)
        except Exception as exc:  # noqa: BLE001
            print(f"  [ERR ] {label:<28} {addr:#010x}: {exc}")
            all_ok = False
            continue
        width = "%08X" % v if u32 else "%04X" % v
        ok = bool(pred(v))
        all_ok &= ok
        print(f"  [{'OK ' if ok else 'HMM'}] {label:<28} {addr:#010x} = 0x{width}   expect {exp}")

    print()
    print("Backup block head (0x06140200..0x0614020F), read-only:")
    try:
        head = " ".join("%04X" % svc.read_word(0x06140200 + i, u32=False) for i in range(0, 16, 2))
        print("   " + head)
    except Exception as exc:  # noqa: BLE001
        print(f"   (read failed: {exc})")

    print()
    if all_ok:
        print("RESULT: all expectations met — the Ghidra-derived model matches this body.")
        print("        (This only VERIFIES. It writes nothing. The activation write is a")
        print("         separate, high-risk, permanent-NVRAM step — not part of this tool.)")
    else:
        print("RESULT: at least one value was unexpected. STOP — do not attempt any write;")
        print("        the model does not match this body/firmware as assumed.")
    return 0 if all_ok else 2


def main() -> int:
    ap = argparse.ArgumentParser(description="READ-ONLY G9 service probe (no write capability).")
    ap.add_argument("--read", metavar="ADDR", help="ad-hoc read of one hex address (read-only)")
    ap.add_argument("--u32", action="store_true", help="read 32-bit for --read (default 16-bit)")
    ap.add_argument("--pause", type=float, default=0.004, help="seconds between request and reply")
    args = ap.parse_args()

    svc = ServiceRO(pause=args.pause)
    try:
        if args.read:
            addr = int(args.read, 0)
            v = svc.read_word(addr, u32=args.u32)
            print(f"{addr:#010x} = 0x{('%08X' % v) if args.u32 else ('%04X' % v)}")
            return 0
        return run_checks(svc)
    finally:
        svc.close()


if __name__ == "__main__":
    raise SystemExit(main())
