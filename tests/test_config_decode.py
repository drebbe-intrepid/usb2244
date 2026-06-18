import pytest

from usb2244 import config
from usb2244.config import Config


def test_has_valid_signature():
    img = config.encode(Config())
    assert config.has_valid_signature(img) is True
    bad = bytearray(img)
    bad[0xFC] = 0x00
    assert config.has_valid_signature(bytes(bad)) is False


def test_decode_default_roundtrip():
    cfg = Config()
    assert config.decode(config.encode(cfg)) == cfg


def test_decode_custom_roundtrip():
    cfg = Config(vid=0x1234, pid=0xABCD, serial_number="DEADBEEF0001",
                 manufacturer="Intrepid", product="USB2244 Programmer",
                 bm_attributes=0xA0, max_power=0x32,
                 ms_power=(0x1A, 0x10), xd_power=(0x18, 0x10),
                 sd_power=(0x1A, 0x90), led_blink_interval=0x05,
                 led_blink_duration=0x0A, dyn_num_lun=0x02,
                 dev_lun_map=(0x00, 0x01, 0x02, 0xFF))
    assert config.decode(config.encode(cfg)) == cfg


def test_decode_rejects_odd_utf16_length():
    img = bytearray(config.encode(Config()))
    img[0x00] = 0x1B  # odd serial bLength (text_bytes = 25, odd)
    with pytest.raises(ValueError, match="odd"):
        config.decode(bytes(img))


def test_decode_reads_expected_fields():
    img = config.encode(Config(vid=0x0424, pid=0x2240))
    cfg = config.decode(img)
    assert cfg.vid == 0x0424
    assert cfg.pid == 0x2240
    assert cfg.manufacturer == "Generic"
    assert cfg.dev_lun_map == (0xFF, 0xFF, 0xFF, 0xFF)


def test_decode_rejects_wrong_size():
    with pytest.raises(ValueError, match="256"):
        config.decode(b"\x00" * 100)
