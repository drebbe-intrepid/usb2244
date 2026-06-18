"""USB Device Firmware Upgrade (DFU 1.1) protocol engine.

Pure protocol over an injected ctrl_transfer callable so it is testable
without hardware. Request/state/status values are from the USB DFU 1.1 spec.
"""
from __future__ import annotations

from dataclasses import dataclass

# Class-specific request codes (DFU 1.1 Table 3.2)
DFU_DETACH = 0
DFU_DNLOAD = 1
DFU_UPLOAD = 2
DFU_GETSTATUS = 3
DFU_CLRSTATUS = 4
DFU_GETSTATE = 5
DFU_ABORT = 6

# bmRequestType: class request, interface recipient
REQTYPE_OUT = 0x21  # host -> device
REQTYPE_IN = 0xA1   # device -> host

# bState values (DFU 1.1 Section 6.1.2)
STATE_APP_IDLE = 0
STATE_APP_DETACH = 1
STATE_DFU_IDLE = 2
STATE_DFU_DNLOAD_SYNC = 3
STATE_DFU_DNBUSY = 4
STATE_DFU_DNLOAD_IDLE = 5
STATE_DFU_MANIFEST_SYNC = 6
STATE_DFU_MANIFEST = 7
STATE_DFU_MANIFEST_WAIT_RESET = 8
STATE_DFU_UPLOAD_IDLE = 9
STATE_DFU_ERROR = 10

# bStatus values (DFU 1.1 Section 6.1.2)
STATUS_OK = 0


@dataclass
class DfuStatus:
    """Parsed DFU_GETSTATUS response (6 bytes)."""
    status: int
    poll_timeout_ms: int
    state: int
    i_string: int

    @property
    def is_ok(self) -> bool:
        return self.status == STATUS_OK

    @classmethod
    def parse(cls, data: bytes) -> "DfuStatus":
        if len(data) != 6:
            raise ValueError(f"DFU status must be 6 bytes, got {len(data)}")
        poll = data[1] | (data[2] << 8) | (data[3] << 16)
        return cls(status=data[0], poll_timeout_ms=poll,
                   state=data[4], i_string=data[5])


class Dfu:
    """DFU 1.1 engine driving an injected ctrl_transfer callable.

    ctrl_transfer signature matches pyusb's Device.ctrl_transfer:
        ctrl_transfer(bmRequestType, bRequest, wValue, wIndex, data_or_length)
    For OUT requests data_or_length is the payload bytes (or None) and the
    return is the number of bytes written; for IN requests it is the length
    to read and the return is the bytes read.
    """

    def __init__(self, ctrl_transfer, interface: int = 0):
        self._ctrl = ctrl_transfer
        self.interface = interface

    def detach(self, timeout_ms: int) -> None:
        self._ctrl(REQTYPE_OUT, DFU_DETACH, timeout_ms, self.interface, None)

    def download(self, block_num: int, data: bytes) -> int:
        return self._ctrl(REQTYPE_OUT, DFU_DNLOAD, block_num, self.interface,
                          data)

    def upload(self, block_num: int, length: int) -> bytes:
        return bytes(self._ctrl(REQTYPE_IN, DFU_UPLOAD, block_num,
                                self.interface, length))

    def get_status(self) -> DfuStatus:
        data = self._ctrl(REQTYPE_IN, DFU_GETSTATUS, 0, self.interface, 6)
        return DfuStatus.parse(bytes(data))

    def get_state(self) -> int:
        data = self._ctrl(REQTYPE_IN, DFU_GETSTATE, 0, self.interface, 1)
        return bytes(data)[0]

    def clear_status(self) -> None:
        self._ctrl(REQTYPE_OUT, DFU_CLRSTATUS, 0, self.interface, None)

    def abort(self) -> None:
        self._ctrl(REQTYPE_OUT, DFU_ABORT, 0, self.interface, None)
