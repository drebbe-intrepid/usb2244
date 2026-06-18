# USB2244 EEPROM Programming Protocol (USB-level specification)

Complete, authoritative description of the USB protocol used to read and program
the configuration EEPROM of the Microchip/SMSC **USB2244** card-reader controller
in-system (over USB, no external programmer).

**Status:** validated end-to-end on real hardware (read + write + verify).
**Provenance:** reverse-engineered from `USBDM.exe` (Microchip USB Drive Manager)
and **confirmed on the wire** by USBPcap/Wireshark capture of a successful
programming operation, 2026-06-17. Worked examples below are real captured bytes.

Companion documents:
- `USB2244-eeprom-map.md` — the 256-byte configuration field map.
- `USB2244-protocol.md` — chronological discovery log (how this was found).
- Reference implementation: `src/usb2244/scsi.py`, `config.py`, `imagefile.py`.

---

## 1. Summary

The USB2244's configuration lives in an external I²C EEPROM (512 bytes; first
256 bytes are the active config, mirrored into a second 256-byte slot). The chip
exposes read/write access to this EEPROM through **vendor-specific SCSI commands**
carried over its normal USB Mass-Storage interface. No special driver, no DFU, and
no firmware mode-switch are required — the device stays in ordinary mass-storage
mode the entire time.

```
read  EEPROM : CF 54 03 <off> <count> <bank>   -> 1 status byte + <count> data
write EEPROM : CF 54 04 00 00 00 00            -> 512-byte DATA-OUT (config x2)
```

After a write the device re-enumerates so the new USB descriptors take effect.

---

## 2. Device identity

| Property | Value |
|---|---|
| USB Vendor ID | `0x0424` (Microchip/SMSC) |
| USB Product ID (mass-storage / normal) | `0x2240` |
| USB Product ID (DFU mode) | `0x2DF0` (not used for EEPROM programming) |
| USB class | Mass Storage (08), SCSI transparent (06), Bulk-Only (50) |
| Endpoints | Bulk OUT `0x02`, Bulk IN `0x81`/`0x82` |
| LUNs | 2 (LUN 0, LUN 1) |

The EEPROM read/write commands are addressed to **LUN 0**.

---

## 3. Transport stack

```
  application
     │  builds a 16-byte vendor CDB (CF 54 ..)
     ▼
  IOCTL_SCSI_PASS_THROUGH_DIRECT  (Windows, 0x0004D014)   ── on \\.\PhysicalDriveN
     │
     ▼
  USB Mass Storage Class — Bulk-Only Transport (BOT)
     │  CBW (31 B, EP OUT) → optional DATA stage → CSW (13 B, EP IN)
     ▼
  USB2244 firmware → I²C EEPROM
```

On Windows the command is issued with `IOCTL_SCSI_PASS_THROUGH_DIRECT` to the
board's `\\.\PhysicalDriveN` handle (Administrator required). The OS wraps the CDB
in a USB BOT **CBW**, runs the data stage, and returns the **CSW**. Any host that
can send a raw SCSI CDB to the device (Linux `SG_IO`, libusb BOT, etc.) can speak
this protocol the same way — the SCSI/USB framing is standard; only the CDBs are
vendor-specific.

### 3.1 Command Block Wrapper (CBW) — 31 bytes, Bulk-OUT

| Off | Size | Field | Notes |
|----|----|----|----|
| 0  | 4 | dCBWSignature | `55 53 42 43` = "USBC" |
| 4  | 4 | dCBWTag | echoed back in the CSW |
| 8  | 4 | dCBWDataTransferLength | LE; bytes in the data stage |
| 12 | 1 | bmCBWFlags | `0x80` = device→host (IN), `0x00` = host→device (OUT) |
| 13 | 1 | bCBWLUN | `0x00` |
| 14 | 1 | bCBWCBLength | `0x10` (16-byte CDB) |
| 15 | 16 | CDB | the vendor command (see §4) |

### 3.2 Command Status Wrapper (CSW) — 13 bytes, Bulk-IN

| Off | Size | Field | Notes |
|----|----|----|----|
| 0 | 4 | dCSWSignature | `55 53 42 53` = "USBS" |
| 4 | 4 | dCSWTag | matches the CBW tag |
| 8 | 4 | dCSWDataResidue | LE; requested − transferred |
| 12 | 1 | bCSWStatus | `00` = pass, `01` = fail, `02` = phase error |

> Worked CSW (captured, post-read): `55 53 42 53  10 30 ee 0b  c7 01 00 00  00`
> → tag `0bee3010`, residue `0x1C7` (=520−65), status `00` (pass).

---

## 4. Vendor command family — opcode `CF 54`

All vendor commands share the 16-byte CDB shape:

```
byte:  0    1    2    3    4    5    6 .. 15
       CF   54   sub  a    b    c    00 (zero-filled)
```

| sub | Name | Dir | Data | Purpose |
|----|----|----|----|----|
| `00` | IDENTIFY / serial | IN | 13 B | `00` + 12-byte ASCII serial number |
| `01` | DFU DETACH | — | — | switch to DFU mode (PID 2DF0); **not used here** |
| `02` | STATUS | IN | 6 B | device status/info (see §4.2) |
| `03` | READ NVRAM | IN | 1+`count` B | read one EEPROM page (see §4.3) |
| `04` | WRITE NVRAM | OUT | 512 B | program the whole EEPROM image (see §4.4) |

### 4.1 `CF 54 00` — IDENTIFY (serial)

- CDB: `CF 54 00 00 00 00 …` ; `dCBWDataTransferLength` = 13 ; IN.
- Response (13 B): `00` followed by the 12-byte ASCII serial number.
- USBDM issues it once per LUN at the start of a session.

> Captured: `00 30 30 30 30 30 30 32 32 35 30 30 31` → serial `"000000225001"`.

### 4.2 `CF 54 02` — STATUS

- CDB: `CF 54 02 00 00 00 …` ; `dCBWDataTransferLength` = 6 ; IN.
- Response (6 B). Captured value: `00 00 0F 34 02 00`.
- Used as a ready/heartbeat poll bracketing read/write bursts. The exact field
  semantics are not fully decoded; byte 0 = `00` indicates OK in all observed
  transactions.

### 4.3 `CF 54 03` — READ NVRAM (paged)

Reads the EEPROM 64 bytes at a time.

```
CDB:  CF 54 03  <offset>  <count>  <bank>  00 …
              byte3      byte4    byte5
```

| Field | Meaning | Observed values |
|----|----|----|
| byte 3 `offset` | byte offset **within the 256-byte bank** | `0x00, 0x40, 0x80, 0xC0` |
| byte 4 `count`  | bytes to read this page | `0x40` (64) |
| byte 5 `bank`   | which 256-byte slot | `0x00` = slot 0 (active), `0x80` = slot 1 |

- `dCBWDataTransferLength`: USBDM over-allocates `0x208` (520); the device returns
  `count`+1 bytes and reports the rest as CSW residue. Allocating `count`+1 also
  works.
- **Response = 1 leading status byte (`0x00`) + `count` data bytes.** Drop the
  first byte; the remainder is raw EEPROM content at `bank*0x100 + offset`.

**Reading the full active config (256 B)** = 4 pages of bank 0:

| # | CDB | returns |
|---|---|---|
| 1 | `CF 54 03 00 40 00` | status + config[0x00..0x3F] |
| 2 | `CF 54 03 40 40 00` | status + config[0x40..0x7F] |
| 3 | `CF 54 03 80 40 00` | status + config[0x80..0xBF] |
| 4 | `CF 54 03 C0 40 00` | status + config[0xC0..0xFF] |

USBDM reads **both** slots (8 pages: bank `0x00` then bank `0x80`) to display the
full 512-byte image; reading bank 0 alone yields the active configuration.

> Captured page-1 response (65 B): `00` + `1a 03 30 00 30 00 …` (= config offset
> 0x00: the serial string descriptor). Matches the byte map in
> `USB2244-eeprom-map.md`.

### 4.4 `CF 54 04` — WRITE NVRAM (program)

Programs the **entire 512-byte EEPROM in one transfer**. This is the irreversible
step; the device re-enumerates afterward.

```
CDB:  CF 54 04 00 00 00 00 …            (offset/count/bank bytes all 0)
dir:  DATA OUT
len:  dCBWDataTransferLength = 0x200 (512)
data: 512 bytes = two 256-byte config slots
```

- **Payload layout:** bytes `0x000..0x0FF` = slot 0 (the active config), bytes
  `0x100..0x1FF` = slot 1. Program **the same valid 256-byte config into both
  slots** so the chip reads a valid image regardless of slot. (USBDM's capture
  showed slot 1 retaining the *previous* config; writing identical slots is the
  robust choice.)
- There is **no** enable/unlock, **no** `CF 54 01` detach, and **no** status poll
  required around the write — a single `CF 54 04` + 512-byte OUT + CSW does it.
- On `bCSWStatus = 00` the write is accepted; the board then re-enumerates with
  the new descriptors.

> Captured write CBW: `55 53 42 43  10 80 3e fe  00 02 00 00  00 00 10
> cf 54 04 00 00 00 00 …` → tag `fe3e8010`, len `0x200`, OUT, CDB `CF 54 04`.

### 4.5 `CF 54 01` — DFU DETACH (alternate path, not used)

`CF 54 01` makes the device drop off the bus and re-enumerate as a **DFU device**
(PID `0x2DF0`, WinUSB / "SMSC DFU Driver"). This is the firmware-update path, not
the config path; it is **not needed** to program the EEPROM and is documented only
to warn against it (recovery from DFU mode requires a physical replug). The EEPROM
read/write commands above work entirely in normal mass-storage mode.

---

## 5. NVRAM image format

The 512-byte write payload is two copies of the 256-byte configuration record.
Each 256-byte record (full field map in `USB2244-eeprom-map.md`):

| Region | Contents |
|---|---|
| `0x00` | Serial-number USB string descriptor (`bLength`, `0x03`, UTF-16LE) |
| `0x1A` / `0x1C` | idVendor / idProduct (LE) |
| `0x1E` | Language-ID string descriptor (`04 03 09 04` = en-US) |
| `0x22` | Manufacturer string descriptor |
| `0x5E` | Product string descriptor |
| `0x9A`… | bmAttributes, MaxPower, per-slot power, LED timing |
| `0xAA`… | device-type IDs + SCSI INQUIRY vendor/product strings |
| `0xFC` | **signature `ata2`** (lowercase: `61 74 61 32`) — 4 bytes |

Notes that matter for a byte-correct image:
- **Signature is lowercase `ata2`**, not `ATA2`. A wrong-case signature is
  silently rejected (the chip keeps its old config).
- USB **string-descriptor** padding is `0xFF` (the erased-EEPROM value); fixed
  fields and reserved areas are `0x00`. (Padding is cosmetic to the device — the
  descriptor `bLength` governs parsing — but matching USBDM removes all doubt.)
- A USB string descriptor's `bLength` = `2 + 2 × len(text)`.

---

## 6. Complete programming procedure

A correct programmer performs a **read-modify-write-verify**:

1. **Locate the board.** Enumerate `\\.\PhysicalDriveN`; keep those whose bus type
   is USB and whose `CF 54 03` read yields a valid `ata2` signature.
2. **Read** the current 256-byte config (4 × `CF 54 03`, bank 0; strip each page's
   status byte; concatenate).
3. **Modify** the fields you want to change; recompute affected string-descriptor
   `bLength` bytes.
4. **Build the 512-byte image** = new 256-byte record duplicated into both slots.
   Keep the `ata2` signature at `0xFC`.
5. **Write** it: one `CF 54 04 00 00 00 00` CDB + 512-byte DATA-OUT. Require
   explicit operator confirmation — this is irreversible.
6. **Verify:** the board re-enumerates (allow a few seconds / retries; the
   `PhysicalDrive` index may change). Re-read the config and compare byte-for-byte
   against the image you programmed. Mismatch ⇒ the write did not take.

This is exactly what `usb2244 write` implements (`src/usb2244/cli.py`), with the
verify step automated.

---

## 7. Windows implementation specifics

- **Handle:** `CreateFileW("\\.\PhysicalDriveN", GENERIC_READ|GENERIC_WRITE,
  FILE_SHARE_READ|FILE_SHARE_WRITE, …, OPEN_EXISTING, …)`. Requires
  **Administrator**. Set the ctypes `restype`/`argtypes` so the 64-bit `HANDLE`
  isn't truncated.
- **IOCTL:** `IOCTL_SCSI_PASS_THROUGH_DIRECT = 0x0004D014`.
- **`SCSI_PASS_THROUGH_DIRECT`** (64-bit, packed; `Length` = sizeof = 56):

  ```c
  USHORT Length; UCHAR ScsiStatus, PathId, TargetId, Lun, CdbLength,
         SenseInfoLength, DataIn;
  ULONG  DataTransferLength, TimeOutValue;
  PVOID  DataBuffer;            // points at the data stage buffer
  ULONG  SenseInfoOffset;
  UCHAR  Cdb[16];
  ```
  `DataIn`: `1` = read (device→host), `0` = write (host→device), `2` = none.
- **Discovery:** `IOCTL_STORAGE_QUERY_PROPERTY` (`0x002D1400`) →
  `STORAGE_DEVICE_DESCRIPTOR` gives BusType (USB = `0x07`), VendorId, ProductId,
  SerialNumber for filtering before issuing any vendor command.

Sense buffer size 32 is sufficient; observed sense on success is all-zero.

---

## 8. Worked transaction log (captured)

A real programming session (USBDM, captured on USBPcap), reduced to the
vendor traffic on the target device:

```
# session start
CF 54 00 00 00 00         IN  13   -> 00 "000000225001"   (LUN0 identify)
CF 54 00 00 00 00 (LUN1)  IN  13   -> 00 "000000225001"
CF 54 02 00 00 00         IN   6   -> 00 00 0F 34 02 00    (status)
CF 54 03 00 40 00         IN  65   -> 00 + config[0x00..0x3F]   (read, bank0)
CF 54 02 00 00 00         IN   6   -> status

# program (the write)
CF 54 04 00 00 00 00      OUT 512  <- 256-byte config x2     (CSW status 00)
# device re-enumerates

# verify (USBDM re-reads both slots)
CF 54 00 …                IN  13
CF 54 02 …                IN   6
CF 54 03 00 40 00 … C0 40 00   (4 pages, bank0)   -> active config
CF 54 03 00 40 80 … C0 40 80   (4 pages, bank1)   -> mirror slot
CF 54 02 …                IN   6
```

---

## 9. Capture methodology (reproducibility)

- Tools: **USBPcap** (kernel capture) + **Wireshark/tshark** (dissection).
- A true cold boot is needed for the USBPcap driver to attach (Windows Fast
  Startup hibernates the kernel and prevents it).
- Capture the **root hub the target board is actually on** (`USBPcapCMD
  --extcap-interfaces` to list, `--extcap-config` to see the device tree). The
  USB2244 here enumerates as "Generic … HS-COMBO"; a similar look-alike reader on
  another hub can mislead — match by serial/PhysicalDrive.
- Use `-A` (capture all devices on the hub) so the post-write **re-enumeration**
  is captured too.
- Filter the vendor traffic in Wireshark with `frame contains cf:54`; CBWs are
  31-byte Bulk-OUT (`usb.transfer_type==0x03`), the CDB starts after the
  `55 53 42 43` ("USBC") signature.
