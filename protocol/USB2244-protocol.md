# USB2244 EEPROM Programming — Protocol Discovery Notes

**Status:** Static analysis complete (tool binaries, INF, ReadMe, board enumeration).
**Pending:** live USB capture to confirm exact DFU/nvstore framing + a real sample `.dat`.

This supersedes the original spec's transport assumption (SCSI pass-through of a raw
512-byte image). The real mechanism is **USB DFU over WinUSB**, using a `.dat`
descriptor/NVRAM image — see below.

## The board (this unit)

- Normal mode: enumerates as **USB Mass Storage**, **VID 0x0424 / PID 0x2240**,
  serial `000000225001`, product string "Generic Ultra HS-COMBO", on a
  `\\.\PHYSICALDRIVEn`. (PID/strings are whatever the EEPROM currently holds;
  0x2240 is a USB2244 default.)
- VID 0x0424 = Microchip (formerly SMSC).

## The Microchip/SMSC tooling (installed: "USBDM 3.1.0", publisher SMSC)

Apps (installed to `C:\ProgramData\Microsoft\Windows\Start Menu\Programs\USBDM\`):
- **`PLDU.exe`** — Production-Line Descriptor Update. The richest tool:
  - GUI editor to **create/edit `.dat` files** (descriptor/NVRAM image)
  - Update device **firmware** (DFU) and **descriptor/NVRAM** data
  - Auto-increment serial number after each successful descriptor update
  - **Console mode** (see syntax below)
- `USBDM.exe` — main USB Driver Manager GUI
- `OEM.exe` — OEM tool; expects `c:\windows\smscusbdm\oem.dfu`
- `update_descr_all_devices.exe` (64 KB, "Update descriptors for devices") —
  small MFC dialog: fields VID(hex)/PID(hex), buttons Find Devices / Load .dat /
  Update Devices. Native VC90/MFC, WinUSB + DFU.

Driver + support (installed to `C:\Windows\SMSCUSBDM\`): `smscdfu.inf`,
`smscdfu.cat`, WinUSB/WDF co-installers, `enumdisk.exe`, `title.bmp`.

## Console syntax (from PLDU ReadMe.txt)

```
usbdm <operation> <file> [direction] <vid> <pid>
  operation : dfu | nvstore
  file      : path to .dfu (firmware) or .dat (NVRAM/descriptor)
  direction : i (input) | o (output)   -- nvstore only
  vid, pid  : hex

Examples (ReadMe; VID/PID values there are illustrative/garbled):
  usbdm dfu     c:\SMSC\USB2256_ext.dfu  <vid> <pid>
  usbdm nvstore c:\SMSC\USB2256.dat  i   <vid> <pid>
```

- **`nvstore … i`** = read the device NVRAM/EEPROM **into** a `.dat` file
  (our safe path to obtain a real sample `.dat` + confirm the read protocol).
- **`nvstore … o`** = write a `.dat` file **to** the device NVRAM/EEPROM.
- For this board the args are **vid `0424`, pid `2240`**.

## Transport — USB DFU over WinUSB (for Plan B)

From `smscdfu.inf`:
- When placed in programming mode the board re-enumerates as
  **VID 0x0424 / PID 0x2DF0**, device "SMSC DFU Driver v2", bound to **WinUSB**
  (KMDF 1.9).
- **WinUSB DeviceInterfaceGUID: `{08B51F61-6E16-11d3-979E-00D0E8431052}`** —
  the interface our Python (pyusb/libusb, or WinUSB) opens.

Confirmed from `update_descr_all_devices.exe` strings:
- WinUSB (`WinUsb_Initialize`, `WINUSB.DLL`, "device does not export any
  interface of this GUID")
- Standard **USB DFU** flow: detach, dnload, upload, get status, get state
  ("DFU detach failed", "DFU download transaction failed", "Can't get DFU
  descriptor", "DFU get status command failed", "DFU upload command failed")
- Firmware-file header validation: VENDOR-ID / PRODUCT-ID / DEVICE-ID must match
- Explicit "read EEPROM/FLASH data command"
- Driver swap ("Swap Pnp driver failed"), opens `\\.\SMSCPSWD_%d`
- Also has SCSI pass-through helpers (INQUIRY, READ CAPACITY, REQUEST SENSE,
  format/erase) for the mass-storage side — not the descriptor path.

### Likely flow our tool will replicate
1. Find device by VID/PID (mass-storage mode).
2. Trigger DFU **detach** → device resets into DFU mode (PID 0x2DF0, WinUSB).
3. Open WinUSB interface `{08B51F61-…}`.
4. **nvstore**: DFU **UPLOAD** to read NVRAM → `.dat`; DFU **DNLOAD** to write
   `.dat` → NVRAM (exact block/segment framing TBD from capture).
5. DFU reset → device returns to mass-storage mode with new descriptors.

## Confirmed by reading the board's descriptors (reboot-free, via libusb)

The board in normal mode (0424:2240) exposes **exactly one interface: class 0x08
(Mass Storage) / subclass 0x06 (SCSI) / protocol 0x50 (Bulk-Only Transport)** —
**no DFU runtime interface**. Therefore the transition into DFU mode (0424:2DF0)
is **not** a standard DFU_DETACH; it is a **vendor-specific SCSI command** sent
over the mass-storage Bulk-Only pipe (Windows `IOCTL_SCSI_PASS_THROUGH` to the
board's `\\.\PhysicalDriveN`). Once in DFU mode the device binds WinUSB and the
standard DFU UPLOAD/DNLOAD flow applies. This matches USBDM's strings
(SCSI INQUIRY, `\\.\SMSCPSWD`, "Swap Pnp driver", `DeviceIoControl`).

### RESOLVED by disassembling `update_descr_all_devices.exe` (capstone)

The config NVRAM is read/written by a **vendor SCSI command over the mass-storage
pipe** using `IOCTL_SCSI_PASS_THROUGH_DIRECT` to `\\.\PhysicalDriveN` — **no DFU,
no driver swap, no WinUSB, no reboot** for the descriptor/config. (DFU/WinUSB in
the tool is for firmware download on other parts.)

Vendor opcode family **`CF 54 <sub>`** (CdbLength 16, timeout 1000 ms):

| CDB[0..2] | SPTD DataIn | XferLen | Function |
|-----------|-------------|---------|----------|
| `CF 54 03` | 1 = DATA_IN  | 512 | **Read NVRAM** (512-byte image) |
| `CF 54 04` | 0 = DATA_OUT | 512 | **Write NVRAM** (checks `ATA2`/`BNK2` sig before writing) |
| `CF 54 ??` | 1 = DATA_IN  | 13  | read version/info |

- CDB is 16 bytes; only the first 3 are set (rest zero). Data length is carried
  by the SPTD `DataTransferLength` field, not the CDB.
- **On-wire image is 512 bytes**; our 256-byte config occupies the first half.
  Valid signature at 0xFC is `ATA2` **or** `BNK2`.
- Code refs (in `update_descr_all_devices.exe`, ImageBase 0x400000):
  read fn ~0x402bf0 (CF 54 03), write fn ~0x401cf0 (CF 54 04, with ATA2/BNK2
  check), version fn ~0x401b90.

**Implication for the programmer:** the config transport is a thin SCSI
pass-through layer (ctypes `DeviceIoControl`), not the DFU engine. Plan D should
target SCSI pass-through; the DFU modules from Plan C remain available but unused
for the config path.

## Open questions (resolve via capture + sample .dat)

1. Exact `nvstore` framing: plain DFU DNLOAD/UPLOAD of the `.dat` payload, or a
   vendor-specific control request? Block size / wBlockNum sequence?
2. `.dat` file layout: header (VID/PID/DID/length/checksum?) + descriptor body.
   Is the body the raw 512-byte I2C EEPROM image, or a structured descriptor set?
3. How DFU detach is triggered from mass-storage mode (vendor SCSI command vs
   control request) and how the driver swap maps to a libusb-friendly path on
   Windows (WinUSB vs replacing the driver).
4. Serial-number auto-increment field location in the `.dat`.

## Next discovery actions

- **Read the board's current NVRAM** to a `.dat` via PLDU (GUI editor "read", or
  console `nvstore out.dat i 0424 2240`). Save as `tests/fixtures/golden_default.dat`.
- Optionally install **USBPcap** (Wireshark is already present) and capture the
  read + a write to confirm the exact DFU/nvstore framing.
- Decode the `.dat` against the datasheet's EEPROM/descriptor map.
