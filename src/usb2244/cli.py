"""Command-line surface for the USB2244 EEPROM programmer.

File-based commands (build/dump/verify) are implemented via the config codec.
Device commands (list/backup/read/write/set) remain stubs until Plan C wires
the DFU/WinUSB transport.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, config
from .config import Config

DEVICE_COMMANDS = ["list", "backup", "read", "write", "set"]
FILE_COMMANDS = ["build", "dump", "verify"]
COMMANDS = DEVICE_COMMANDS + FILE_COMMANDS

_STR_FIELDS = ["serial_number", "manufacturer", "product",
               "inquiry_vendor", "inquiry_product"]
_INT_FIELDS = ["vid", "pid", "lang_id", "max_power", "bm_attributes"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="usb2244",
        description="In-system EEPROM programmer for the Microchip USB2244.",
    )
    parser.add_argument("--version", action="version",
                        version=f"usb2244 {__version__}")
    parser.add_argument("--device", help="Target a specific board.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print commands without sending them.")

    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    for name in DEVICE_COMMANDS:
        sub.add_parser(name, help=f"{name} (device; not yet implemented)")

    p_build = sub.add_parser("build", help="Build a .dat config image")
    p_build.add_argument("-o", "--out", required=True, help="output .dat path")
    p_build.add_argument("--from", dest="from_json",
                         help="JSON file of config fields (base values)")
    for f in _STR_FIELDS:
        p_build.add_argument(f"--{f.replace('_', '-')}", dest=f)
    for f in _INT_FIELDS:
        p_build.add_argument(f"--{f.replace('_', '-')}", dest=f,
                             help="int (e.g. 0x0424)")

    p_dump = sub.add_parser("dump", help="Decode and print a .dat config image")
    p_dump.add_argument("file", help=".dat image to decode")

    p_verify = sub.add_parser("verify", help="Check a .dat image signature")
    p_verify.add_argument("file", help=".dat image to verify")
    return parser


def _config_from_args(args) -> Config:
    base = {}
    if args.from_json:
        base = json.loads(Path(args.from_json).read_text())
    cfg = Config(**base)
    for f in _STR_FIELDS:
        v = getattr(args, f, None)
        if v is not None:
            setattr(cfg, f, v)
    for f in _INT_FIELDS:
        v = getattr(args, f, None)
        if v is not None:
            setattr(cfg, f, int(v, 0))
    return cfg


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
    cfg = config.decode(data)
    sig_ok = config.has_valid_signature(data)
    print(f"VID:  {cfg.vid:04X}")
    print(f"PID:  {cfg.pid:04X}")
    print(f"Serial:       {cfg.serial_number}")
    print(f"Manufacturer: {cfg.manufacturer}")
    print(f"Product:      {cfg.product}")
    print(f"bmAttributes: {cfg.bm_attributes:02X}  MaxPower: {cfg.max_power:02X}")
    print(f"Signature:    {'valid (ATA2)' if sig_ok else 'INVALID'}")
    return 0


def _cmd_verify(args) -> int:
    data = Path(args.file).read_bytes()
    if len(data) != config.CONFIG_SIZE:
        print(f"error: expected {config.CONFIG_SIZE} bytes, got {len(data)}",
              file=sys.stderr)
        return 1
    if not config.has_valid_signature(data):
        print("error: missing/invalid ATA2 signature", file=sys.stderr)
        return 1
    print("OK: valid 256-byte image with ATA2 signature")
    return 0


_HANDLERS = {"build": _cmd_build, "dump": _cmd_dump, "verify": _cmd_verify}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help(sys.stderr)
        return 2

    handler = _HANDLERS.get(args.command)
    if handler is not None:
        return handler(args)

    print(f"error: command '{args.command}' is not implemented yet "
          "(pending Plan C / device transport)", file=sys.stderr)
    return 3


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
