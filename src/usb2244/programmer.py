"""Shared device programming logic for the CLI and GUI.

Writes a 512-byte EEPROM image, tolerates the post-write USB re-enumeration,
reads the config back, and verifies it byte-for-byte.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from . import config, scsi

ProgressCallback = Callable[[str], None]


@dataclass
class ProgramResult:
    written: bool
    verified: bool
    readback: bytes | None
    mismatch_offsets: list[int] = field(default_factory=list)


def _noop(_msg: str) -> None:
    pass


def readback_config(drive: int, serial: str, retries: int = 90,
                    delay: float = 0.5,
                    sleep: Callable[[float], None] = time.sleep) -> bytes | None:
    """Re-read the board after a write, tolerating re-enumeration.

    Retries the given index (re-discovering, in case it moved) until a drive
    reporting `serial` answers, or the default 45-second window expires.
    `sleep` is injectable.
    """
    for attempt in range(retries):
        candidates = [drive]
        try:
            candidates += [i for i, _ in scsi.find_usb2244_drives()]
        except Exception:
            pass
        for idx in dict.fromkeys(candidates):
            try:
                with scsi.ScsiDrive(idx) as d:
                    data = d.read_config()
            except Exception:
                continue
            if config.decode(data).serial_number == serial:
                return data
        if attempt < retries - 1:
            sleep(delay)
    return None


def program_image(drive: int, image: bytes,
                  progress: ProgressCallback = _noop) -> ProgramResult:
    """Write a 512-byte image, wait out re-enumeration, read back and verify."""
    expected = image[:config.CONFIG_SIZE]
    serial = config.decode(expected).serial_number
    progress("writing")
    with scsi.ScsiDrive(drive) as d:
        d.write_image(image)
    progress("re-enumerating")
    readback = readback_config(drive, serial)
    if readback is None:
        progress("unverified")
        return ProgramResult(written=True, verified=False, readback=None)
    if readback == expected:
        progress("verified")
        return ProgramResult(written=True, verified=True, readback=readback)
    offsets = [i for i in range(config.CONFIG_SIZE) if readback[i] != expected[i]]
    progress("mismatch")
    return ProgramResult(written=True, verified=False, readback=readback,
                         mismatch_offsets=offsets)
