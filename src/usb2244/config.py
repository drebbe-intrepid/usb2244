"""USB2244 configuration EEPROM codec.

Byte map and defaults from protocol/USB2244-eeprom-map.md (datasheet §7.2).
The configuration image is 256 bytes ending with the ASCII signature "ATA2".
"""
from __future__ import annotations

CONFIG_SIZE = 256
SIGNATURE = b"ATA2"
SIGNATURE_OFFSET = 0xFC
STRING_DESC_TYPE = 0x03


def string_descriptor_length(text: str) -> int:
    """USB string descriptor bLength: 2 header bytes + 2 per UTF-16 char."""
    return 2 + 2 * len(text)


def encode_utf16_field(text: str, width: int) -> bytes:
    """UTF-16LE encode text, zero-padded to a fixed field width."""
    data = text.encode("utf-16-le")
    if len(data) > width:
        raise ValueError(
            f"string {text!r} too long: {len(data)} bytes > field width {width}"
        )
    return data + b"\x00" * (width - len(data))


def decode_utf16_field(field_bytes: bytes, length_byte: int) -> str:
    """Decode a UTF-16LE string field using its descriptor bLength byte."""
    text_bytes = max(0, length_byte - 2)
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
