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
