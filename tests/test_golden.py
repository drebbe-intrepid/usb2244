"""Validate our codec against USBDM's real, known-good 512-byte write image.

Captured live via USBPcap from a successful USBDM "Program" of the board
(protocol/USB2244-protocol.md, "RESOLVED 2026-06-17"). This is the ground truth:
if our encoder reproduces this image byte-for-byte, our write will behave exactly
like USBDM's.
"""
from pathlib import Path

from usb2244 import config, imagefile

GOLDEN = Path(__file__).parent / "fixtures" / "usbdm_golden_write_512.bin"


def _golden() -> bytes:
    return GOLDEN.read_bytes()


def test_golden_is_512_bytes():
    assert len(_golden()) == imagefile.EEPROM_SIZE == 512


def test_golden_slot0_signature_is_lowercase_ata2():
    slot0 = _golden()[:256]
    assert slot0[0xFC:0x100] == b"ata2"
    assert config.has_valid_signature(slot0)


def test_golden_decodes_to_expected_config():
    cfg = config.decode(_golden()[:256])
    assert cfg.vid == 0x0424
    assert cfg.pid == 0x2240
    assert cfg.serial_number == "000000225001"
    assert cfg.manufacturer == "Generic"
    assert cfg.product == "Free Wili 4 Reader"


def test_encoder_reproduces_golden_slot0_byte_for_byte():
    """The crucial test: decode then re-encode must be byte-identical to USBDM."""
    slot0 = _golden()[:256]
    re = config.encode(config.decode(slot0))
    assert re == slot0, "encoder diverges from USBDM at offsets " + ", ".join(
        f"0x{i:02x}" for i in range(256) if re[i] != slot0[i]
    )


def test_build_eeprom_image_duplicates_config_into_two_slots():
    slot0 = _golden()[:256]
    cfg = config.decode(slot0)
    img = imagefile.build_eeprom_image(config.encode(cfg))
    assert len(img) == 512
    assert img[:256] == slot0          # slot 0 == USBDM's slot 0
    assert img[256:] == img[:256]      # both slots identical (robust default)
