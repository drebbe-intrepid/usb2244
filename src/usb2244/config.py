"""USB2244 configuration EEPROM codec.

Byte map and defaults from protocol/USB2244-eeprom-map.md (datasheet §7.2).
The configuration image is 256 bytes ending with the signature "ata2" (lowercase
on the wire — see protocol/USB2244-protocol.md, "RESOLVED 2026-06-17").
"""
from __future__ import annotations
from dataclasses import dataclass

CONFIG_SIZE = 256
SIGNATURE = b"ata2"
SIGNATURE_OFFSET = 0xFC
STRING_DESC_TYPE = 0x03
# USB string-descriptor fields are padded with 0xFF (the EEPROM-erased value),
# matching USBDM's known-good image. Fixed-width ASCII fields pad with 0x00.
STRING_PAD = 0xFF
HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def string_descriptor_length(text: str) -> int:
    """USB string descriptor bLength: 2 header bytes + 2 per UTF-16 char."""
    return 2 + 2 * len(text)


def encode_utf16_field(text: str, width: int) -> bytes:
    """UTF-16LE encode text, padded to a fixed field width with 0xFF.

    USBDM pads unused string-descriptor space with 0xFF (erased EEPROM), not
    0x00; the bLength byte governs how much the device reads, so padding is
    cosmetic to the device but kept identical to USBDM for safe writes.
    """
    data = text.encode("utf-16-le")
    if len(data) > width:
        raise ValueError(
            f"string {text!r} too long: {len(data)} bytes > field width {width}"
        )
    return data + bytes([STRING_PAD]) * (width - len(data))


def decode_utf16_field(field_bytes: bytes, length_byte: int) -> str:
    """Decode a UTF-16LE string field using its descriptor bLength byte."""
    text_bytes = max(0, length_byte - 2)
    if text_bytes % 2 != 0:
        raise ValueError(f"UTF-16 string length byte {length_byte} is odd")
    return field_bytes[:text_bytes].decode("utf-16-le")


def encode_ascii_field(text: str, width: int) -> bytes:
    """ASCII encode text, zero-padded to a fixed field width."""
    data = text.encode("ascii")
    if len(data) > width:
        raise ValueError(
            f"string {text!r} too long: {len(data)} bytes > field width {width}"
        )
    return data + b"\x00" * (width - len(data))


def decode_ascii_field(field_bytes: bytes) -> str:
    """Decode an ASCII field, stripping trailing zero padding."""
    return field_bytes.split(b"\x00", 1)[0].decode("ascii")


# Field offsets (hex addresses within the 256-byte image) and widths.
OFF_SER_LEN = 0x00
OFF_SER_TYP = 0x01
OFF_SER_NUM = 0x02
LEN_SER_NUM = 24
OFF_VID = 0x1A
OFF_PID = 0x1C
OFF_LANG_LEN = 0x1E
OFF_LANG_TYP = 0x1F
OFF_LANG_ID = 0x20
OFF_MFR_LEN = 0x22
OFF_MFR_TYP = 0x23
OFF_MFR_STR = 0x24
LEN_MFR_STR = 58
OFF_PRD_LEN = 0x5E
OFF_PRD_TYP = 0x5F
OFF_PRD_STR = 0x60
LEN_PRD_STR = 58
OFF_BM_ATT = 0x9A
OFF_MAX_PWR = 0x9B
OFF_ATT_LB = 0x9C
OFF_ATT_HLB = 0x9D
OFF_ATT_LHB = 0x9E
OFF_ATT_HB = 0x9F
OFF_MS_PWR = 0xA0
OFF_RES_A2 = 0xA2
OFF_XD_PWR = 0xA4
OFF_SD_PWR = 0xA6
OFF_LED_INT = 0xA8
OFF_LED_DUR = 0xA9
OFF_DEV0 = 0xAA
OFF_DEV1 = 0xB1
OFF_DEV2 = 0xB8
OFF_DEV3 = 0xBF
LEN_DEV = 7
OFF_INQ_VEN = 0xC6
LEN_INQ_VEN = 8
OFF_INQ_PRD = 0xCE
LEN_INQ_PRD = 5
OFF_DYN_NUM_LUN = 0xD3
OFF_DEV_LUN_MAP = 0xD4
LEN_DEV_LUN_MAP = 4
OFF_RES_D8 = 0xD8
OFF_RES_DB = 0xDB


@dataclass
class Config:
    """High-level USB2244 configuration (datasheet defaults)."""
    serial_number: str = "000000225001"
    vid: int = 0x0424
    pid: int = 0x2240
    lang_id: int = 0x0409
    manufacturer: str = "Generic"
    product: str = "Ultra Fast Media Reader"
    bm_attributes: int = 0x80
    max_power: int = 0x30
    att_lb: int = 0x40
    att_hlb: int = 0x00
    att_lhb: int = 0x00
    att_hb: int = 0x00
    ms_power: tuple[int, int] = (0x08, 0x00)
    xd_power: tuple[int, int] = (0x00, 0x08)
    sd_power: tuple[int, int] = (0x00, 0x80)
    led_blink_interval: int = 0x02
    led_blink_duration: int = 0x28
    dev0_id: str = "COMBO"
    dev1_id: str = "MS"
    dev2_id: str = "SM"
    dev3_id: str = "SD/MMC"
    inquiry_vendor: str = "Generic"
    inquiry_product: str = "2240"
    dyn_num_lun: int = 0xFF
    dev_lun_map: tuple[int, int, int, int] = (0xFF, 0xFF, 0xFF, 0xFF)


def encode(cfg: Config) -> bytes:
    """Encode a Config into the 256-byte EEPROM image."""
    if not (1 <= len(cfg.serial_number) <= 12) or any(
        char not in HEX_DIGITS for char in cfg.serial_number
    ):
        raise ValueError(
            "USB2244 serial_number must contain 1 to 12 hexadecimal digits"
        )

    buf = bytearray(CONFIG_SIZE)

    buf[OFF_SER_LEN] = string_descriptor_length(cfg.serial_number)
    buf[OFF_SER_TYP] = STRING_DESC_TYPE
    buf[OFF_SER_NUM:OFF_SER_NUM + LEN_SER_NUM] = encode_utf16_field(
        cfg.serial_number, LEN_SER_NUM)

    buf[OFF_VID:OFF_VID + 2] = cfg.vid.to_bytes(2, "little")
    buf[OFF_PID:OFF_PID + 2] = cfg.pid.to_bytes(2, "little")

    buf[OFF_LANG_LEN] = 0x04
    buf[OFF_LANG_TYP] = STRING_DESC_TYPE
    buf[OFF_LANG_ID:OFF_LANG_ID + 2] = cfg.lang_id.to_bytes(2, "little")

    buf[OFF_MFR_LEN] = string_descriptor_length(cfg.manufacturer)
    buf[OFF_MFR_TYP] = STRING_DESC_TYPE
    buf[OFF_MFR_STR:OFF_MFR_STR + LEN_MFR_STR] = encode_utf16_field(
        cfg.manufacturer, LEN_MFR_STR)

    buf[OFF_PRD_LEN] = string_descriptor_length(cfg.product)
    buf[OFF_PRD_TYP] = STRING_DESC_TYPE
    buf[OFF_PRD_STR:OFF_PRD_STR + LEN_PRD_STR] = encode_utf16_field(
        cfg.product, LEN_PRD_STR)

    buf[OFF_BM_ATT] = cfg.bm_attributes
    buf[OFF_MAX_PWR] = cfg.max_power
    buf[OFF_ATT_LB] = cfg.att_lb
    buf[OFF_ATT_HLB] = cfg.att_hlb
    buf[OFF_ATT_LHB] = cfg.att_lhb
    buf[OFF_ATT_HB] = cfg.att_hb

    buf[OFF_MS_PWR], buf[OFF_MS_PWR + 1] = cfg.ms_power
    buf[OFF_RES_A2], buf[OFF_RES_A2 + 1] = 0x80, 0x00
    buf[OFF_XD_PWR], buf[OFF_XD_PWR + 1] = cfg.xd_power
    buf[OFF_SD_PWR], buf[OFF_SD_PWR + 1] = cfg.sd_power

    buf[OFF_LED_INT] = cfg.led_blink_interval
    buf[OFF_LED_DUR] = cfg.led_blink_duration

    buf[OFF_DEV0:OFF_DEV0 + LEN_DEV] = encode_ascii_field(cfg.dev0_id, LEN_DEV)
    buf[OFF_DEV1:OFF_DEV1 + LEN_DEV] = encode_ascii_field(cfg.dev1_id, LEN_DEV)
    buf[OFF_DEV2:OFF_DEV2 + LEN_DEV] = encode_ascii_field(cfg.dev2_id, LEN_DEV)
    buf[OFF_DEV3:OFF_DEV3 + LEN_DEV] = encode_ascii_field(cfg.dev3_id, LEN_DEV)
    buf[OFF_INQ_VEN:OFF_INQ_VEN + LEN_INQ_VEN] = encode_ascii_field(
        cfg.inquiry_vendor, LEN_INQ_VEN)
    buf[OFF_INQ_PRD:OFF_INQ_PRD + LEN_INQ_PRD] = encode_ascii_field(
        cfg.inquiry_product, LEN_INQ_PRD)

    buf[OFF_DYN_NUM_LUN] = cfg.dyn_num_lun
    if len(cfg.dev_lun_map) != LEN_DEV_LUN_MAP:
        raise ValueError("dev_lun_map must have exactly 4 bytes")
    buf[OFF_DEV_LUN_MAP:OFF_DEV_LUN_MAP + LEN_DEV_LUN_MAP] = bytes(cfg.dev_lun_map)
    buf[OFF_RES_D8:OFF_RES_D8 + 3] = bytes((0x00, 0x03, 0x07))
    buf[OFF_RES_DB:OFF_RES_DB + 3] = bytes((0x5C, 0x56, 0x97))

    buf[SIGNATURE_OFFSET:SIGNATURE_OFFSET + len(SIGNATURE)] = SIGNATURE
    return bytes(buf)


def has_valid_signature(data: bytes) -> bool:
    """True if the image carries the required 'ata2' NVSTORE signature."""
    return data[SIGNATURE_OFFSET:SIGNATURE_OFFSET + len(SIGNATURE)] == SIGNATURE


def increment_serial(serial: str) -> str:
    """Increment the trailing decimal run of a serial, preserving its width.

    For batch programming: '000000225001' -> '000000225002'. The numeric run
    keeps its digit count (zero-padded) and wraps within that width; any
    non-digit suffix is preserved.
    """
    import re
    m = re.search(r"(\d+)(\D*)$", serial)
    if not m:
        raise ValueError(f"serial {serial!r} has no numeric part to increment")
    num, suffix = m.group(1), m.group(2)
    width = len(num)
    nxt = (int(num) + 1) % (10 ** width)
    return serial[:m.start(1)] + str(nxt).zfill(width) + suffix


def decode(data: bytes) -> Config:
    """Decode a 256-byte EEPROM image into a Config.

    Does NOT validate the ata2 signature — a blank/invalid image still decodes
    so it can be inspected. Use has_valid_signature() to check validity.
    """
    if len(data) != CONFIG_SIZE:
        raise ValueError(
            f"config image must be {CONFIG_SIZE} bytes, got {len(data)}")
    return Config(
        serial_number=decode_utf16_field(
            data[OFF_SER_NUM:OFF_SER_NUM + LEN_SER_NUM], data[OFF_SER_LEN]),
        vid=int.from_bytes(data[OFF_VID:OFF_VID + 2], "little"),
        pid=int.from_bytes(data[OFF_PID:OFF_PID + 2], "little"),
        lang_id=int.from_bytes(data[OFF_LANG_ID:OFF_LANG_ID + 2], "little"),
        manufacturer=decode_utf16_field(
            data[OFF_MFR_STR:OFF_MFR_STR + LEN_MFR_STR], data[OFF_MFR_LEN]),
        product=decode_utf16_field(
            data[OFF_PRD_STR:OFF_PRD_STR + LEN_PRD_STR], data[OFF_PRD_LEN]),
        bm_attributes=data[OFF_BM_ATT],
        max_power=data[OFF_MAX_PWR],
        att_lb=data[OFF_ATT_LB],
        att_hlb=data[OFF_ATT_HLB],
        att_lhb=data[OFF_ATT_LHB],
        att_hb=data[OFF_ATT_HB],
        ms_power=(data[OFF_MS_PWR], data[OFF_MS_PWR + 1]),
        xd_power=(data[OFF_XD_PWR], data[OFF_XD_PWR + 1]),
        sd_power=(data[OFF_SD_PWR], data[OFF_SD_PWR + 1]),
        led_blink_interval=data[OFF_LED_INT],
        led_blink_duration=data[OFF_LED_DUR],
        dev0_id=decode_ascii_field(data[OFF_DEV0:OFF_DEV0 + LEN_DEV]),
        dev1_id=decode_ascii_field(data[OFF_DEV1:OFF_DEV1 + LEN_DEV]),
        dev2_id=decode_ascii_field(data[OFF_DEV2:OFF_DEV2 + LEN_DEV]),
        dev3_id=decode_ascii_field(data[OFF_DEV3:OFF_DEV3 + LEN_DEV]),
        inquiry_vendor=decode_ascii_field(
            data[OFF_INQ_VEN:OFF_INQ_VEN + LEN_INQ_VEN]),
        inquiry_product=decode_ascii_field(
            data[OFF_INQ_PRD:OFF_INQ_PRD + LEN_INQ_PRD]),
        dyn_num_lun=data[OFF_DYN_NUM_LUN],
        dev_lun_map=tuple(data[OFF_DEV_LUN_MAP:OFF_DEV_LUN_MAP + LEN_DEV_LUN_MAP]),
    )
