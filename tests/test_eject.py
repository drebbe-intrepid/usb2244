import pytest

from usb2244 import scsi


class _FakeBackend:
    def __init__(self, devinst=42, found=True):
        self._devinst = devinst
        self._found = found
        self.ejected = []

    def devinst_for_drive(self, index):
        if not self._found:
            raise scsi.EjectError(f"no device for PhysicalDrive{index}")
        return self._devinst

    def request_eject(self, devinst):
        self.ejected.append(devinst)


def test_eject_drive_requests_eject_for_resolved_devinst():
    be = _FakeBackend(devinst=7)
    scsi.eject_drive(3, backend=be)
    assert be.ejected == [7]


def test_eject_drive_raises_when_device_not_found():
    be = _FakeBackend(found=False)
    with pytest.raises(scsi.EjectError):
        scsi.eject_drive(9, backend=be)


def test_is_admin_returns_bool_without_raising():
    assert isinstance(scsi.is_admin(), bool)
