# USB2244 EEPROM Programmer — Implementation Plan A (Discovery + Scaffold)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stand up the Python project, build and fully test the protocol-independent pieces (512-byte image file I/O, CLI skeleton), and run Stage 1 discovery to produce the USB2244 EEPROM protocol spec + a golden image that unblocks Plan B.

**Architecture:** Python package `usb2244` with layered modules (`transport`, `eeprom`, `config`, `devices`, `cli`). Plan A implements only the protocol-independent layers plus a discovery deliverable. The protocol-dependent layers are built in Plan B (written after discovery) against golden data captured here.

**Tech Stack:** Python 3.11+, `pytest`, `argparse`. Windows host (PowerShell). Discovery tools: ILSpy/dnSpy (.NET decompiler), Wireshark + USBPcap.

---

## File Structure

- `pyproject.toml` — package metadata + `usb2244` console-script entry point
- `src/usb2244/__init__.py` — package, `__version__`
- `src/usb2244/imagefile.py` — read/write/validate the raw 512-byte EEPROM image (`.bin`)
- `src/usb2244/cli.py` — argparse command surface; stubs dispatch to handlers (real handlers land in Plan B)
- `tests/test_version.py` — package import + version
- `tests/test_imagefile.py` — image I/O behavior
- `tests/test_cli.py` — CLI parsing/dispatch
- `protocol/USB2244-protocol.md` — **discovery output**: access mechanism, opcodes, EEPROM byte-map, USBDM file format
- `src/usb2244/constants.py` — **discovery output**: discovered constants (VID/PID, CDB opcodes, offsets)
- `tests/fixtures/golden_*.bin` — **discovery output**: real EEPROM images captured from USBDM
- `.gitignore` — ignore `.venv/`, `__pycache__/`, `*.egg-info/`

Plan A creates the first four code files + tests. Discovery (Task 4) creates the `protocol/`, `constants.py`, and `fixtures/` deliverables that Plan B consumes.

---

## Task 1: Project scaffold

**Files:**
- Create: `pyproject.toml`
- Create: `src/usb2244/__init__.py`
- Create: `.gitignore`
- Test: `tests/test_version.py`

- [ ] **Step 1: Create the virtual environment**

Run (PowerShell, repo root):
```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip pytest
```
Expected: venv activates; `pytest` installs without error.

- [ ] **Step 2: Write `.gitignore`**

Create `.gitignore`:
```
.venv/
__pycache__/
*.egg-info/
*.pyc
.pytest_cache/
```

- [ ] **Step 3: Write the failing test**

Create `tests/test_version.py`:
```python
import usb2244


def test_version_is_a_string():
    assert isinstance(usb2244.__version__, str)
    assert usb2244.__version__ != ""
```

- [ ] **Step 4: Run test to verify it fails**

Run: `python -m pytest tests/test_version.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'usb2244'`

- [ ] **Step 5: Create the package and packaging metadata**

Create `src/usb2244/__init__.py`:
```python
__version__ = "0.1.0"
```

Create `pyproject.toml`:
```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "usb2244"
version = "0.1.0"
description = "In-system EEPROM programmer for the Microchip USB2244 card reader controller"
requires-python = ">=3.11"
dependencies = []

[project.optional-dependencies]
dev = ["pytest>=8"]

[project.scripts]
usb2244 = "usb2244.cli:main"

[tool.setuptools.packages.find]
where = ["src"]
```

- [ ] **Step 6: Install the package in editable mode**

Run: `python -m pip install -e .`
Expected: installs `usb2244` editable. (The `usb2244` console script will error until Task 3 creates `cli.py`; that's fine — we don't run it yet.)

- [ ] **Step 7: Run test to verify it passes**

Run: `python -m pytest tests/test_version.py -v`
Expected: PASS

- [ ] **Step 8: Commit**

```powershell
git add pyproject.toml src/usb2244/__init__.py .gitignore tests/test_version.py
git commit -m "chore: scaffold usb2244 python package"
```

---

## Task 2: 512-byte EEPROM image file I/O

The smallest fully-specified, protocol-independent unit: load and save the raw 512-byte image and reject wrong-sized data. No device access.

**Files:**
- Create: `src/usb2244/imagefile.py`
- Test: `tests/test_imagefile.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_imagefile.py`:
```python
import pytest

from usb2244 import imagefile


def test_eeprom_size_is_512():
    assert imagefile.EEPROM_SIZE == 512


def test_write_then_read_roundtrips(tmp_path):
    data = bytes(range(256)) + bytes(range(256))  # 512 bytes
    path = tmp_path / "img.bin"
    imagefile.write_image(path, data)
    assert imagefile.read_image(path) == data


def test_write_rejects_wrong_length(tmp_path):
    with pytest.raises(ValueError, match="512"):
        imagefile.write_image(tmp_path / "bad.bin", b"\x00" * 511)


def test_read_rejects_wrong_length(tmp_path):
    path = tmp_path / "short.bin"
    path.write_bytes(b"\x00" * 100)
    with pytest.raises(ValueError, match="512"):
        imagefile.read_image(path)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_imagefile.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'usb2244.imagefile'`

- [ ] **Step 3: Write the implementation**

Create `src/usb2244/imagefile.py`:
```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_imagefile.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```powershell
git add src/usb2244/imagefile.py tests/test_imagefile.py
git commit -m "feat: 512-byte EEPROM image file I/O"
```

---

## Task 3: CLI skeleton

A real, runnable command surface with stub handlers. Handlers that need the device/protocol raise `NotImplementedError` (wired up in Plan B); `--version` works now. This locks the command names and global flags from the spec.

**Files:**
- Create: `src/usb2244/cli.py`
- Test: `tests/test_cli.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_cli.py`:
```python
import pytest

from usb2244 import cli, __version__


def test_version_flag_prints_version(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_known_subcommands_are_registered():
    parser = cli.build_parser()
    # argparse stores subcommand names as the choices of the 'command' dest
    subparsers_action = next(
        a for a in parser._actions if a.dest == "command"
    )
    assert set(subparsers_action.choices) == {
        "list", "backup", "dump", "read", "write", "set", "verify",
    }


def test_stub_command_reports_not_implemented(capsys):
    code = cli.main(["dump"])
    assert code == 3
    assert "not implemented" in capsys.readouterr().err.lower()


def test_no_command_prints_help_and_errors(capsys):
    code = cli.main([])
    assert code == 2
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_cli.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'usb2244.cli'`

- [ ] **Step 3: Write the implementation**

Create `src/usb2244/cli.py`:
```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_cli.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Verify the installed console script runs**

Run: `usb2244 --version`
Expected: prints `usb2244 0.1.0`

- [ ] **Step 6: Commit**

```powershell
git add src/usb2244/cli.py tests/test_cli.py
git commit -m "feat: CLI skeleton with command surface and global flags"
```

---

## Task 4: Stage 1 protocol discovery (exploratory — no TDD)

This task is investigation, not test-driven code. Its deliverables are documents + fixtures that Plan B is written against. Work through the checklist and record findings in `protocol/USB2244-protocol.md`. Stop and report once the deliverables exist.

**Files (deliverables):**
- Create: `protocol/USB2244-protocol.md`
- Create: `src/usb2244/constants.py`
- Create: `tests/fixtures/golden_default.bin` (and any other captured images)

- [ ] **Step 1: Get USBDM running**

  - Enable .NET 3.5 (elevated): `Enable-WindowsOptionalFeature -Online -FeatureName NetFx3 -All`
  - Download the *USB224x/USB225x Card Reader* software release package from Microchip (contains the USBDM tool set) and install USBDM.
  - Plug in the board; confirm USBDM detects it. Record the board's USB **VID/PID** (Device Manager → details → Hardware Ids, or `Get-PnpDevice`).

- [ ] **Step 2: Decompile the USBDM assemblies**

  - Open USBDM's `.exe`/`.dll` files in ILSpy or dnSpy.
  - Locate the EEPROM read and write paths. Identify:
    - **Access mechanism:** `DeviceIoControl` + `IOCTL_SCSI_PASS_THROUGH(_DIRECT)` (SCSI CDB) vs USB control transfers vs other.
    - The exact **CDB bytes / opcodes** (or control-transfer `bmRequestType`/`bRequest`/`wValue`/`wIndex`) for read and write, including how the 512 bytes are paged/addressed.
    - Any **read-back/verify** or **busy-poll** logic.
    - How USBDM **selects the device** (PID match, drive enumeration).
  - Record findings in `protocol/USB2244-protocol.md`.

- [ ] **Step 3: Confirm with one live USB capture**

  - Start Wireshark on the USBPcap interface for the board's hub.
  - In USBDM: read the EEPROM, then write a known change, then read again.
  - In the capture, find the matching SCSI/URB transactions and confirm they match the decompiled opcodes/framing. Note any discrepancies in the protocol doc.

- [ ] **Step 4: Capture golden images**

  - Use USBDM to read the current EEPROM and save it; also export/save a known-good configured image.
  - Save the raw 512-byte image(s) as `tests/fixtures/golden_default.bin` (and additional named fixtures for any distinct configs). These are the truth set for Plan B's codec tests.

- [ ] **Step 5: Decode the EEPROM byte-map**

  - Using the decompiled codec + golden images, document in `protocol/USB2244-protocol.md` the offset/length/encoding of: signature/marker, VID, PID, bcdDevice, max power, attributes/feature flags, serial number, and the manufacturer/product/serial string descriptors (UTF-16LE).
  - Note USBDM's config-file format (for optional import in Plan B).

- [ ] **Step 6: Record discovered constants**

  Create `src/usb2244/constants.py` capturing the confirmed values, e.g.:
```python
"""Discovered USB2244 constants (from Stage 1 discovery — see
protocol/USB2244-protocol.md). Values below are FILLED FROM DISCOVERY."""

USB_VID = 0x0424          # confirmed VID
USB_PID = 0x0000          # <-- fill from board
EEPROM_SIZE = 512

# Access mechanism + command framing recorded here once known
# (e.g. SCSI CDB opcodes, page size, addressing). Plan B builds against these.
```

- [ ] **Step 7: Commit the discovery deliverables**

```powershell
git add protocol/USB2244-protocol.md src/usb2244/constants.py tests/fixtures/
git commit -m "docs: USB2244 EEPROM protocol spec + golden images from discovery"
```

- [ ] **Step 8: Report and hand off**

  Summarize: access mechanism, command framing, EEPROM map status, fixtures captured. This unblocks writing Plan B.

---

## Next: Plan B (after discovery)

Once Task 4 deliverables exist, write Plan B covering (all TDD against the golden images + a mock transport):
- `devices.py` — enumerate/match USB2244 boards, map to `\\.\PhysicalDriveN`
- `transport.py` — real backend (SPTI `IOCTL_SCSI_PASS_THROUGH_DIRECT` or control transfer) behind the `send_cdb` interface, plus a fake backend for tests
- `eeprom.py` — read/write/verify 512 bytes over transport (paging, busy-wait, retries)
- `config.py` — byte-map codec (image ↔ struct) with single-table offsets, checksum/signature
- `cli.py` — replace stubs with real `list/backup/dump/read/write/set/verify`, auto-verify + pre-write backup + `--dry-run`

---

## Self-Review

- **Spec coverage (Plan A scope):** scaffold ✓ (Task 1); image `.bin` I/O ✓ (Task 2); CLI command surface + `--device`/`--dry-run` from spec ✓ (Task 3); Stage 1 discovery (decompile + capture + protocol doc + golden images) ✓ (Task 4). Protocol-dependent layers (transport/eeprom/config/devices, safety auto-verify/backup) are explicitly deferred to Plan B with a listed task each — no spec requirement is dropped, only sequenced.
- **Placeholder scan:** the only intentional fill-in is `USB_PID` / command-framing in `constants.py`, which is *data produced by* Task 4, not a vague instruction — marked clearly. No "TBD/handle edge cases" in buildable tasks.
- **Type consistency:** `EEPROM_SIZE` defined in `imagefile.py` (Task 2) and re-stated in `constants.py` (Task 4) with the same value 512; `COMMANDS` list in `cli.py` matches the spec's seven commands and the `test_known_subcommands_are_registered` assertion set. `main()` return codes (0 version, 2 no-command, 3 not-implemented) match the CLI tests.
