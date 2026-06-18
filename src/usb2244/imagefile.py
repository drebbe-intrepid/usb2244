"""Read and write the raw 512-byte USB2244 EEPROM image (.bin)."""
from __future__ import annotations

from pathlib import Path

EEPROM_SIZE = 512
CONFIG_SLOT_SIZE = 256


def build_eeprom_image(config_bytes: bytes) -> bytes:
    """Build the 512-byte EEPROM image USBDM writes: the 256-byte config in both
    slots.

    The CF 54 04 write carries 512 bytes = two 256-byte config slots. USBDM's
    capture showed slot 1 holding the *previous* config; we duplicate the new
    config into both slots so the chip reads a valid image regardless of which
    slot it uses. See protocol/USB2244-protocol.md ("RESOLVED 2026-06-17").
    """
    if len(config_bytes) != CONFIG_SLOT_SIZE:
        raise ValueError(
            f"config slot must be {CONFIG_SLOT_SIZE} bytes, got {len(config_bytes)}"
        )
    return bytes(config_bytes) * 2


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
