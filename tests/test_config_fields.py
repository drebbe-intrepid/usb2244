import pytest

from usb2244 import config


def test_constants():
    assert config.CONFIG_SIZE == 256
    assert config.SIGNATURE == b"ata2"
    assert config.SIGNATURE_OFFSET == 0xFC
    assert config.STRING_DESC_TYPE == 0x03


def test_string_descriptor_length():
    assert config.string_descriptor_length("") == 2
    assert config.string_descriptor_length("Generic") == 16
    assert config.string_descriptor_length("000000225001") == 26


def test_encode_utf16_field_pads_to_width():
    # USB string-descriptor fields pad with 0xFF (matches USBDM's image).
    out = config.encode_utf16_field("AB", 8)
    assert out == b"A\x00B\x00\xff\xff\xff\xff"
    assert len(out) == 8


def test_encode_utf16_field_rejects_too_long():
    with pytest.raises(ValueError, match="too long"):
        config.encode_utf16_field("ABCDE", 8)


def test_decode_utf16_field_uses_length_byte():
    field = b"A\x00B\x00\x00\x00\x00\x00"
    assert config.decode_utf16_field(field, 6) == "AB"


def test_encode_ascii_field_pads_and_rejects():
    assert config.encode_ascii_field("MS", 7) == b"MS\x00\x00\x00\x00\x00"
    with pytest.raises(ValueError, match="too long"):
        config.encode_ascii_field("TOOLONG!", 7)


def test_decode_ascii_field_strips_padding():
    assert config.decode_ascii_field(b"SD/MMC\x00") == "SD/MMC"
