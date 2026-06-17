import pytest

from usb2244 import imagefile


def test_eeprom_size_is_512():
    assert imagefile.EEPROM_SIZE == 512


def test_write_then_read_roundtrips(tmp_path):
    data = bytes(range(256)) + bytes(range(256))  # 512 bytes
    path = tmp_path / "img.bin"
    imagefile.write_image(path, data)
    assert imagefile.read_image(path) == data


def test_write_rejects_wrong_length(tmp_path):
    with pytest.raises(ValueError, match="512"):
        imagefile.write_image(tmp_path / "bad.bin", b"\x00" * 511)


def test_read_rejects_wrong_length(tmp_path):
    path = tmp_path / "short.bin"
    path.write_bytes(b"\x00" * 100)
    with pytest.raises(ValueError, match="512"):
        imagefile.read_image(path)
