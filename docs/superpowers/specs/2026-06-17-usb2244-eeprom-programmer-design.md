# USB2244 EEPROM Programmer — Design

**Date:** 2026-06-17
**Status:** Approved (design); pending spec review

## Goal

Build a Python command-line tool that reads, writes, verifies, and edits the
configuration EEPROM attached to a Microchip **USB2244** USB-to-SD/eMMC card
reader controller — in-system, over USB — so it is feature-equivalent to
Microchip's **USBDM** ("USB Driver Manager") tool for the EEPROM-programming
use case.

## Background

- The USB2244 enumerates as a USB Mass Storage card reader.
- It can load its USB configuration from an external **I²C 512-byte (512×8)
  EEPROM**: vendor/product/device IDs, serial number, string descriptors, and
  feature flags. If no EEPROM is detected at boot, internal defaults are used.
- Microchip's USBDM tool (shipped inside the *USB224x/USB225x Card Reader*
  software release package, requires **.NET Framework 3.5**) programs this
  EEPROM in-system over USB. We are replicating that capability.
- Default Microchip USB VID is `0x0424`; exact PID to be confirmed from the
  physical board during discovery.

## Discovery Update (2026-06-17) — supersedes parts of this spec

Static analysis of the installed Microchip/SMSC tooling (USBDM/PLDU) corrected the
transport assumption below. See `protocol/USB2244-protocol.md` for full detail.

- **Mechanism is USB DFU over WinUSB, not SCSI pass-through.** The board is put
  into a DFU programming mode where it re-enumerates as **VID 0x0424 / PID 0x2DF0**
  ("SMSC DFU Driver v2") bound to WinUSB, interface GUID
  `{08B51F61-6E16-11d3-979E-00D0E8431052}`.
- **Config image is a `.dat` file** read/written via an `nvstore` operation
  (DFU UPLOAD/DNLOAD); firmware uses a `.dfu` file. `nvstore … i` reads the
  device EEPROM into a `.dat`; `nvstore … o` writes it.
- Therefore: `transport` is **WinUSB/libusb (pyusb) speaking DFU**, not SCSI;
  `config` decodes a `.dat` image (header carries VID/PID/DID); the "golden
  image" fixture is a `.dat` obtained via `nvstore i`.
- The reference tool is **native MFC**, so there is no managed assembly to
  decompile; discovery uses static binary/INF/ReadMe analysis (done) + a
  confirming USB capture (USBPcap, pending).

The sections below predate this finding; treat the **transport/codec specifics**
as superseded by the discovery notes, while the **goal, layering, CLI surface,
and safety model still stand**.

## Strategy — two stages

### Stage 1: Protocol discovery (de-risks everything; do first)

1. **Decompile the USBDM .NET assemblies** (ILSpy / dnSpy). USBDM is a managed
   .NET app, so its assemblies decompile to near-source. Extract:
   - device-access mechanism: SCSI pass-through CDB vs USB control transfer
   - EEPROM read/write command opcodes and framing
   - the 512-byte EEPROM byte-map
   - USBDM's config-file format
2. **Cross-check with one live USB capture** (Wireshark + USBPcap) of USBDM
   reading and writing the board, to confirm the decompiled understanding
   against real bytes.
3. **Output:** a short **protocol spec document** that the implementation is
   built against.

### Stage 2: Build the Python programmer against that spec

## Architecture — layered for isolation & testability

- **`transport`** — talks to the device. Expected mechanism: Windows SPTI —
  open the card reader's `\\.\PhysicalDriveN` and send vendor SCSI CDBs via
  `DeviceIoControl(IOCTL_SCSI_PASS_THROUGH_DIRECT)`. Rides the stock `usbstor`
  driver (no WinUSB swap, no signed driver). Exposes a minimal interface
  (`send_cdb(cdb, direction, data)`) so the backend can be swapped for control
  transfers if discovery shows that's what USBDM uses.
- **`eeprom`** — read/write/verify the raw 512-byte image over `transport`;
  handles paging, busy-wait/poll, and retries.
- **`config`** — pure-function codec parsing/serializing the 512-byte image ↔ a
  human-friendly struct (VID, PID, bcdDevice, max power, attributes/feature
  flags, serial number, manufacturer/product/serial string descriptors as
  UTF-16LE USB descriptor blocks). Offset map lives in **one table** so
  corrections from discovery are trivial. Handles any signature/marker byte and
  checksum.
- **`cli`** — the command surface (below).

## Device identification

- Enumerate USB mass-storage devices; match USB2244 by VID/PID (VID `0x0424`,
  PID TBD from board).
- Map the matched device to its `\\.\PhysicalDriveN`.
- `--device` selector plus a `list` command to target a specific unit when
  several boards are attached (manufacturing line).

## CLI surface

- `usb2244 list` — show attached USB2244 boards
- `usb2244 backup [-o file.bin]` — dump raw 512 bytes (timestamped default name)
- `usb2244 dump` — pretty-print decoded config
- `usb2244 read -o config.json` — decode device EEPROM to editable JSON
- `usb2244 write config.json | image.bin` — program, then auto-verify
- `usb2244 set --vid 0x0424 --pid 0x2244 --serial ABC123 ...` — edit single
  fields in place (read-modify-write)
- `usb2244 verify config.json` — compare device contents vs file

**Global flags:** `--device`, `--dry-run` (print exact CDBs without sending).

## Config file formats

- **JSON** — human-editable named fields; round-trips through the `config`
  codec.
- **`.bin`** — byte-exact 512-byte image; written verbatim.

## Safety

- Every `write` is followed by an automatic read-back **verify**.
- A `backup` of current EEPROM is taken (timestamped `.bin`) before any write.
- `--dry-run` prints the exact CDBs/data that would be sent, sends nothing.

## Testing

- **`config` codec:** pure functions over byte arrays — unit-tested with TDD
  against golden images captured from USBDM.
- **`transport` / `eeprom`:** fake/mock backend so logic is testable without
  hardware.
- **Hardware-in-the-loop:** a small suite run against the real board
  (list → backup → read → write → verify round-trip).

## Open items (resolved during Stage 1 discovery)

- Exact device PID.
- Access mechanism: SCSI pass-through (expected) vs control transfer.
- EEPROM byte-map offsets and signature/checksum scheme.
- USBDM config-file format (for optional import compatibility).

## Environment notes

- Host: Windows 11. `.NET Framework 3.5` required for USBDM; enable via
  elevated `Enable-WindowsOptionalFeature -Online -FeatureName NetFx3 -All`
  (Feature-on-Demand, pulled from Windows Update; needs install-media `/Source`
  if WU is blocked).
