import pytest

from usb2244 import config
from usb2244.config import Config


def test_default_image_size_and_signature():
    img = config.encode(Config())
    assert len(img) == config.CONFIG_SIZE
    assert img[0xFC:0x100] == b"ata2"


def test_default_vid_pid_little_endian():
    img = config.encode(Config())
    assert img[0x1A:0x1C] == b"\x24\x04"
    assert img[0x1C:0x1E] == b"\x40\x22"


def test_serial_descriptor_bytes():
    img = config.encode(Config(serial_number="000000225001"))
    assert img[0x00] == 0x1A
    assert img[0x01] == 0x03
    assert img[0x02:0x0E] == "000000225001".encode("utf-16-le")[:12]


def test_serial_rejects_non_hex_digits():
    with pytest.raises(ValueError, match="1 to 12 hexadecimal digits"):
        config.encode(Config(serial_number="FXTRAM"))


def test_language_block_defaults():
    img = config.encode(Config())
    assert img[0x1E] == 0x04 and img[0x1F] == 0x03
    assert img[0x20:0x22] == b"\x09\x04"


def test_manufacturer_and_product_strings():
    img = config.encode(Config(manufacturer="Generic", product="Acme Reader"))
    assert img[0x22] == 0x10 and img[0x23] == 0x03
    assert img[0x24:0x32] == "Generic".encode("utf-16-le").ljust(14, b"\xff")
    assert img[0x5E] == config.string_descriptor_length("Acme Reader")
    assert img[0x5F] == 0x03
    assert img[0x60:].startswith("Acme Reader".encode("utf-16-le"))


def test_attribute_power_and_led_defaults():
    img = config.encode(Config())
    assert img[0x9A] == 0x80
    assert img[0x9B] == 0x30
    assert img[0x9C] == 0x40
    assert img[0xA8] == 0x02 and img[0xA9] == 0x28


def test_reserved_defaults_preserved():
    img = config.encode(Config())
    assert img[0xA2] == 0x80 and img[0xA3] == 0x00
    assert img[0xD8:0xDB] == bytes((0x00, 0x03, 0x07))
    assert img[0xDB:0xDE] == bytes((0x5C, 0x56, 0x97))
    assert img[0xDE:0xFC] == b"\x00" * 30


def test_ascii_id_and_inquiry_strings():
    img = config.encode(Config())
    assert img[0xAA:0xB1] == b"COMBO\x00\x00"
    assert img[0xBF:0xC6] == b"SD/MMC\x00"
    assert img[0xC6:0xCE] == b"Generic\x00"
    assert img[0xCE:0xD3] == b"2240\x00"
    assert img[0xD3] == 0xFF
    assert img[0xD4:0xD8] == b"\xFF\xFF\xFF\xFF"


def test_default_product_length_byte_is_computed():
    # Datasheet lists USB_PRD_STR_LEN default 0x24, but that is inconsistent
    # with its own default product string "Ultra Fast Media Reader" (23 chars).
    # A valid USB string descriptor bLength must be 2 + 2*chars = 0x30.
    img = config.encode(Config())
    assert img[0x5E] == 0x30
