"""Command-line surface for the USB2244 EEPROM programmer.

Protocol-dependent handlers raise NotImplementedError until Plan B wires
them to the transport/eeprom/config layers.
"""
from __future__ import annotations

import argparse
import sys

from . import __version__

COMMANDS = ["list", "backup", "dump", "read", "write", "set", "verify"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="usb2244",
        description="In-system EEPROM programmer for the Microchip USB2244.",
    )
    parser.add_argument("--version", action="version",
                        version=f"usb2244 {__version__}")
    parser.add_argument("--device", help="Target a specific board (selector "
                        "from `usb2244 list`).")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print commands without sending them.")

    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    for name in COMMANDS:
        sub.add_parser(name, help=f"{name} (see docs)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help(sys.stderr)
        return 2

    # Plan B replaces this dispatch with real handlers.
    print(f"error: command '{args.command}' is not implemented yet "
          "(pending Plan B / protocol discovery)", file=sys.stderr)
    return 3


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
