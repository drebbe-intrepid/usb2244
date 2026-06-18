"""Declarative registry of editable USB2244 config fields.

One source of truth for both GUI form generation and per-field help. Field
text/addresses/defaults follow protocol/USB2244-eeprom-map.md (datasheet §7.2).
"""
from __future__ import annotations

from dataclasses import dataclass

GROUP_ORDER = ["Identity", "Power", "Attributes", "Device IDs / Inquiry", "LUNs"]


@dataclass(frozen=True)
class FieldSpec:
    key: str
    group: str
    label: str
    kind: str
    config_attr: str
    help: str
    address: str
    default: str
    max_chars: int | None = None
    choices: tuple | None = None
    bit_index: int | None = None


_BM_ATTR_CHOICES = (
    ("Bus powered (0x80)", 0x80),
    ("Self powered (0xC0)", 0xC0),
    ("Bus powered + remote wake (0xA0)", 0xA0),
    ("Self powered + remote wake (0xE0)", 0xE0),
)

FIELDS: list[FieldSpec] = [
    # -- Identity --
    FieldSpec("serial_number", "Identity", "Serial number", "utf16_text",
              "serial_number",
              "USB serial-number string (UTF-16LE descriptor). Up to 12 hex "
              "characters; should be unique per device.",
              "0x02", "000000225001", max_chars=12),
    FieldSpec("vid", "Identity", "Vendor ID (hex)", "hex16", "vid",
              "USB Vendor ID, little-endian u16. Microchip default 0x0424.",
              "0x1A", "0424"),
    FieldSpec("pid", "Identity", "Product ID (hex)", "hex16", "pid",
              "USB Product ID, little-endian u16. Default 0x2240.",
              "0x1C", "2240"),
    FieldSpec("lang_id", "Identity", "Language ID (hex)", "hex16", "lang_id",
              "USB language ID, little-endian u16. 0x0409 = English (US).",
              "0x20", "0409"),
    FieldSpec("manufacturer", "Identity", "Manufacturer", "utf16_text",
              "manufacturer",
              "Manufacturer string descriptor (UTF-16LE). Up to 29 characters.",
              "0x24", "Generic", max_chars=29),
    FieldSpec("product", "Identity", "Product", "utf16_text", "product",
              "Product string descriptor (UTF-16LE). Up to 29 characters.",
              "0x60", "Ultra Fast Media Reader", max_chars=29),
    # -- Power --
    FieldSpec("bm_attributes", "Power", "Power source", "choice",
              "bm_attributes",
              "bmAttributes: bus- vs self-powered and optional remote wakeup.",
              "0x9A", "Bus powered (0x80)", choices=_BM_ATTR_CHOICES),
    FieldSpec("max_power", "Power", "Max power (mA)", "mA", "max_power",
              "MaxPower in milliamps (stored as value/2). Do NOT exceed "
              "100 mA. Default 96 mA (0x30).",
              "0x9B", "96"),
    FieldSpec("ms_power", "Power", "Memory Stick power (hex pair)", "bytepair",
              "ms_power",
              "Memory Stick power FET nibble config (low, high bytes). "
              "Datasheet default 08 00; leave unless you know the FET layout.",
              "0xA0", "08 00"),
    FieldSpec("xd_power", "Power", "xD power (hex pair)", "bytepair",
              "xd_power",
              "xD power FET nibble config (low, high bytes). Default 00 08.",
              "0xA4", "00 08"),
    FieldSpec("sd_power", "Power", "SD power (hex pair)", "bytepair",
              "sd_power",
              "SD power FET nibble config (low, high bytes). Default 00 80.",
              "0xA6", "00 80"),
    # -- Attributes --
    FieldSpec("att_lb.b4", "Attributes", "Use SCSI inquiry strings", "bit",
              "att_lb",
              "ATT_LB bit 4: use the inquiry vendor/product strings below for "
              "SCSI INQUIRY responses.",
              "0x9C", "off", bit_index=4),
    FieldSpec("att_lb.b6", "Attributes", "Reverse SD write-protect", "bit",
              "att_lb",
              "ATT_LB bit 6: invert SD card write-protect sense. Default on.",
              "0x9C", "on", bit_index=6),
    FieldSpec("att_hlb.b4", "Attributes", "LED polarity", "bit", "att_hlb",
              "ATT_HLB bit 4: LED active-high vs active-low polarity.",
              "0x9D", "off", bit_index=4),
    FieldSpec("att_hlb.b5", "Attributes", "Common activity LED", "bit",
              "att_hlb",
              "ATT_HLB bit 5: drive a single shared activity LED.",
              "0x9D", "off", bit_index=5),
    FieldSpec("att_lhb.b0", "Attributes", "Attach on card insert", "bit",
              "att_lhb",
              "ATT_LHB bit 0: only enumerate a LUN when media is inserted.",
              "0x9E", "off", bit_index=0),
    FieldSpec("att_lhb.b2", "Attributes", "Enable device power config", "bit",
              "att_lhb",
              "ATT_LHB bit 2: honor the per-slot power FET configuration bytes.",
              "0x9E", "off", bit_index=2),
    FieldSpec("att_hb.b7", "Attributes", "xD player mode", "bit", "att_hb",
              "ATT_HB bit 7: enable xD picture-card player mode.",
              "0x9F", "off", bit_index=7),
    FieldSpec("led_blink_interval", "Attributes", "LED blink interval", "number",
              "led_blink_interval",
              "LED blink interval in units of 50 ms (bit 7 = idle on/off). "
              "0–255. Default 0x02.",
              "0xA8", "2"),
    FieldSpec("led_blink_duration", "Attributes", "LED blink duration (s)",
              "number", "led_blink_duration",
              "Seconds the LED keeps blinking after access. 0–255. Default "
              "0x28 (40).",
              "0xA9", "40"),
    # -- Device IDs / Inquiry --
    FieldSpec("dev0_id", "Device IDs / Inquiry", "Device 0 ID (combo)", "ascii",
              "dev0_id",
              "ASCII LUN id string for the combo slot. Up to 7 characters.",
              "0xAA", "COMBO", max_chars=7),
    FieldSpec("dev1_id", "Device IDs / Inquiry", "Device 1 ID (MS)", "ascii",
              "dev1_id", "ASCII LUN id for Memory Stick. Up to 7 characters.",
              "0xB1", "MS", max_chars=7),
    FieldSpec("dev2_id", "Device IDs / Inquiry", "Device 2 ID (xD/SM)", "ascii",
              "dev2_id",
              "ASCII LUN id for xD/SmartMedia ('SM' shows as 'xD' at runtime). "
              "Up to 7 characters.",
              "0xB8", "SM", max_chars=7),
    FieldSpec("dev3_id", "Device IDs / Inquiry", "Device 3 ID (SD/MMC)", "ascii",
              "dev3_id", "ASCII LUN id for SD/MMC. Up to 7 characters.",
              "0xBF", "SD/MMC", max_chars=7),
    FieldSpec("inquiry_vendor", "Device IDs / Inquiry", "Inquiry vendor",
              "ascii", "inquiry_vendor",
              "SCSI INQUIRY vendor string (used when 'Use SCSI inquiry "
              "strings' is on). Up to 8 characters.",
              "0xC6", "Generic", max_chars=8),
    FieldSpec("inquiry_product", "Device IDs / Inquiry", "Inquiry product",
              "ascii", "inquiry_product",
              "SCSI INQUIRY product string. Up to 5 characters.",
              "0xCE", "2240", max_chars=5),
    # -- LUNs --
    FieldSpec("dyn_num_lun", "LUNs", "Dynamic LUN count", "number",
              "dyn_num_lun",
              "Number of LUNs to expose. 0xFF (255) = controller default.",
              "0xD3", "255"),
    FieldSpec("dev_lun_map", "LUNs", "Device→LUN map (4 hex bytes)",
              "byte_list", "dev_lun_map",
              "Four bytes mapping each device slot to a LUN. All FF = default.",
              "0xD4", "FF FF FF FF"),
]
