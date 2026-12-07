# NOTICE — Attribution and prior work

This project (`lumix-g9-vlog-unlock`) adapts the permanent V-Log L unlock
method to the Panasonic Lumix DC-G9 (firmware 2.7). It builds directly on
[RCBoater21/GH5-VLog-Unlock](https://github.com/RCBoater21/GH5-VLog-Unlock) and
the work that project credits.

## Original method

- Original V-Log L method and USB client: **@dm4uz3**.
  This repository does **not** claim independent discovery of the method.

## This repository's contribution

- G9-specific config-block / persistence memory locations for firmware 2.7,
  mapped by static analysis and verified on hardware by
  [Clashiee](https://github.com/Clashiee).
- Service-mode USB transport and the `0x48/0x49` memory-access opcode for the
  G9 follow the **anthtogs** `lumix-g9-ram-unlocker` project.

## Prior research this builds on

- [RCBoater21/GH5-VLog-Unlock](https://github.com/RCBoater21/GH5-VLog-Unlock)
- [ShaoCI-Hz/lumix-fullframe-reverse](https://github.com/ShaoCI-Hz/lumix-fullframe-reverse)
- [flickering-star/lumix-firmware-research](https://github.com/flickering-star/lumix-firmware-research)
- [gavenomix/lumix-gx8-usb-service](https://github.com/gavenomix/lumix-gx8-usb-service)
- and other researchers listed in those projects.

## Redistribution

No copyrighted camera firmware, license tokens, activation files, per-camera
serials, or ROM backups are distributed here — only independently written
research tooling and documentation. Not affiliated with Panasonic.
