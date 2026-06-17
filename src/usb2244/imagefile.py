"""Read and write the raw 512-byte USB2244 EEPROM image (.bin)."""
from __future__ import annotations

from pathlib import Path

EEPROM_SIZE = 512


def _check_length(data: bytes) -> None:
    if len(data) != EEPROM_SIZE:
        raise ValueError(
            f"EEPROM image must be exactly {EEPROM_SIZE} bytes, got {len(data)}"
        )


def write_image(path: str | Path, data: bytes) -> None:
    """Write a 512-byte image verbatim. Raises ValueError on wrong length."""
    _check_length(data)
    Path(path).write_bytes(bytes(data))


def read_image(path: str | Path) -> bytes:
    """Read a 512-byte image. Raises ValueError on wrong length."""
    data = Path(path).read_bytes()
    _check_length(data)
    return data
