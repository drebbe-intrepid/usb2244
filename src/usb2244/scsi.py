"""Windows SCSI pass-through transport for the USB2244 vendor NVRAM commands.

The board's config EEPROM is reached through its mass-storage PhysicalDrive via
IOCTL_SCSI_PASS_THROUGH_DIRECT and the vendor opcode 0xCF 0x54:

    read  : CF 54 03 <offset> <count>   -> 1 framing byte + <count> data bytes
            (paged; USBDM reads 64 bytes/page, so 256 bytes = 4 pages)
    write : CF 54 04 00 00 00 00         -> 512-byte DATA OUT (config x2)

All framing was reverse-engineered + confirmed on the wire; see
protocol/USB2244-protocol.md ("RESOLVED 2026-06-17").
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from . import config as _config
from . import imagefile as _imagefile

IOCTL_SCSI_PASS_THROUGH_DIRECT = 0x4D014
SENSE_LEN = 32
SCSI_DATA_OUT = 0   # host -> device (write)
SCSI_DATA_IN = 1    # device -> host (read)

READ_PAGE = 0x40    # bytes per CF 54 03 read page
VENDOR = 0xCF
SUB = 0x54
OP_READ = 0x03
OP_WRITE = 0x04


IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400
BUS_TYPE_USB = 0x07


class ScsiError(Exception):
    """A SCSI pass-through call failed (DeviceIoControl or non-zero status)."""


class SCSI_PASS_THROUGH_DIRECT(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.USHORT), ("ScsiStatus", ctypes.c_ubyte),
        ("PathId", ctypes.c_ubyte), ("TargetId", ctypes.c_ubyte),
        ("Lun", ctypes.c_ubyte), ("CdbLength", ctypes.c_ubyte),
        ("SenseInfoLength", ctypes.c_ubyte), ("DataIn", ctypes.c_ubyte),
        ("DataTransferLength", wintypes.ULONG), ("TimeOutValue", wintypes.ULONG),
        ("DataBuffer", ctypes.c_void_p), ("SenseInfoOffset", wintypes.ULONG),
        ("Cdb", ctypes.c_ubyte * 16),
    ]


def read_config_cdb(offset: int, count: int = READ_PAGE) -> bytes:
    """CDB for a CF 54 03 read page."""
    return bytes([VENDOR, SUB, OP_READ, offset & 0xFF, count & 0xFF]) + b"\x00" * 11


def write_cdb() -> bytes:
    """CDB for the CF 54 04 512-byte image write."""
    return bytes([VENDOR, SUB, OP_WRITE, 0, 0, 0]) + b"\x00" * 10


def _kernel32():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                wintypes.HANDLE]
    k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                    ctypes.c_void_p, wintypes.DWORD,
                                    ctypes.c_void_p, wintypes.DWORD,
                                    ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    return k32


class ScsiDrive:
    """A PhysicalDrive handle that speaks the USB2244 vendor NVRAM protocol.

    `ioctl` is injectable for testing: a callable
    (cdb, data_in, data) -> (scsi_status, returned_bytes). The default talks to
    the real Windows disk.
    """

    def __init__(self, index: int, ioctl=None):
        self.index = index
        self.path = rf"\\.\PhysicalDrive{index}"
        self._k32 = None
        self._handle = None
        self._real = ioctl is None
        self._ioctl = ioctl or self._real_ioctl

    # -- lifecycle --------------------------------------------------------
    def open(self) -> "ScsiDrive":
        if self._real:
            self._k32 = _kernel32()
            h = self._k32.CreateFileW(self.path, 0xC0000000, 3, None, 3, 0, None)
            invalid = wintypes.HANDLE(-1).value
            if h == invalid or not h:
                err = ctypes.get_last_error()
                raise ScsiError(f"cannot open {self.path}: WinError {err}"
                                + (" (in use — close USBDM?)" if err == 5 else ""))
            self._handle = h
        return self

    def close(self) -> None:
        if self._handle is not None and self._k32 is not None:
            self._k32.CloseHandle(self._handle)
        self._handle = None

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()

    # -- real IOCTL -------------------------------------------------------
    def _real_ioctl(self, cdb: bytes, data_in: int, data: bytes):
        buf = ctypes.create_string_buffer(
            ctypes.sizeof(SCSI_PASS_THROUGH_DIRECT) + SENSE_LEN)
        s = ctypes.cast(buf, ctypes.POINTER(SCSI_PASS_THROUGH_DIRECT)).contents
        databuf = ctypes.create_string_buffer(bytes(data), max(len(data), 1))
        s.Length = ctypes.sizeof(SCSI_PASS_THROUGH_DIRECT)
        s.CdbLength = 16
        s.SenseInfoLength = SENSE_LEN
        s.DataIn = data_in
        s.DataTransferLength = len(data)
        s.TimeOutValue = 10
        s.DataBuffer = ctypes.cast(databuf, ctypes.c_void_p)
        s.SenseInfoOffset = ctypes.sizeof(SCSI_PASS_THROUGH_DIRECT)
        for i, b in enumerate(cdb):
            s.Cdb[i] = b
        ret = wintypes.DWORD(0)
        ok = self._k32.DeviceIoControl(
            self._handle, IOCTL_SCSI_PASS_THROUGH_DIRECT,
            buf, len(buf), buf, len(buf), ctypes.byref(ret), None)
        if not ok:
            raise ScsiError(f"DeviceIoControl failed: WinError "
                            f"{ctypes.get_last_error()}")
        return s.ScsiStatus, databuf.raw[:len(data)]

    # -- high-level NVRAM ops --------------------------------------------
    def read_page(self, offset: int, count: int = READ_PAGE) -> bytes:
        """Read one page; return `count` data bytes (drops the framing byte)."""
        status, data = self._ioctl(read_config_cdb(offset, count), SCSI_DATA_IN,
                                   b"\x00" * (count + 1))
        if status != 0:
            raise ScsiError(f"read page @0x{offset:02x} ScsiStatus={status}")
        return data[1:1 + count]

    def read_config(self) -> bytes:
        """Read the full 256-byte config via 4 pages."""
        out = bytearray()
        for off in range(0, _config.CONFIG_SIZE, READ_PAGE):
            out += self.read_page(off, READ_PAGE)
        return bytes(out[:_config.CONFIG_SIZE])

    def write_image(self, image: bytes) -> None:
        """Write the 512-byte EEPROM image (CF 54 04). Irreversible."""
        if len(image) != _imagefile.EEPROM_SIZE:
            raise ValueError(
                f"image must be {_imagefile.EEPROM_SIZE} bytes, got {len(image)}")
        status, _ = self._ioctl(write_cdb(), SCSI_DATA_OUT, bytes(image))
        if status != 0:
            raise ScsiError(f"write ScsiStatus={status}")


def query_storage(index: int):
    r"""Return (bus_type, vendor, product, serial) for \\.\PhysicalDrive<index>,
    or None if it can't be opened/queried."""
    k32 = _kernel32()
    h = k32.CreateFileW(rf"\\.\PhysicalDrive{index}", 0, 3, None, 3, 0, None)
    if h == wintypes.HANDLE(-1).value or not h:
        return None
    try:
        query = (ctypes.c_ubyte * 12)()        # PropertyId=0, QueryType=0
        out = ctypes.create_string_buffer(1024)
        ret = wintypes.DWORD(0)
        ok = k32.DeviceIoControl(h, IOCTL_STORAGE_QUERY_PROPERTY,
                                 query, ctypes.sizeof(query),
                                 out, ctypes.sizeof(out), ctypes.byref(ret), None)
        if not ok:
            return None
        raw = out.raw
        bus = raw[28]                          # BusType offset in descriptor
        def _str_at(off_pos):
            off = int.from_bytes(raw[off_pos:off_pos + 4], "little")
            if not off:
                return ""
            end = raw.find(b"\x00", off)
            return raw[off:end].decode("latin1").strip()
        vendor = _str_at(8)                     # VendorIdOffset
        product = _str_at(12)                   # ProductIdOffset
        serial = _str_at(20)                    # SerialNumberOffset
        return bus, vendor, product, serial
    finally:
        k32.CloseHandle(h)


def find_usb2244_drives(max_index: int = 16):
    """Probe USB PhysicalDrives and return [(index, Config)] for those carrying a
    valid 'ata2' config image. Non-USB drives are skipped (never poked)."""
    found = []
    for i in range(max_index):
        info = query_storage(i)
        if not info or info[0] != BUS_TYPE_USB:
            continue
        try:
            with ScsiDrive(i) as d:
                data = d.read_config()
        except (ScsiError, OSError):
            continue
        if _config.has_valid_signature(data):
            found.append((i, _config.decode(data)))
    return found


def is_admin() -> bool:
    """True if this process has Administrator rights.

    Detecting/reading boards needs raw PhysicalDrive access, which requires
    elevation; callers use this to explain an empty scan. Returns False if the
    check is unavailable (non-Windows or restricted).
    """
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# -- drive eject / re-enumerate ------------------------------------------
class EjectError(Exception):
    pass


# SetupAPI / CfgMgr32 constants
_DIGCF_PRESENT = 0x02
_DIGCF_DEVICEINTERFACE = 0x10
_IOCTL_STORAGE_GET_DEVICE_NUMBER = 0x002D1080
_CR_SUCCESS = 0


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


class _SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("InterfaceClassGuid", _GUID),
                ("Flags", wintypes.DWORD), ("Reserved", ctypes.POINTER(wintypes.ULONG))]


class _SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("ClassGuid", _GUID),
                ("DevInst", wintypes.DWORD), ("Reserved", ctypes.POINTER(wintypes.ULONG))]


class _STORAGE_DEVICE_NUMBER(ctypes.Structure):
    _fields_ = [("DeviceType", wintypes.DWORD), ("DeviceNumber", wintypes.DWORD),
                ("PartitionNumber", wintypes.DWORD)]


# GUID_DEVINTERFACE_DISK {53f56307-b6bf-11d0-94f2-00a0c91efb8b}
_GUID_DEVINTERFACE_DISK = _GUID(
    0x53f56307, 0xb6bf, 0x11d0,
    (ctypes.c_ubyte * 8)(0x94, 0xf2, 0x00, 0xa0, 0xc9, 0x1e, 0xfb, 0x8b))


class _RealEjectBackend:
    """Maps a PhysicalDrive index to its device instance and requests eject."""

    def devinst_for_drive(self, index: int) -> int:
        setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
        cfgmgr = ctypes.WinDLL("cfgmgr32", use_last_error=True)
        k32 = _kernel32()

        h_devinfo = setupapi.SetupDiGetClassDevsW(
            ctypes.byref(_GUID_DEVINTERFACE_DISK), None, None,
            _DIGCF_PRESENT | _DIGCF_DEVICEINTERFACE)
        if h_devinfo == wintypes.HANDLE(-1).value:
            raise EjectError("SetupDiGetClassDevsW failed")
        try:
            i = 0
            while True:
                iface = _SP_DEVICE_INTERFACE_DATA()
                iface.cbSize = ctypes.sizeof(iface)
                if not setupapi.SetupDiEnumDeviceInterfaces(
                        h_devinfo, None, ctypes.byref(_GUID_DEVINTERFACE_DISK),
                        i, ctypes.byref(iface)):
                    break
                i += 1
                # interface detail (we only need the path string)
                req = wintypes.DWORD(0)
                setupapi.SetupDiGetDeviceInterfaceDetailW(
                    h_devinfo, ctypes.byref(iface), None, 0,
                    ctypes.byref(req), None)
                if not req.value:
                    continue
                buf = ctypes.create_string_buffer(req.value)
                # cbSize of detail header is 8 on 64-bit, 6 on 32-bit
                ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0] = (
                    8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6)
                devinfo = _SP_DEVINFO_DATA()
                devinfo.cbSize = ctypes.sizeof(devinfo)
                if not setupapi.SetupDiGetDeviceInterfaceDetailW(
                        h_devinfo, ctypes.byref(iface), buf, req,
                        ctypes.byref(req), ctypes.byref(devinfo)):
                    continue
                path = ctypes.wstring_at(ctypes.addressof(buf) + ctypes.sizeof(wintypes.DWORD))
                if self._drive_number(k32, path) != index:
                    continue
                # walk up to the parent (the USB device) and eject it
                parent = wintypes.DWORD(0)
                if cfgmgr.CM_Get_Parent(ctypes.byref(parent), devinfo.DevInst, 0) != _CR_SUCCESS:
                    return devinfo.DevInst
                return parent.value
            raise EjectError(f"no disk device matched PhysicalDrive{index}")
        finally:
            setupapi.SetupDiDestroyDeviceInfoList(h_devinfo)

    @staticmethod
    def _drive_number(k32, path: str) -> int:
        h = k32.CreateFileW(path, 0, 3, None, 3, 0, None)
        if h == wintypes.HANDLE(-1).value or not h:
            return -1
        try:
            sdn = _STORAGE_DEVICE_NUMBER()
            ret = wintypes.DWORD(0)
            ok = k32.DeviceIoControl(
                h, _IOCTL_STORAGE_GET_DEVICE_NUMBER, None, 0,
                ctypes.byref(sdn), ctypes.sizeof(sdn), ctypes.byref(ret), None)
            return sdn.DeviceNumber if ok else -1
        finally:
            k32.CloseHandle(h)

    def request_eject(self, devinst: int) -> None:
        cfgmgr = ctypes.WinDLL("cfgmgr32", use_last_error=True)
        veto = ctypes.create_unicode_buffer(256)
        veto_type = wintypes.DWORD(0)
        rc = cfgmgr.CM_Request_Device_EjectW(
            devinst, ctypes.byref(veto_type), veto, 256, 0)
        if rc != _CR_SUCCESS:
            raise EjectError(
                f"CM_Request_Device_Eject failed (CR={rc}, veto={veto.value!r})")


def eject_drive(index: int, backend=None) -> None:
    r"""Eject/re-enumerate the USB board behind \\.\PhysicalDrive<index>.

    `backend` is injectable for tests; the default talks to Windows
    SetupAPI/CfgMgr32.
    """
    if backend is None:
        backend = _RealEjectBackend()
    devinst = backend.devinst_for_drive(index)
    backend.request_eject(devinst)
