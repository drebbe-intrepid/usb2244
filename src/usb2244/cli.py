"""Command-line surface for the USB2244 EEPROM programmer.

File commands (build/dump/verify) use the config codec. Device commands
(list/read/backup/write) talk to the board over SCSI pass-through (scsi.py) and
need Administrator (raw PhysicalDrive access).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, config, imagefile
from .config import Config

FILE_COMMANDS = ["build", "dump", "verify"]
DEVICE_COMMANDS = ["list", "read", "backup", "write", "set"]
COMMANDS = DEVICE_COMMANDS + FILE_COMMANDS

_STR_FIELDS = ["serial_number", "manufacturer", "product",
               "inquiry_vendor", "inquiry_product"]
_INT_FIELDS = ["vid", "pid", "lang_id", "max_power", "bm_attributes"]


def _add_field_args(p) -> None:
    for f in _STR_FIELDS:
        p.add_argument(f"--{f.replace('_', '-')}", dest=f)
    for f in _INT_FIELDS:
        p.add_argument(f"--{f.replace('_', '-')}", dest=f, help="int (e.g. 0x0424)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="usb2244",
        description="In-system EEPROM programmer for the Microchip USB2244.",
    )
    parser.add_argument("--version", action="version",
                        version=f"usb2244 {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    sub.add_parser("list", help="List USB2244 boards (PhysicalDrive index)")

    p_read = sub.add_parser("read", help="Read & decode the board's config")
    p_read.add_argument("--drive", type=int, help="PhysicalDrive index")
    p_read.add_argument("-o", "--out", help="save raw 256-byte config to file")

    p_backup = sub.add_parser("backup", help="Save the board's 512-byte image")
    p_backup.add_argument("--drive", type=int, help="PhysicalDrive index")
    p_backup.add_argument("-o", "--out", required=True, help="output .bin path")

    p_write = sub.add_parser("write", help="Program the board (irreversible)")
    p_write.add_argument("--drive", type=int, help="PhysicalDrive index")
    p_write.add_argument("--from-image", help="raw 256/512-byte image to write")
    _add_field_args(p_write)
    p_write.add_argument("--increment-serial", action="store_true",
                         help="bump the serial number's trailing digits")
    p_write.add_argument("--yes", action="store_true",
                         help="actually write (otherwise preview only)")

    p_set = sub.add_parser(
        "set", help="Set config fields on the board (read-modify-write)")
    p_set.add_argument("--drive", type=int, help="PhysicalDrive index")
    _add_field_args(p_set)
    p_set.add_argument("--increment-serial", action="store_true",
                       help="bump the serial number's trailing digits "
                            "(for batch programming)")
    p_set.add_argument("--yes", action="store_true",
                       help="actually write (otherwise preview only)")

    p_build = sub.add_parser("build", help="Build a .dat config image")
    p_build.add_argument("-o", "--out", required=True, help="output .dat path")
    p_build.add_argument("--from", dest="from_json",
                         help="JSON file of config fields (base values)")
    _add_field_args(p_build)

    p_dump = sub.add_parser("dump", help="Decode and print a .dat config image")
    p_dump.add_argument("file", help=".dat image to decode")

    p_verify = sub.add_parser("verify", help="Check a .dat image signature")
    p_verify.add_argument("file", help=".dat image to verify")
    return parser


# -- config helpers ------------------------------------------------------
def _apply_fields(cfg: Config, args) -> Config:
    for f in _STR_FIELDS:
        v = getattr(args, f, None)
        if v is not None:
            setattr(cfg, f, v)
    for f in _INT_FIELDS:
        v = getattr(args, f, None)
        if v is not None:
            setattr(cfg, f, int(v, 0))
    return cfg


def _config_from_args(args) -> Config:
    base = {}
    if getattr(args, "from_json", None):
        base = json.loads(Path(args.from_json).read_text())
    return _apply_fields(Config(**base), args)


def _print_config(cfg: Config, sig_ok: bool) -> None:
    print(f"VID:  {cfg.vid:04X}    PID:  {cfg.pid:04X}")
    print(f"Serial:       {cfg.serial_number}")
    print(f"Manufacturer: {cfg.manufacturer}")
    print(f"Product:      {cfg.product}")
    print(f"bmAttributes: {cfg.bm_attributes:02X}  MaxPower: {cfg.max_power:02X}")
    print(f"Signature:    {'valid (ata2)' if sig_ok else 'INVALID'}")


# -- device command helpers ----------------------------------------------
def _resolve_drive(args):
    """Return a drive index, auto-detecting when --drive is omitted."""
    from . import scsi
    if getattr(args, "drive", None) is not None:
        return args.drive
    found = scsi.find_usb2244_drives()
    if not found:
        print("error: no USB2244 board found (run as Administrator?)",
              file=sys.stderr)
        return None
    if len(found) > 1:
        idxs = ", ".join(str(i) for i, _ in found)
        print(f"error: multiple boards found (drives {idxs}); use --drive",
              file=sys.stderr)
        return None
    return found[0][0]


# -- file commands -------------------------------------------------------
def _cmd_build(args) -> int:
    cfg = _config_from_args(args)
    Path(args.out).write_bytes(config.encode(cfg))
    print(f"wrote {args.out} ({config.CONFIG_SIZE} bytes)")
    return 0


def _cmd_dump(args) -> int:
    data = Path(args.file).read_bytes()
    if len(data) != config.CONFIG_SIZE:
        print(f"error: expected {config.CONFIG_SIZE} bytes, got {len(data)}",
              file=sys.stderr)
        return 1
    _print_config(config.decode(data), config.has_valid_signature(data))
    return 0


def _cmd_verify(args) -> int:
    data = Path(args.file).read_bytes()
    if len(data) != config.CONFIG_SIZE:
        print(f"error: expected {config.CONFIG_SIZE} bytes, got {len(data)}",
              file=sys.stderr)
        return 1
    if not config.has_valid_signature(data):
        print("error: missing/invalid ata2 signature", file=sys.stderr)
        return 1
    print("OK: valid 256-byte image with ata2 signature")
    return 0


# -- device commands -----------------------------------------------------
def _cmd_list(args) -> int:
    from . import scsi
    found = scsi.find_usb2244_drives()
    if not found:
        print("no USB2244 boards found (run as Administrator?)")
        return 0
    for idx, cfg in found:
        print(f"PhysicalDrive{idx}: {cfg.vid:04X}:{cfg.pid:04X} "
              f"{cfg.serial_number!r} {cfg.product!r}")
    return 0


def _cmd_read(args) -> int:
    from . import scsi
    drive = _resolve_drive(args)
    if drive is None:
        return 1
    with scsi.ScsiDrive(drive) as d:
        data = d.read_config()
    _print_config(config.decode(data), config.has_valid_signature(data))
    if args.out:
        Path(args.out).write_bytes(data)
        print(f"saved raw config -> {args.out} ({len(data)} bytes)")
    return 0


def _cmd_backup(args) -> int:
    from . import scsi
    drive = _resolve_drive(args)
    if drive is None:
        return 1
    with scsi.ScsiDrive(drive) as d:
        cfg_bytes = d.read_config()
    image = imagefile.build_eeprom_image(cfg_bytes)
    Path(args.out).write_bytes(image)
    print(f"saved 512-byte image -> {args.out}")
    return 0


def _image_to_write(args, current: bytes) -> bytes:
    """Resolve the 512-byte image to program from --from-image or field edits."""
    if getattr(args, "from_image", None):
        raw = Path(args.from_image).read_bytes()
        if len(raw) == imagefile.EEPROM_SIZE:
            return raw
        if len(raw) == config.CONFIG_SIZE:
            return imagefile.build_eeprom_image(raw)
        raise ValueError(
            f"--from-image must be {config.CONFIG_SIZE} or "
            f"{imagefile.EEPROM_SIZE} bytes, got {len(raw)}")
    # read-modify-write: edit the current config in place
    cfg = _apply_fields(config.decode(current), args)
    if getattr(args, "increment_serial", False):
        cfg.serial_number = config.increment_serial(cfg.serial_number)
    return imagefile.build_eeprom_image(config.encode(cfg))


def _readback_config(drive: int, serial: str, retries: int = 20,
                     delay: float = 0.5) -> bytes | None:
    """Re-read the board after a write, tolerating the re-enumeration window.

    Retries the given drive index (and re-discovers, in case the index moved)
    until a drive reporting `serial` answers, or attempts run out.
    """
    import time

    from . import scsi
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
            time.sleep(delay)
    return None


def _program_and_verify(args, verb: str) -> int:
    """Shared core for `write`/`set`: read-modify-write, then verify read-back."""
    from . import scsi
    drive = _resolve_drive(args)
    if drive is None:
        return 1
    with scsi.ScsiDrive(drive) as d:
        current = d.read_config()
        image = _image_to_write(args, current)
        expected = image[:config.CONFIG_SIZE]
        new_cfg = config.decode(expected)
        print(f"target: PhysicalDrive{drive}")
        print(f"config to {verb}:")
        _print_config(new_cfg, config.has_valid_signature(expected))
        if not args.yes:
            print("\npreview only — re-run with --yes to program (IRREVERSIBLE).")
            return 0
        d.write_image(image)
        print("\nwrite sent (CF 54 04, 512 bytes). Board re-enumerating...")

    readback = _readback_config(drive, new_cfg.serial_number)
    if readback is None:
        print("WARNING: write sent but board could not be re-read to verify.",
              file=sys.stderr)
        return 1
    if readback == expected:
        print("VERIFIED: read-back matches the programmed config.")
        return 0
    diffs = [f"0x{i:02x}" for i in range(config.CONFIG_SIZE)
             if readback[i] != expected[i]]
    print(f"ERROR: read-back MISMATCH at {len(diffs)} byte(s): "
          f"{', '.join(diffs[:12])}{' ...' if len(diffs) > 12 else ''}",
          file=sys.stderr)
    return 1


def _cmd_write(args) -> int:
    return _program_and_verify(args, "program")


def _cmd_set(args) -> int:
    return _program_and_verify(args, "set")


_HANDLERS = {
    "build": _cmd_build, "dump": _cmd_dump, "verify": _cmd_verify,
    "list": _cmd_list, "read": _cmd_read, "backup": _cmd_backup,
    "write": _cmd_write, "set": _cmd_set,
}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help(sys.stderr)
        return 2
    handler = _HANDLERS.get(args.command)
    if handler is not None:
        return handler(args)
    print(f"error: command '{args.command}' is not implemented yet",
          file=sys.stderr)
    return 3


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
