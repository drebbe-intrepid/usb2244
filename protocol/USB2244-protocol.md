# USB2244 EEPROM Programming — Protocol Discovery Notes

> **HISTORICAL DISCOVERY LOG.** This is the chronological record of how the
> protocol was reverse-engineered, including dead ends. The **authoritative,
> validated specification** is now
> [`USB2244-usb-programming-protocol.md`](USB2244-usb-programming-protocol.md) —
> read that for the real protocol; read this for the story.
>
> **Resolved (2026-06-17):** live USBPcap capture was completed and the protocol
> is fully confirmed. Note the mid-investigation guess below that the mechanism
> was "USB DFU over WinUSB" was **wrong** — the real write is a vendor **SCSI
> `CF 54 04`** command (the original SCSI pass-through assumption was correct).
> See the "RESOLVED" section at the end of this file and the spec above.

**Status:** Static analysis complete (tool binaries, INF, ReadMe, board enumeration).
**Pending:** ~~live USB capture to confirm exact DFU/nvstore framing~~ — DONE.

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

### Verified live on hardware (read path)

Confirmed against the board (PhysicalDrive4, elevated SCSI pass-through, 64-bit
`SCSI_PASS_THROUGH_DIRECT`, Length=56):
- **Control test** — standard SCSI `INQUIRY` (12 00 00 00 24 00) returns
  vendor `"Generic "`, product `"Ultra HS-COMBO"`, rev `"1.98"`. Plumbing correct.
- **`CF 54 03`** read returns ScsiStatus=0 (GOOD) with 512 bytes — currently
  **all zeros**. Two possible explanations: (a) the EEPROM is blank, or (b) NVRAM
  read is **protected/read-only by default** and returns zeros until a setting is
  changed to enable access. Per the board owner, the EEPROM is **not** blank and a
  read-only setting must be disabled first — so `CF 54 03` alone is insufficient;
  there is likely an unlock/enable step (candidate: the version/helper commands
  `CF 54 ??` at fns ~0x401b90 and ~0x402cc0, the latter building a CDB/payload
  from an ASCII "0123456" pattern — possibly a key/unlock). TODO: identify the
  read-enable command (disassemble USBDM.exe/PLDU.exe read path, or capture).
- Safety note for writes: the device validates the `ATA2`/`BNK2` signature before
  committing a write (`CF 54 04`), and an EEPROM without a valid signature is
  ignored by the chip (internal defaults used) — so an incomplete/garbage write
  cannot brick enumeration; worst case the board falls back to defaults.

### Live WRITE test result (CF 54 04) — accepted but did NOT persist

Wrote a valid 256-byte image (product "INTREPID TEST", serial "ICS000000001",
ATA2 sig) padded to 512 via `CF 54 04` (DATA_OUT) to PhysicalDrive4:
- Write returned ok=1, ScsiStatus=0 (GOOD), and the **device immediately reset /
  re-enumerated** (next SCSI call failed err=1167 ERROR_DEVICE_NOT_CONNECTED).
- After re-enumeration the board came back with **default** config (serial
  000000225001, product "Ultra HS-COMBO") and a re-read of NVRAM is **still all
  zeros**. So the single `CF 54 04` command resets the device but the EEPROM
  content did not change. Board is unharmed.

**Leading hypotheses for non-persistence (to resume):**
1. **EEPROM hardware write-protect** asserted → writes silently ignored, command
   still returns GOOD. (Most likely. Check for a WP jumper/strap on the board.)
2. A **multi-step write sequence** is required (unlock/erase before `CF 54 04`).
   The writer binary has a second write helper at fn ~0x402cc0 using a CDB built
   from an ASCII "0123456…" pattern in 64-byte chunks (helper 0x4028c0) — not yet
   decoded. Also examine the **caller** of fn 0x401cf0 (CF 54 04) for preceding
   commands.
3. The 512-byte payload's **second 256 bytes** may need specific content (mirror),
   not zeros.

**Next actions on resume:** (a) ask owner re: EEPROM write-protect jumper;
(b) disassemble the full write sequence (caller of CF 54 04 + helper 0x402cc0 /
0x4028c0) to find any unlock/erase/chunk steps; (c) optionally USBPcap-capture
USBDM doing a successful "Update Device" to see the exact command order.
Reusable scripts: `C:\temp\nvram_read.py` (read+INQUIRY), `C:\temp\nvram_write.py`
(write+verify). Board = `\\.\PhysicalDrive4`, vendor opcode `CF 54`.

### RESOLVED — complete CF 54 command set (disassembled from USBDM.exe)

`update_descr_all_devices.exe` only used CF 54 03/04 and was the WRONG/partial
path. **USBDM.exe** (the tool that actually programs USB2244) uses the full set
(all via `IOCTL_SCSI_PASS_THROUGH_DIRECT`, CdbLength 16, timeout 1000 ms):

| CDB | DataIn | XferLen | Function |
|-----|--------|---------|----------|
| `CF 54 01` | 2 (none) | 0 | **enable write / unlock** (no data) |
| `CF 54 02` | 1 (in) | small | **status poll** (waits for result[0]==0) |
| `CF 54 03 00 40` | 1 (in) | **0x101 (257)** | **read NVRAM** |
| `CF 54 04` | 0 (out) | 512 | **write NVRAM** (Cdb[3] bit7 = image ATT_LB bit7) |

Critical details confirmed live on hardware:
- **READ**: `CF 54 03 00 40`, 257-byte transfer. The response is **1 prefix byte
  + 256 bytes of config** — i.e. the real config is at **offset 1** of the buffer
  (`buf[1:257]`). My earlier `CF 54 03` (no `Cdb[4]=0x40`, 512 len) returned all
  zeros — that was the bug, NOT a blank EEPROM. Re-read shows the board's real
  config: VID 0424, PID 2240, serial "000000225001", mfr "Generic" (no product
  string, no ATA2 sig → chip uses internal defaults).
- **WRITE**: `CF 54 04` is byte-identical to update_descr's, BUT must be preceded
  by **`CF 54 01` (enable)**. A bare `CF 54 04` is accepted (GOOD) and resets the
  device but does NOT persist. Write buffer = 256-byte config at offset 0 +
  256-byte zero pad (512 total); EEPROM layout is offset 0 (datasheet), the +1 is
  only a read-response prefix.
- USBDM also does a driver swap (`newdev!UpdateDriverForPlugAndPlayDevices`) +
  WinUSB for FIRMWARE, but the NVRAM/config path is pure SCSI pass-through (above).

**Programmer sequence:** `CF 54 01` (enable) → `CF 54 04` (write 512) →
[device resets] → re-open new PhysicalDrive → `CF 54 03 00 40` (read 257, decode
buf[1:257]) to verify. Working read confirmed; write-with-enable pending test.
Script `C:\temp\nvram_read2.py` has the correct read.

### CORRECTION — CF 54 01 is the DFU DETACH, not write-enable

Live test: sending `CF 54 01` (SCSI) re-enumerated the board to **PID 0x2DF0
(DFU mode, WinUSB, "SMSC DFU Driver v2")**. So `CF 54 01` = DFU detach (a wrong
turn for config writing). Recovery from DFU mode = **physically unplug/replug the
board** (USB reset via libusb did NOT exit DFU mode).

DFU device (0x2DF0) details (validated our Plan C DFU engine live!): interface
class 0xFE/sub 0x01 (DFU), functional desc `07 21 07 e8 03 fe ff`
(bmAttributes=0x07 dnload+upload+manifest-tolerant, wTransferSize=0xFFFE). DFU
GETSTATUS → state=2 (dfuIDLE), OK. **DFU UPLOAD block 0 returns all zeros** → the
config EEPROM is NOT at DFU block 0 (that's firmware space); config write is NOT
plain DFU DNLOAD.

USBDM.exe's actual config-WRITE path (fn ~0x40f690): open the **disk** via
SetupAPI + `GUID_DEVINTERFACE_DISK` ({53F56307-...}) → `CF 54 04` (512B) →
free/exit. **No enable, no detach, no poll** — byte-identical to our write. Yet
ours doesn't persist. Leading remaining hypothesis: the **512-byte write payload**
(USBDM loads a real 512B `.dat`; we sent 256 config + 256 zeros — the second 256B
or a checksum may matter). Definitive next step: **USB capture** of USBDM's
successful "Update Device" (needs a genuine reboot for USBPcap — not yet done),
or try writing a full/mirrored 512B image once the board is back in MSC mode.

CURRENT BOARD STATE: stuck in DFU mode (PID 0x2DF0) pending physical replug.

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

---

## ✅ RESOLVED 2026-06-17 — write protocol cracked via USBPcap capture

USBPcap capture (cold boot enabled it) of a **successful** USBDM "Program" caught
the write live. Captured on `\\.\USBPcap2` (the board is the **"HS-COMBO" device**,
serial `000000225001` = PhysicalDrive4 — NOT the "MassStorageClass" reader on
USBPcap1, which USBDM merely polls; capturing the wrong hub hid the write for
several attempts).

### The write command (standalone — no enable, no detach, no read)

```
SCSI CBW → CDB:  CF 54 04 00 00 00 00   (16-byte CDB, rest zero)
           dir:  DATA OUT
           len:  dCBWDataTransferLength = 0x200 (512)
DATA OUT:  512 bytes  = two 256-byte config slots
CSW:       status 0 (success)
→ board re-enumerates with the new descriptors
```

There is **no** `CF 54 01` (DFU detach), **no** `CF 54 03` read, and **no** status
poll on the target device around the write. Just `CF 54 04` + 512B + CSW.

### Payload layout = 256-byte config **duplicated into two slots**

- bytes `0x000..0x0FF` = slot 0 (the new config)
- bytes `0x100..0x1FF` = slot 1 (in the capture, still held the *previous* program;
  the two slots differed at exactly one byte = the changed product-string char).
- For our writer: **fill both slots with the same valid 256-byte config** to be
  robust regardless of which slot the chip reads. Our earlier writes sent
  256 config + 256 **zeros** → invalid slot 1, did not persist.

### SIGNATURE BUG (likely the real reason our writes never persisted)

The working chip's signature at `0xFC` is **lowercase `ata2`** (`61 74 61 32`),
NOT uppercase `ATA2`. Our `config.py` used `b"ATA2"`, so every image we generated
carried a bad signature and the chip ignored the write. Fix: `SIGNATURE = b"ata2"`.

### Read command (also confirmed on the wire)

USBDM read = `CF 54 03 00 40`, `dCBWDataTransferLength = 0x208` (520), DATA IN.
(Our reader used 257; 520 is what USBDM requests. Config still decodes from the
first 256 bytes.) Preceded by `CF 54 00` (×2, LUN0+LUN1, 13B IN) and `CF 54 02`
(6B IN, status). Golden 512-byte image saved to `C:\temp\golden_write_512.bin`.
