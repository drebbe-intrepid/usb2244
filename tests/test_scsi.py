"""Unit tests for the SCSI vendor-command logic, using an injected fake device."""
from pathlib import Path

import pytest

from usb2244 import config, imagefile, scsi

GOLDEN = (Path(__file__).parent / "fixtures" / "usbdm_golden_write_512.bin").read_bytes()


def test_read_config_cdb_shape():
    cdb = scsi.read_config_cdb(0x40)
    assert cdb[:5] == bytes([0xCF, 0x54, 0x03, 0x40, 0x40])
    assert len(cdb) == 16


def test_write_cdb_shape():
    cdb = scsi.write_cdb()
    assert cdb[:6] == bytes([0xCF, 0x54, 0x04, 0x00, 0x00, 0x00])
    assert len(cdb) == 16


class FakeDevice:
    """Emulates the chip: serves CF 54 03 pages from `config_bytes`, records writes."""

    def __init__(self, config_bytes: bytes):
        self.config = bytes(config_bytes)
        self.written = None

    def ioctl(self, cdb, data_in, data):
        if cdb[2] == scsi.OP_READ:          # CF 54 03 <offset> <count>
            offset, count = cdb[3], cdb[4]
            page = self.config[offset:offset + count].ljust(count, b"\x00")
            return 0, b"\x00" + page         # framing byte + data
        if cdb[2] == scsi.OP_WRITE:          # CF 54 04 ... 512B OUT
            self.written = bytes(data)
            return 0, b""
        raise AssertionError(f"unexpected CDB {cdb[:3].hex()}")


def test_read_config_reassembles_four_pages():
    fake = FakeDevice(GOLDEN[:256])
    drive = scsi.ScsiDrive(99, ioctl=fake.ioctl)
    got = drive.read_config()
    assert got == GOLDEN[:256]
    assert config.decode(got).product == "Free Wili 4 Reader"


def test_write_image_sends_full_512_bytes():
    fake = FakeDevice(GOLDEN[:256])
    drive = scsi.ScsiDrive(99, ioctl=fake.ioctl)
    image = imagefile.build_eeprom_image(GOLDEN[:256])
    drive.write_image(image)
    assert fake.written == image
    assert len(fake.written) == 512


def test_write_image_rejects_wrong_length():
    fake = FakeDevice(GOLDEN[:256])
    drive = scsi.ScsiDrive(99, ioctl=fake.ioctl)
    with pytest.raises(ValueError, match="512 bytes"):
        drive.write_image(b"\x00" * 256)


def test_read_page_nonzero_status_raises():
    def bad_ioctl(cdb, data_in, data):
        return 0x02, b"\x00" * len(data)     # CHECK CONDITION
    drive = scsi.ScsiDrive(99, ioctl=bad_ioctl)
    with pytest.raises(scsi.ScsiError, match="ScsiStatus"):
        drive.read_page(0x00)
