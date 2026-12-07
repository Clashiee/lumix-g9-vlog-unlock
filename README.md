# Lumix DC-G9 — Permanent V-Log L Unlock (firmware 2.7)

Community reverse-engineering tooling that permanently enables **V-Log L** (plus
View Assist and the Waveform Monitor — the full **DMW-SFU1** package) on the
original Panasonic **Lumix DC-G9** running firmware **2.7 (MC471)**, the final
release for this body.

Unlike a RAM-loader / auto-injector approach, this flips a single persistent
config flag that the camera flushes to its internal Flash-ROM on a normal
power-off. **It survives power-cycles, battery pulls and cold boots** — it is
applied once and then it is just on. Firmware 2.7 is the last release ever for
the G9, so no future update will clobber it.

> **Verified on real hardware** (one DC-G9, **NTSC** region, firmware 2.7):
> read-only probe → backup → two priming writes → normal power-off → V-Log L
> appears in Photo Style and persists through a battery-pull cold boot.

---

## ⚠️ Read this first

- **This repository contains NO Panasonic firmware** and never will. It ships
  only the research scripts. You run them against *your own* camera.
- This is **unofficial, unsupported community research.** It bypasses a paid
  license upgrade (DMW-SFU1) on hardware you own. Use it only on a camera you
  own, at your own risk — it can void warranty and may be legally grey in your
  jurisdiction.
- The activation performs a **permanent Flash-ROM write.** There is no vendor
  "undo." The priming writes themselves are RAM-only and revert on a battery
  pull; the irreversible step is *your* normal power-off afterwards.
- Only confirmed on **DC-G9 (original) / firmware 2.7**. The addresses are
  firmware-specific. Do **not** assume they are valid for the G9 II, GH5, GH5 II,
  S-series, or any other firmware version.
- Verification was done on an **NTSC-region** body. PAL-region bodies are very
  likely identical (V-Log availability is independent of the NTSC/PAL region
  seed), but this is **untested** — if you have a PAL body, run the read-only
  verification first and proceed with extra care.
- If the read-only verification (`g9_vlog_readonly_verify.py`) reports anything
  unexpected: **stop.** The model does not match your body and you should not
  write.

---

## How it works

Firmware 2.7 keeps a set of small configuration blocks in RAM, each paired with
a Flash-ROM handle in a table. On a clean power-off the firmware flushes any
block whose "dirty" flag is set back to flash. V-Log availability is gated by a
single word inside one of those blocks:

| What | Address | Width | Meaning |
|------|---------|-------|---------|
| V-Log live gate | `0x06140000` | u16 | `1` = V-Log L enabled |
| Config-block magic | `0x061401FE` | u16 | `0x1234` = block valid / loaded |
| Save "dirty" flag | `0x081BFC68` | u32 | `1` = block will be flushed on power-off |
| Comms sanity (AVIO_FB_PUBLISH) | `0x06418BB0` | u32 | expect `0x0004B570` or `0xB646F257` |

The config block containing the gate is `0x06140000` (primary) / `0x06140200`
(backup), persisted to flash handles `0x42500000` / `0x42520000` via the table
at `0x064dce00`.

**Activation = set the gate to 1, mark the block dirty, then power off normally**
so the firmware flushes it to flash. That's it.

### Service protocol

The scripts talk to the G9's silent USB service interface (the same transport
the [anthtogs RAM unlocker](https://github.com/anthtogs) uses):

- USB id **`04DA:2370`**, interface 0 (class `0xFF` / sub `0xA0` / proto `0xB0`)
- bulk OUT `0x01`, bulk IN `0x82`
- vendor control `0x40, req 0, val 0, index=direction` (0 before OUT, 1 before each IN)
- 16-byte memory-access frame, opcode `0x48` (request) / `0x49` (reply):

```
[0]=0x08 [1]=0x00 [2]=0xFF [3]=0x48 [4]=write?(0=read) [5]=u32?(0=16bit)
[6..9]=addr LE  [10..11]=value LE  [12..13]=upper16  [14]=checksum=sum(bytes[1:14])&0xFF  [15]=0x00
```

---

## Requirements

- Panasonic **Lumix DC-G9** (original), firmware **2.7**
- Windows (tested) with [Zadig](https://zadig.akeo.ie/) to bind the service
  device to **WinUSB**
- Python 3.8+ and the Python deps: `pip install -r requirements.txt`
  (`pyusb` + `libusb-package` for a bundled libusb-1.0 backend)

## Entering service mode

1. Mode dial **P**, drive dial **Single**.
2. Hold **Playback (▶) + AF/AE LOCK** while switching the camera **ON** (keep
   holding briefly).
3. **Then** connect USB. The camera should enumerate as `04DA:2370` (not `2382`,
   which is normal mode).
4. In Zadig, select the **DC-G9 (04DA 2370)** device and install the **WinUSB**
   driver (once).

## Usage

```bash
pip install -r requirements.txt

# 1. Read-only sanity + model match. Writes nothing.
python g9_vlog_readonly_verify.py

# 2. Back up the original config block before touching anything (read-only).
python g9_vlog_block_backup.py

# 3. Prime the two RAM writes (gate=1, dirty=1). Still reversible at this point.
python g9_vlog_activate.py --confirm-permanent

# 4. Wait ~30 s, then power the camera OFF *normally with the switch*
#    (do NOT battery-pull first). This is the step that flushes to flash.

# 5. Power on normally and check Photo Style -> V-Log L.
#    View Assist + Waveform Monitor are under the M-Video options.
```

If anything in step 1 looks wrong, stop and do not continue.

---

## Scripts

| File | Role | Writes? |
|------|------|---------|
| `g9_vlog_readonly_verify.py` | Verify model/addresses match, ad-hoc reads | **No** (read opcode only; write bit hard-wired to 0) |
| `g9_vlog_block_backup.py` | Dump the 1 KiB config block to a timestamped file | **No** |
| `g9_vlog_activate.py` | Prime gate + dirty flag (RAM), with read-back verify | RAM only; requires `--confirm-permanent` |

## Credits & attribution

This project builds directly on
[**RCBoater21/GH5-VLog-Unlock**](https://github.com/RCBoater21/GH5-VLog-Unlock)
and the prior work it credits.

- Original V-Log L method and USB client: **@dm4uz3**. This repository does not
  claim independent discovery of the method. The G9-specific memory locations
  were mapped by static analysis of firmware 2.7 and verified on hardware by
  [**Clashiee**](https://github.com/Clashiee).
- Service-mode USB transport and the `0x48/0x49` memory opcode for the G9: the
  **anthtogs** `lumix-g9-ram-unlocker` project.
- The research builds on earlier contributions from
  [ShaoCI-Hz/lumix-fullframe-reverse](https://github.com/ShaoCI-Hz/lumix-fullframe-reverse),
  [flickering-star/lumix-firmware-research](https://github.com/flickering-star/lumix-firmware-research),
  [gavenomix/lumix-gx8-usb-service](https://github.com/gavenomix/lumix-gx8-usb-service)
  and other researchers listed in those projects. Full attribution and
  third-party redistribution notes are in [NOTICE.md](NOTICE.md).

No copyrighted camera firmware, license tokens, activation files, per-camera
serials, or ROM backups are distributed here. Not affiliated with Panasonic.

## License

[MIT](LICENSE).

## Support

If this saved you the price of a DMW-SFU1 and you'd like to say thanks:
☕ **[ko-fi.com/clashie](https://ko-fi.com/clashie)**
