# USB2244 DFU Transport (Plan C) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the USB-DFU transport that reads and writes the 256-byte config image on the board in-system, reusing the DFU-over-WinUSB mechanism we reverse-engineered — our own implementation, no USBDM tool.

**Architecture:** A standard **USB DFU 1.1** engine (`dfu.py`) drives device firmware-class control transfers through an injected `ctrl_transfer` callable, so it is fully unit-testable with a recording fake — no hardware, no libusb backend. A thin `transport.py` finds the board via pyusb and adapts a real device handle to that callable. Board-specific glue (detach trigger, `nvstore` framing) is confirmed by one USB capture (Task 4) and implemented in a follow-on Plan D.

**Tech Stack:** Python 3.11+, `pytest`. New deps: `pyusb` + `libusb-package` (bundles `libusb-1.0` DLL for Windows; only needed for real hardware — unit tests inject fakes). Discovery: Wireshark + USBPcap.

**Reference:** USB DFU 1.1 spec (class requests below); `protocol/USB2244-protocol.md` (DFU mode PID 0x2DF0, WinUSB GUID `{08B51F61-6E16-11d3-979E-00D0E8431052}`); `protocol/USB2244-eeprom-map.md` (256-byte image).

---

## File Structure

- `src/usb2244/dfu.py` — DFU 1.1 constants, `DfuStatus` parsing, and a `Dfu` engine over an injected `ctrl_transfer`. Pure protocol; no pyusb import. One responsibility.
- `src/usb2244/transport.py` — find the USB2244 by VID/PID via pyusb and expose `ctrl_transfer`/claim/release; a fake backend for tests. Imports `usb.core` lazily.
- `tests/test_dfu.py`, `tests/test_transport.py` — TDD with fakes.
- (Task 4 deliverables) update `protocol/USB2244-protocol.md`, `src/usb2244/constants.py`, capture files.

Device-level `read_nvram`/`write_nvram` and CLI wiring of `read`/`write`/`backup` are **Plan D**, written after Task 4 confirms the framing.

---

## Task 1: DFU constants + DfuStatus

**Files:**
- Create: `src/usb2244/dfu.py`
- Test: `tests/test_dfu.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_dfu.py`:
```python
from usb2244 import dfu


def test_request_codes():
    assert dfu.DFU_DETACH == 0
    assert dfu.DFU_DNLOAD == 1
    assert dfu.DFU_UPLOAD == 2
    assert dfu.DFU_GETSTATUS == 3
    assert dfu.DFU_CLRSTATUS == 4
    assert dfu.DFU_GETSTATE == 5
    assert dfu.DFU_ABORT == 6


def test_request_type_directions():
    assert dfu.REQTYPE_OUT == 0x21  # host->device, class, interface
    assert dfu.REQTYPE_IN == 0xA1   # device->host, class, interface


def test_states_and_status_enums():
    assert dfu.STATE_DFU_IDLE == 2
    assert dfu.STATE_DFU_DNLOAD_IDLE == 5
    assert dfu.STATE_DFU_ERROR == 10
    assert dfu.STATUS_OK == 0


def test_dfu_status_parse():
    # bStatus=0, bwPollTimeout=0x000005 (5 ms LE), bState=2, iString=0
    st = dfu.DfuStatus.parse(bytes([0x00, 0x05, 0x00, 0x00, 0x02, 0x00]))
    assert st.status == 0
    assert st.poll_timeout_ms == 5
    assert st.state == dfu.STATE_DFU_IDLE
    assert st.i_string == 0
    assert st.is_ok is True


def test_dfu_status_parse_rejects_short():
    import pytest
    with pytest.raises(ValueError, match="6 bytes"):
        dfu.DfuStatus.parse(bytes([0, 0, 0]))
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_dfu.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'usb2244.dfu'`

- [ ] **Step 3: Write the implementation**

Create `src/usb2244/dfu.py`:
```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_dfu.py -v`
Expected: PASS (5 passed)

- [ ] **Step 5: Commit**

```powershell
git add src/usb2244/dfu.py tests/test_dfu.py
git commit -m "feat: DFU 1.1 constants and status parsing"
```

---

## Task 2: Dfu engine over injected ctrl_transfer

**Files:**
- Modify: `src/usb2244/dfu.py`
- Test: `tests/test_dfu_engine.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_dfu_engine.py`:
```python
from usb2244 import dfu
from usb2244.dfu import Dfu


class FakeCtrl:
    """Records control transfers; returns queued responses for IN transfers."""
    def __init__(self, in_responses=None):
        self.calls = []
        self._in = list(in_responses or [])

    def __call__(self, bmRequestType, bRequest, wValue, wIndex, data_or_length):
        self.calls.append((bmRequestType, bRequest, wValue, wIndex,
                           data_or_length))
        if bmRequestType == dfu.REQTYPE_IN:
            return self._in.pop(0)
        return len(data_or_length) if data_or_length else 0


def test_detach_sends_correct_transfer():
    fake = FakeCtrl()
    Dfu(fake, interface=0).detach(timeout_ms=1000)
    assert fake.calls[0] == (dfu.REQTYPE_OUT, dfu.DFU_DETACH, 1000, 0, None)


def test_download_sends_block_and_data():
    fake = FakeCtrl()
    n = Dfu(fake).download(block_num=2, data=b"\xAA\xBB")
    assert fake.calls[0] == (dfu.REQTYPE_OUT, dfu.DFU_DNLOAD, 2, 0, b"\xAA\xBB")
    assert n == 2


def test_upload_requests_length_and_returns_data():
    fake = FakeCtrl(in_responses=[b"\x01\x02\x03\x04"])
    out = Dfu(fake).upload(block_num=0, length=4)
    assert fake.calls[0] == (dfu.REQTYPE_IN, dfu.DFU_UPLOAD, 0, 0, 4)
    assert out == b"\x01\x02\x03\x04"


def test_get_status_parses_response():
    fake = FakeCtrl(in_responses=[bytes([0, 5, 0, 0, dfu.STATE_DFU_IDLE, 0])])
    st = Dfu(fake).get_status()
    assert fake.calls[0] == (dfu.REQTYPE_IN, dfu.DFU_GETSTATUS, 0, 0, 6)
    assert st.state == dfu.STATE_DFU_IDLE and st.is_ok


def test_clear_status_and_abort():
    fake = FakeCtrl()
    d = Dfu(fake)
    d.clear_status()
    d.abort()
    assert fake.calls[0][:2] == (dfu.REQTYPE_OUT, dfu.DFU_CLRSTATUS)
    assert fake.calls[1][:2] == (dfu.REQTYPE_OUT, dfu.DFU_ABORT)


def test_interface_is_passed_as_windex():
    fake = FakeCtrl(in_responses=[bytes([0, 0, 0, 0, 2, 0])])
    Dfu(fake, interface=3).get_status()
    assert fake.calls[0][3] == 3  # wIndex == interface
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_dfu_engine.py -v`
Expected: FAIL — `ImportError: cannot import name 'Dfu'`

- [ ] **Step 3: Write the implementation (append to `src/usb2244/dfu.py`)**

Append to `src/usb2244/dfu.py`:
```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_dfu_engine.py -v`
Expected: PASS (6 passed)

- [ ] **Step 5: Commit**

```powershell
git add src/usb2244/dfu.py tests/test_dfu_engine.py
git commit -m "feat: DFU engine (detach/download/upload/status) over injected transfer"
```

---

## Task 3: Device finder / transport (pyusb)

Add `pyusb` + `libusb-package` deps and a `transport.py` that finds the USB2244
and adapts a pyusb device to the `ctrl_transfer` callable. The finder is
injectable so tests need no hardware/backend.

**Files:**
- Modify: `pyproject.toml` (add deps)
- Create: `src/usb2244/transport.py`
- Test: `tests/test_transport.py`

- [ ] **Step 1: Add dependencies**

Edit `pyproject.toml` — change `dependencies = []` to:
```toml
dependencies = ["pyusb>=1.2", "libusb-package>=1.0"]
```
Then install: `.\.venv\Scripts\python.exe -m pip install -e .`
Expected: pyusb + libusb-package install.

- [ ] **Step 2: Write the failing tests**

Create `tests/test_transport.py`:
```python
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
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_transport.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'usb2244.transport'`

- [ ] **Step 4: Write the implementation**

Create `src/usb2244/transport.py`:
```python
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
```

- [ ] **Step 5: Run tests + full suite**

Run: `.\.venv\Scripts\python.exe -m pytest -q`
Expected: all green (existing + new dfu/transport tests).

- [ ] **Step 6: Commit**

```powershell
git add pyproject.toml src/usb2244/transport.py tests/test_transport.py
git commit -m "feat: USB2244 device finder and ctrl_transfer adapter (pyusb)"
```

---

## Task 4: Hardware discovery — confirm detach + nvstore framing (interactive, no TDD)

Investigation against the real board. Produces the facts Plan D needs. Stop and
report once deliverables exist.

**Deliverables:**
- Update `protocol/USB2244-protocol.md` with confirmed framing
- Update/create `src/usb2244/constants.py` with the DFU interface number, block
  size, and the exact detach trigger
- Save capture(s) under `protocol/captures/`

- [ ] **Step 1: Install USBPcap** (Wireshark already present). Reboot if prompted.

- [ ] **Step 2: Sanity-check pyusb can see the board.** With the board attached
  (mass-storage mode, 0424:2240), run a short script using
  `transport.find_device(transport.PID_MSC)` — note it will likely NOT be
  claimable in MSC mode (bound to usbstor). Record whether libusb enumerates it.

- [ ] **Step 3: Capture a USBDM read.** Start Wireshark/USBPcap on the board's
  hub. In USBDM/PLDU, read the device NVRAM (Save .dat). Stop capture, save to
  `protocol/captures/read.pcapng`. Identify:
  - the **detach trigger**: what request/command moves 0424:2240 → 0424:2DF0
    (DFU runtime DFU_DETACH on which interface, or a vendor/SCSI command)
  - the **DFU interface number** and whether GETSTATUS/poll loop is used
  - the **UPLOAD block sequence**: block size, number of blocks for 256 bytes

- [ ] **Step 4: Capture a USBDM write** of a known `.dat` (use a `build`-made
  image with a distinctive product string). Save `protocol/captures/write.pcapng`.
  Identify the **DNLOAD block sequence**, terminating zero-length block, and
  manifest/reset behavior. Cross-check the on-wire bytes equal our 256-byte image
  (confirm whether padded to 512).

- [ ] **Step 5: Record findings** in `protocol/USB2244-protocol.md` and
  `src/usb2244/constants.py` (DFU_INTERFACE, BLOCK_SIZE, detach method, on-wire
  image size).

- [ ] **Step 6: Commit**

```powershell
git add protocol/ src/usb2244/constants.py
git commit -m "docs: confirmed USB2244 DFU detach + nvstore framing from capture"
```

- [ ] **Step 7: Report** the detach method, block size, and image size so Plan D
  can be written.

---

## Next: Plan D (after Task 4)

With the framing confirmed, write Plan D: `programmer.py` (`enter_dfu`,
`read_nvram`→256 bytes, `write_nvram` with GETSTATUS polling + verify), CLI
wiring of `read`/`backup`/`write`/`verify`/`list` against the device with the
existing safety model (pre-write backup, post-write read-back verify, `--dry-run`),
and reconciliation of `imagefile.py` (256 vs on-wire size).

---

## Self-Review

- **Spec coverage:** DFU engine (Tasks 1–2) and device transport (Task 3) are the
  protocol-independent core of the in-system write path; both fully TDD with
  fakes. Hardware-specific framing is isolated to Task 4 discovery, feeding Plan D
  — no fabricated opcodes. Safety model (backup/verify/dry-run) is restated for
  Plan D.
- **Placeholder scan:** Tasks 1–3 contain complete code and exact commands. Task 4
  is explicitly exploratory with concrete deliverables, not vague TODOs.
- **Type consistency:** `ctrl_transfer(bmRequestType, bRequest, wValue, wIndex,
  data_or_length)` signature is identical across `Dfu`, the fakes, and
  `make_ctrl_transfer`. `REQTYPE_OUT=0x21`/`REQTYPE_IN=0xA1`, request codes, and
  state constants are used consistently. `find_device(pid, vid, finder)` and the
  `USB_VID/PID_MSC/PID_DFU` constants match between transport and its tests.
