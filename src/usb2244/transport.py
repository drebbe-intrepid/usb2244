"""Find the USB2244 board over USB and adapt it to a DFU ctrl_transfer.

The finder is injectable so unit tests run without pyusb's libusb backend.
"""
from __future__ import annotations

USB_VID = 0x0424
PID_MSC = 0x2240   # mass-storage (normal) mode
PID_DFU = 0x2DF0   # DFU programming mode (WinUSB / SMSC DFU Driver v2)


class DeviceNotFound(Exception):
    """Raised when no matching USB2244 is present."""


def _default_finder(**kwargs):
    import usb.core
    import libusb_package
    return usb.core.find(backend=libusb_package.get_libusb1_backend(),
                         **kwargs)


def find_device(pid: int, vid: int = USB_VID, finder=_default_finder):
    """Return the pyusb device matching (vid, pid), or raise DeviceNotFound."""
    dev = finder(idVendor=vid, idProduct=pid)
    if dev is None:
        raise DeviceNotFound(f"no USB device {vid:04X}:{pid:04X} found")
    return dev


def make_ctrl_transfer(device):
    """Adapt a pyusb device to the Dfu engine's ctrl_transfer callable."""
    def ctrl_transfer(bmRequestType, bRequest, wValue, wIndex, data_or_length):
        return device.ctrl_transfer(bmRequestType, bRequest, wValue, wIndex,
                                    data_or_length)
    return ctrl_transfer
