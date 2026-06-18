import pytest

from usb2244 import transport
from usb2244.transport import USB_VID, PID_MSC, PID_DFU


def test_known_ids():
    assert USB_VID == 0x0424
    assert PID_MSC == 0x2240
    assert PID_DFU == 0x2DF0


class FakeDevice:
    def __init__(self, vid, pid):
        self.idVendor = vid
        self.idProduct = pid
        self.transfers = []

    def ctrl_transfer(self, bmRequestType, bRequest, wValue, wIndex,
                      data_or_wLength):
        self.transfers.append((bmRequestType, bRequest, wValue, wIndex,
                              data_or_wLength))
        if bmRequestType & 0x80:
            return bytes(data_or_wLength if isinstance(data_or_wLength, int)
                         else len(data_or_wLength))
        return len(data_or_wLength) if data_or_wLength else 0


def test_find_returns_matching_device():
    devs = [FakeDevice(0x0424, 0x2DF0), FakeDevice(0x1234, 0x5678)]
    found = transport.find_device(
        PID_DFU, finder=lambda **k: next(
            (d for d in devs if d.idVendor == k["idVendor"]
             and d.idProduct == k["idProduct"]), None))
    assert found is not None and found.idProduct == 0x2DF0


def test_find_raises_when_absent():
    with pytest.raises(transport.DeviceNotFound):
        transport.find_device(PID_DFU, finder=lambda **k: None)


def test_ctrl_transfer_adapter_delegates_to_device():
    dev = FakeDevice(0x0424, 0x2DF0)
    ct = transport.make_ctrl_transfer(dev)
    ct(0x21, 0, 1000, 0, None)
    assert dev.transfers[0] == (0x21, 0, 1000, 0, None)
