# USB2244 Configuration EEPROM Map (authoritative — from datasheet DS00001979A §7.2)

Source: `datasheet/USB2244-DS00001979A.pdf`, Table 7-1 and §7.2.3–7.2.5.
This is the byte layout our `config` codec encodes/decodes. It supersedes any
guessed layout.

## Key facts

- External EEPROM is **2-wire I²C, 512×8** physically, but the **configuration
  area is the first 256 bytes (00h–FFh)**.
- Validity is gated by a signature: **FCh–FFh `NVSTORE_SIG` must equal ASCII
  `"ATA2"`** ("used to verify the validity of the data in the first 256 bytes").
  No EEPROM / bad signature ⇒ chip loads internal defaults.
- OEM updates values **through the USB interface** (datasheet §7.2.1) — i.e. the
  DFU/WinUSB in-system path we are reimplementing.
- USB strings are **USB string descriptors**: byte0 = bLength (= 2 + 2·chars),
  byte1 = bDescriptorType = 03h, followed by the text in **UTF-16LE**. The codec
  computes bLength/type from the string; it does not trust stored defaults.
- Device-ID / Inquiry strings (AAh–D2h) are **ASCII**, null/zero padded in their
  fixed-width fields.
- Multi-byte numbers (VID, PID, Language ID) are **little-endian**.

## Field table (offsets are hex, within the 256-byte image)

| Addr | Len | Name | Type | Default | Notes |
|------|-----|------|------|---------|-------|
| 00h | 1 | USB_SER_LEN | u8 | 1Ah | bLength of serial string descriptor |
| 01h | 1 | USB_SER_TYP | u8 | 03h | bDescriptorType (string) |
| 02h–19h | 24 | USB_SER_NUM | UTF-16LE | "000000225001" | serial; ≤12 hex chars, unique/device |
| 1Ah–1Bh | 2 | USB_VID | u16 LE | 0424 | Vendor ID |
| 1Ch–1Dh | 2 | USB_PID | u16 LE | 2240 | Product ID |
| 1Eh | 1 | USB_LANG_LEN | u8 | 04h | lang string desc length |
| 1Fh | 1 | USB_LANG_TYP | u8 | 03h | bDescriptorType |
| 20h | 1 | USB_LANG_ID_LSB | u8 | 09h | LangID LSB |
| 21h | 1 | USB_LANG_ID_MSB | u8 | 04h | LangID MSB (0x0409 = English-US) |
| 22h | 1 | USB_MFR_STR_LEN | u8 | 10h | manufacturer string desc length |
| 23h | 1 | USB_MFR_STR_TYP | u8 | 03h | bDescriptorType |
| 24h–5Dh | 58 | USB_MFR_STR | UTF-16LE | "Generic" | ≤29 chars; 24h–31h text + 32h–5Dh reserved spill |
| 5Eh | 1 | USB_PRD_STR_LEN | u8 | 24h | product string desc length (datasheet default 24h is inconsistent with its own default product string; codec computes bLength = 2+2*chars) |
| 5Fh | 1 | USB_PRD_STR_TYP | u8 | 03h | bDescriptorType |
| 60h–99h | 58 | USB_PRD_STR | UTF-16LE | "Ultra Fast Media Reader" | ≤29 chars |
| 9Ah | 1 | USB_BM_ATT | u8 | 80h | bmAttributes: 80=bus, C0=self, A0=bus+wake, E0=self+wake |
| 9Bh | 1 | USB_MAX_PWR | u8 | 30h | MaxPower (×2 mA); 30h=96 mA; do NOT exceed 100 mA |
| 9Ch | 1 | ATT_LB | u8 | 40h | attr lo: b4 use inquiry strings; b6 reverse SD_WP (default 1) |
| 9Dh | 1 | ATT_HLB | u8 | 00h | attr: b4 LED polarity; b5 common activity LED |
| 9Eh | 1 | ATT_LHB | u8 | 00h | attr: b0 attach-on-insert; b2 enable device power cfg |
| 9Fh | 1 | ATT_HB | u8 | 00h | attr: b7 xD player mode |
| A0h | 1 | MS_PWR_LB | u8 | 08h | Memory Stick power lo (FET nibble cfg) |
| A1h | 1 | MS_PWR_HB | u8 | 00h | Memory Stick power hi |
| A2h | 1 | Reserved | u8 | 80h | preserve default |
| A3h | 1 | Reserved | u8 | 00h | preserve default |
| A4h | 1 | xD_PWR_LB | u8 | 00h | xD power lo |
| A5h | 1 | xD_PWR_HB | u8 | 08h | xD power hi |
| A6h | 1 | SD_PWR_LB | u8 | 00h | SD power lo |
| A7h | 1 | SD_PWR_HB | u8 | 80h | SD power hi |
| A8h | 1 | LED_BLK_INT | u8 | 02h | LED blink interval (×50 ms; b7=idle on/off) |
| A9h | 1 | LED_BLK_DUR | u8 | 28h | LED blink seconds after access |
| AAh–B0h | 7 | DEV0_ID_STR | ASCII | "COMBO" | LUN id string (combo) |
| B1h–B7h | 7 | DEV1_ID_STR | ASCII | "MS" | Memory Stick id |
| B8h–BEh | 7 | DEV2_ID_STR | ASCII | "SM" | xD id ("SM"→"xD" at runtime) |
| BFh–C5h | 7 | DEV3_ID_STR | ASCII | "SD/MMC" | SD/MMC id |
| C6h–CDh | 8 | INQ_VEN_STR | ASCII | "Generic" | SCSI inquiry vendor (if ATT_LB b4 set) |
| CEh–D2h | 5 | INQ_PRD_STR | ASCII | "2240" | SCSI inquiry product |
| D3h | 1 | DYN_NUM_LUN | u8 | FFh | number of LUNs; FF=default |
| D4h–D7h | 4 | DEV_LUN_MAP | u8[4] | FF FF FF FF | device→LUN map; all FF=default |
| D8h–DAh | 3 | Reserved | bytes | 00 03 07 | "Not Applicable"; preserve defaults |
| DBh–DDh | 3 | Reserved | bytes | 5C 56 97 | "Not Applicable"; preserve defaults |
| DEh–FBh | 30 | Not Applicable | bytes | 00 | preserve (zero) |
| FCh–FFh | 4 | NVSTORE_SIG | ASCII | "ATA2" | **must be "ATA2" or config is rejected** |

## Codec rules

1. **Encode**: lay down each field at its offset; for string-descriptor fields
   write bLength = 2 + 2·len(text), bDescriptorType = 03h, then UTF-16LE text,
   then zero-pad the remaining field width. ASCII id/inquiry fields: write text,
   zero-pad to field width. VID/PID/LangID little-endian. Always write `"ATA2"`
   at FCh–FFh. Preserve the nonzero reserved defaults (A2h, D8h–DDh) unless the
   caller overrides.
2. **Decode**: reverse; read string text using the stored bLength, decode
   UTF-16LE / ASCII; expose VID/PID/strings/attributes as a struct; verify the
   `"ATA2"` signature and report if absent.
3. **Default image**: every byte's default in the table is known, so the codec
   can synthesize the canonical 256-byte default image — used as a golden test
   vector (TDD) without needing to read hardware.

## Correction to earlier scaffold

`src/usb2244/imagefile.py` currently hard-codes `EEPROM_SIZE = 512` (from an
early web claim). The **configuration image is 256 bytes**. Whether the on-wire
`nvstore`/DFU payload is 256 or a 512-padded block is still TBD (confirm when we
exercise the DFU transport). Plan B will introduce `CONFIG_SIZE = 256` for the
codec and reconcile the image-file size.
