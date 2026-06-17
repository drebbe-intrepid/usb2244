# USB2244 Config Codec (Plan B) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a pure-software codec that encodes USB2244 configuration fields into the 256-byte EEPROM image (and decodes them back), and wire the CLI to build/dump/verify `.dat` files — no hardware required.

**Architecture:** A single `config.py` module owns the datasheet byte-map (offsets, field widths, defaults, `ATA2` signature) and exposes a `Config` dataclass plus `encode()`/`decode()`/`has_valid_signature()`. The CLI calls it to generate and inspect image files. Device I/O (DFU/WinUSB write) is out of scope here — that is Plan C.

**Tech Stack:** Python 3.11+, stdlib only (`dataclasses`, `argparse`, `json`), `pytest`.

**Reference:** `protocol/USB2244-eeprom-map.md` (authoritative field table, derived from datasheet `datasheet/USB2244-DS00001979A.pdf` §7.2). All offsets/defaults below come from it.

---

## File Structure

- `src/usb2244/config.py` — the codec: constants, field offsets, helpers, `Config`, `encode`, `decode`, `has_valid_signature`. One clear responsibility: image ↔ struct.
- `src/usb2244/cli.py` — extend existing skeleton: real `build`, `dump`, `verify` (file-based); keep device commands (`list`/`backup`/`read`/`write`/`set`) as stubs.
- `tests/test_config_fields.py` — helper-level tests (Task 1)
- `tests/test_config_encode.py` — encode tests (Task 2)
- `tests/test_config_decode.py` — decode + round-trip tests (Task 3)
- `tests/test_cli_files.py` — CLI build/dump/verify tests (Task 4)

**Note on image size:** the *configuration* image is **256 bytes** (`config.CONFIG_SIZE`). The existing `imagefile.py` (`EEPROM_SIZE = 512`) is for a raw device image whose on-wire size is still unconfirmed; Plan B does **not** use `imagefile.py` and does not change it. Reconciliation is deferred to Plan C.

---

## Task 1: Codec constants + field helpers

**Files:**
- Create: `src/usb2244/config.py`
- Test: `tests/test_config_fields.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_config_fields.py`:
```python
import pytest

from usb2244 import config


def test_constants():
    assert config.CONFIG_SIZE == 256
    assert config.SIGNATURE == b"ATA2"
    assert config.SIGNATURE_OFFSET == 0xFC
    assert config.STRING_DESC_TYPE == 0x03


def test_string_descriptor_length():
    # bLength = 2 header bytes + 2 bytes per UTF-16 char
    assert config.string_descriptor_length("") == 2
    assert config.string_descriptor_length("Generic") == 16      # 0x10
    assert config.string_descriptor_length("000000225001") == 26  # 0x1A


def test_encode_utf16_field_pads_to_width():
    out = config.encode_utf16_field("AB", 8)
    assert out == b"A\x00B\x00\x00\x00\x00\x00"
    assert len(out) == 8


def test_encode_utf16_field_rejects_too_long():
    with pytest.raises(ValueError, match="too long"):
        config.encode_utf16_field("ABCDE", 8)  # 5 chars -> 10 bytes > 8


def test_decode_utf16_field_uses_length_byte():
    field = b"A\x00B\x00\x00\x00\x00\x00"
    # length byte 6 -> 4 text bytes -> "AB"
    assert config.decode_utf16_field(field, 6) == "AB"


def test_encode_ascii_field_pads_and_rejects():
    assert config.encode_ascii_field("MS", 7) == b"MS\x00\x00\x00\x00\x00"
    with pytest.raises(ValueError, match="too long"):
        config.encode_ascii_field("TOOLONG!", 7)


def test_decode_ascii_field_strips_padding():
    assert config.decode_ascii_field(b"SD/MMC\x00") == "SD/MMC"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_config_fields.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'usb2244.config'`

- [ ] **Step 3: Write the implementation**

Create `src/usb2244/config.py`:
```python
"""USB2244 configuration EEPROM codec.

Byte map and defaults from protocol/USB2244-eeprom-map.md (datasheet §7.2).
The configuration image is 256 bytes ending with the ASCII signature "ATA2".
"""
from __future__ import annotations

CONFIG_SIZE = 256
SIGNATURE = b"ATA2"
SIGNATURE_OFFSET = 0xFC
STRING_DESC_TYPE = 0x03


def string_descriptor_length(text: str) -> int:
    """USB string descriptor bLength: 2 header bytes + 2 per UTF-16 char."""
    return 2 + 2 * len(text)


def encode_utf16_field(text: str, width: int) -> bytes:
    """UTF-16LE encode text, zero-padded to a fixed field width."""
    data = text.encode("utf-16-le")
    if len(data) > width:
        raise ValueError(
            f"string {text!r} too long: {len(data)} bytes > field width {width}"
        )
    return data + b"\x00" * (width - len(data))


def decode_utf16_field(field_bytes: bytes, length_byte: int) -> str:
    """Decode a UTF-16LE string field using its descriptor bLength byte."""
    text_bytes = max(0, length_byte - 2)
    return field_bytes[:text_bytes].decode("utf-16-le")


def encode_ascii_field(text: str, width: int) -> bytes:
    """ASCII encode text, zero-padded to a fixed field width."""
    data = text.encode("ascii")
    if len(data) > width:
        raise ValueError(
            f"string {text!r} too long: {len(data)} bytes > field width {width}"
        )
    return data + b"\x00" * (width - len(data))


def decode_ascii_field(field_bytes: bytes) -> str:
    """Decode an ASCII field, stripping trailing zero padding."""
    return field_bytes.split(b"\x00", 1)[0].decode("ascii")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_config_fields.py -v`
Expected: PASS (7 passed)

- [ ] **Step 5: Commit**

```powershell
git add src/usb2244/config.py tests/test_config_fields.py
git commit -m "feat: config codec constants and field helpers"
```

---

## Task 2: Config dataclass + encode()

**Files:**
- Modify: `src/usb2244/config.py`
- Test: `tests/test_config_encode.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_config_encode.py`:
```python
from usb2244 import config
from usb2244.config import Config


def test_default_image_size_and_signature():
    img = config.encode(Config())
    assert len(img) == config.CONFIG_SIZE
    assert img[0xFC:0x100] == b"ATA2"


def test_default_vid_pid_little_endian():
    img = config.encode(Config())
    assert img[0x1A:0x1C] == b"\x24\x04"  # VID 0x0424 LE
    assert img[0x1C:0x1E] == b"\x40\x22"  # PID 0x2240 LE


def test_serial_descriptor_bytes():
    img = config.encode(Config(serial_number="000000225001"))
    assert img[0x00] == 0x1A           # bLength
    assert img[0x01] == 0x03           # bDescriptorType
    assert img[0x02:0x0E] == "000000225001".encode("utf-16-le")[:12]


def test_language_block_defaults():
    img = config.encode(Config())
    assert img[0x1E] == 0x04 and img[0x1F] == 0x03
    assert img[0x20:0x22] == b"\x09\x04"  # 0x0409 LE


def test_manufacturer_and_product_strings():
    img = config.encode(Config(manufacturer="Generic", product="Acme Reader"))
    assert img[0x22] == 0x10 and img[0x23] == 0x03
    assert img[0x24:0x32] == "Generic".encode("utf-16-le").ljust(14, b"\x00")
    assert img[0x5E] == config.string_descriptor_length("Acme Reader")
    assert img[0x5F] == 0x03
    assert img[0x60:].startswith("Acme Reader".encode("utf-16-le"))


def test_attribute_power_and_led_defaults():
    img = config.encode(Config())
    assert img[0x9A] == 0x80  # bmAttributes
    assert img[0x9B] == 0x30  # MaxPower
    assert img[0x9C] == 0x40  # ATT_LB
    assert img[0xA8] == 0x02 and img[0xA9] == 0x28  # LED


def test_reserved_defaults_preserved():
    img = config.encode(Config())
    assert img[0xA2] == 0x80 and img[0xA3] == 0x00
    assert img[0xD8:0xDB] == bytes((0x00, 0x03, 0x07))
    assert img[0xDB:0xDE] == bytes((0x5C, 0x56, 0x97))
    assert img[0xDE:0xFC] == b"\x00" * 30


def test_ascii_id_and_inquiry_strings():
    img = config.encode(Config())
    assert img[0xAA:0xB1] == b"COMBO\x00\x00"
    assert img[0xBF:0xC6] == b"SD/MMC\x00"
    assert img[0xC6:0xCE] == b"Generic\x00"
    assert img[0xCE:0xD3] == b"2240\x00"
    assert img[0xD3] == 0xFF
    assert img[0xD4:0xD8] == b"\xFF\xFF\xFF\xFF"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_config_encode.py -v`
Expected: FAIL — `ImportError: cannot import name 'Config'` / `encode` not defined

- [ ] **Step 3: Write the implementation (append to `src/usb2244/config.py`)**

Append to `src/usb2244/config.py`:
```python
from dataclasses import dataclass

# Field offsets (hex addresses within the 256-byte image) and widths.
OFF_SER_LEN = 0x00
OFF_SER_TYP = 0x01
OFF_SER_NUM = 0x02
LEN_SER_NUM = 24
OFF_VID = 0x1A
OFF_PID = 0x1C
OFF_LANG_LEN = 0x1E
OFF_LANG_TYP = 0x1F
OFF_LANG_ID = 0x20
OFF_MFR_LEN = 0x22
OFF_MFR_TYP = 0x23
OFF_MFR_STR = 0x24
LEN_MFR_STR = 58           # 0x24..0x5D inclusive
OFF_PRD_LEN = 0x5E
OFF_PRD_TYP = 0x5F
OFF_PRD_STR = 0x60
LEN_PRD_STR = 58           # 0x60..0x99 inclusive
OFF_BM_ATT = 0x9A
OFF_MAX_PWR = 0x9B
OFF_ATT_LB = 0x9C
OFF_ATT_HLB = 0x9D
OFF_ATT_LHB = 0x9E
OFF_ATT_HB = 0x9F
OFF_MS_PWR = 0xA0          # 2 bytes
OFF_RES_A2 = 0xA2          # 2 bytes: 0x80, 0x00
OFF_XD_PWR = 0xA4          # 2 bytes
OFF_SD_PWR = 0xA6          # 2 bytes
OFF_LED_INT = 0xA8
OFF_LED_DUR = 0xA9
OFF_DEV0 = 0xAA
OFF_DEV1 = 0xB1
OFF_DEV2 = 0xB8
OFF_DEV3 = 0xBF
LEN_DEV = 7
OFF_INQ_VEN = 0xC6
LEN_INQ_VEN = 8
OFF_INQ_PRD = 0xCE
LEN_INQ_PRD = 5
OFF_DYN_NUM_LUN = 0xD3
OFF_DEV_LUN_MAP = 0xD4     # 4 bytes
OFF_RES_D8 = 0xD8          # 3 bytes: 0x00, 0x03, 0x07
OFF_RES_DB = 0xDB          # 3 bytes: 0x5C, 0x56, 0x97


@dataclass
class Config:
    """High-level USB2244 configuration (datasheet defaults)."""
    serial_number: str = "000000225001"
    vid: int = 0x0424
    pid: int = 0x2240
    lang_id: int = 0x0409
    manufacturer: str = "Generic"
    product: str = "Ultra Fast Media Reader"
    bm_attributes: int = 0x80
    max_power: int = 0x30
    att_lb: int = 0x40
    att_hlb: int = 0x00
    att_lhb: int = 0x00
    att_hb: int = 0x00
    ms_power: tuple = (0x08, 0x00)
    xd_power: tuple = (0x00, 0x08)
    sd_power: tuple = (0x00, 0x80)
    led_blink_interval: int = 0x02
    led_blink_duration: int = 0x28
    dev0_id: str = "COMBO"
    dev1_id: str = "MS"
    dev2_id: str = "SM"
    dev3_id: str = "SD/MMC"
    inquiry_vendor: str = "Generic"
    inquiry_product: str = "2240"
    dyn_num_lun: int = 0xFF
    dev_lun_map: tuple = (0xFF, 0xFF, 0xFF, 0xFF)


def encode(cfg: Config) -> bytes:
    """Encode a Config into the 256-byte EEPROM image."""
    buf = bytearray(CONFIG_SIZE)

    buf[OFF_SER_LEN] = string_descriptor_length(cfg.serial_number)
    buf[OFF_SER_TYP] = STRING_DESC_TYPE
    buf[OFF_SER_NUM:OFF_SER_NUM + LEN_SER_NUM] = encode_utf16_field(
        cfg.serial_number, LEN_SER_NUM)

    buf[OFF_VID:OFF_VID + 2] = cfg.vid.to_bytes(2, "little")
    buf[OFF_PID:OFF_PID + 2] = cfg.pid.to_bytes(2, "little")

    buf[OFF_LANG_LEN] = 0x04
    buf[OFF_LANG_TYP] = STRING_DESC_TYPE
    buf[OFF_LANG_ID:OFF_LANG_ID + 2] = cfg.lang_id.to_bytes(2, "little")

    buf[OFF_MFR_LEN] = string_descriptor_length(cfg.manufacturer)
    buf[OFF_MFR_TYP] = STRING_DESC_TYPE
    buf[OFF_MFR_STR:OFF_MFR_STR + LEN_MFR_STR] = encode_utf16_field(
        cfg.manufacturer, LEN_MFR_STR)

    buf[OFF_PRD_LEN] = string_descriptor_length(cfg.product)
    buf[OFF_PRD_TYP] = STRING_DESC_TYPE
    buf[OFF_PRD_STR:OFF_PRD_STR + LEN_PRD_STR] = encode_utf16_field(
        cfg.product, LEN_PRD_STR)

    buf[OFF_BM_ATT] = cfg.bm_attributes
    buf[OFF_MAX_PWR] = cfg.max_power
    buf[OFF_ATT_LB] = cfg.att_lb
    buf[OFF_ATT_HLB] = cfg.att_hlb
    buf[OFF_ATT_LHB] = cfg.att_lhb
    buf[OFF_ATT_HB] = cfg.att_hb

    buf[OFF_MS_PWR], buf[OFF_MS_PWR + 1] = cfg.ms_power
    buf[OFF_RES_A2], buf[OFF_RES_A2 + 1] = 0x80, 0x00
    buf[OFF_XD_PWR], buf[OFF_XD_PWR + 1] = cfg.xd_power
    buf[OFF_SD_PWR], buf[OFF_SD_PWR + 1] = cfg.sd_power

    buf[OFF_LED_INT] = cfg.led_blink_interval
    buf[OFF_LED_DUR] = cfg.led_blink_duration

    buf[OFF_DEV0:OFF_DEV0 + LEN_DEV] = encode_ascii_field(cfg.dev0_id, LEN_DEV)
    buf[OFF_DEV1:OFF_DEV1 + LEN_DEV] = encode_ascii_field(cfg.dev1_id, LEN_DEV)
    buf[OFF_DEV2:OFF_DEV2 + LEN_DEV] = encode_ascii_field(cfg.dev2_id, LEN_DEV)
    buf[OFF_DEV3:OFF_DEV3 + LEN_DEV] = encode_ascii_field(cfg.dev3_id, LEN_DEV)
    buf[OFF_INQ_VEN:OFF_INQ_VEN + LEN_INQ_VEN] = encode_ascii_field(
        cfg.inquiry_vendor, LEN_INQ_VEN)
    buf[OFF_INQ_PRD:OFF_INQ_PRD + LEN_INQ_PRD] = encode_ascii_field(
        cfg.inquiry_product, LEN_INQ_PRD)

    buf[OFF_DYN_NUM_LUN] = cfg.dyn_num_lun
    buf[OFF_DEV_LUN_MAP:OFF_DEV_LUN_MAP + 4] = bytes(cfg.dev_lun_map)
    buf[OFF_RES_D8:OFF_RES_D8 + 3] = bytes((0x00, 0x03, 0x07))
    buf[OFF_RES_DB:OFF_RES_DB + 3] = bytes((0x5C, 0x56, 0x97))

    buf[SIGNATURE_OFFSET:SIGNATURE_OFFSET + len(SIGNATURE)] = SIGNATURE
    return bytes(buf)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_config_encode.py -v`
Expected: PASS (8 passed)

- [ ] **Step 5: Commit**

```powershell
git add src/usb2244/config.py tests/test_config_encode.py
git commit -m "feat: Config dataclass and encode() to 256-byte image"
```

---

## Task 3: decode() + signature check + round-trip

**Files:**
- Modify: `src/usb2244/config.py`
- Test: `tests/test_config_decode.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_config_decode.py`:
```python
import pytest

from usb2244 import config
from usb2244.config import Config


def test_has_valid_signature():
    img = config.encode(Config())
    assert config.has_valid_signature(img) is True
    bad = bytearray(img)
    bad[0xFC] = 0x00
    assert config.has_valid_signature(bytes(bad)) is False


def test_decode_default_roundtrip():
    cfg = Config()
    assert config.decode(config.encode(cfg)) == cfg


def test_decode_custom_roundtrip():
    cfg = Config(vid=0x1234, pid=0xABCD, serial_number="DEADBEEF0001",
                 manufacturer="Intrepid", product="USB2244 Programmer")
    assert config.decode(config.encode(cfg)) == cfg


def test_decode_reads_expected_fields():
    img = config.encode(Config(vid=0x0424, pid=0x2240))
    cfg = config.decode(img)
    assert cfg.vid == 0x0424
    assert cfg.pid == 0x2240
    assert cfg.manufacturer == "Generic"
    assert cfg.dev_lun_map == (0xFF, 0xFF, 0xFF, 0xFF)


def test_decode_rejects_wrong_size():
    with pytest.raises(ValueError, match="256"):
        config.decode(b"\x00" * 100)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_config_decode.py -v`
Expected: FAIL — `has_valid_signature` / `decode` not defined

- [ ] **Step 3: Write the implementation (append to `src/usb2244/config.py`)**

Append to `src/usb2244/config.py`:
```python
def has_valid_signature(data: bytes) -> bool:
    """True if the image carries the required 'ATA2' NVSTORE signature."""
    return data[SIGNATURE_OFFSET:SIGNATURE_OFFSET + len(SIGNATURE)] == SIGNATURE


def decode(data: bytes) -> Config:
    """Decode a 256-byte EEPROM image into a Config."""
    if len(data) != CONFIG_SIZE:
        raise ValueError(
            f"config image must be {CONFIG_SIZE} bytes, got {len(data)}")
    return Config(
        serial_number=decode_utf16_field(
            data[OFF_SER_NUM:OFF_SER_NUM + LEN_SER_NUM], data[OFF_SER_LEN]),
        vid=int.from_bytes(data[OFF_VID:OFF_VID + 2], "little"),
        pid=int.from_bytes(data[OFF_PID:OFF_PID + 2], "little"),
        lang_id=int.from_bytes(data[OFF_LANG_ID:OFF_LANG_ID + 2], "little"),
        manufacturer=decode_utf16_field(
            data[OFF_MFR_STR:OFF_MFR_STR + LEN_MFR_STR], data[OFF_MFR_LEN]),
        product=decode_utf16_field(
            data[OFF_PRD_STR:OFF_PRD_STR + LEN_PRD_STR], data[OFF_PRD_LEN]),
        bm_attributes=data[OFF_BM_ATT],
        max_power=data[OFF_MAX_PWR],
        att_lb=data[OFF_ATT_LB],
        att_hlb=data[OFF_ATT_HLB],
        att_lhb=data[OFF_ATT_LHB],
        att_hb=data[OFF_ATT_HB],
        ms_power=(data[OFF_MS_PWR], data[OFF_MS_PWR + 1]),
        xd_power=(data[OFF_XD_PWR], data[OFF_XD_PWR + 1]),
        sd_power=(data[OFF_SD_PWR], data[OFF_SD_PWR + 1]),
        led_blink_interval=data[OFF_LED_INT],
        led_blink_duration=data[OFF_LED_DUR],
        dev0_id=decode_ascii_field(data[OFF_DEV0:OFF_DEV0 + LEN_DEV]),
        dev1_id=decode_ascii_field(data[OFF_DEV1:OFF_DEV1 + LEN_DEV]),
        dev2_id=decode_ascii_field(data[OFF_DEV2:OFF_DEV2 + LEN_DEV]),
        dev3_id=decode_ascii_field(data[OFF_DEV3:OFF_DEV3 + LEN_DEV]),
        inquiry_vendor=decode_ascii_field(
            data[OFF_INQ_VEN:OFF_INQ_VEN + LEN_INQ_VEN]),
        inquiry_product=decode_ascii_field(
            data[OFF_INQ_PRD:OFF_INQ_PRD + LEN_INQ_PRD]),
        dyn_num_lun=data[OFF_DYN_NUM_LUN],
        dev_lun_map=tuple(data[OFF_DEV_LUN_MAP:OFF_DEV_LUN_MAP + 4]),
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_config_decode.py -v`
Expected: PASS (5 passed)

- [ ] **Step 5: Commit**

```powershell
git add src/usb2244/config.py tests/test_config_decode.py
git commit -m "feat: decode() and signature validation with round-trip tests"
```

---

## Task 4: CLI build / dump / verify (file-based)

Wire the real codec into the CLI for `build`, `dump`, `verify`. `build` accepts
field flags and/or a JSON file and writes a 256-byte `.dat`. `dump` decodes and
pretty-prints a file. `verify` checks size + signature. Device commands stay stubs.

**Files:**
- Modify: `src/usb2244/cli.py`
- Test: `tests/test_cli_files.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_cli_files.py`:
```python
import json

from usb2244 import cli, config
from usb2244.config import Config


def test_build_default_writes_valid_image(tmp_path):
    out = tmp_path / "out.dat"
    code = cli.main(["build", "-o", str(out)])
    assert code == 0
    data = out.read_bytes()
    assert len(data) == 256
    assert config.has_valid_signature(data)


def test_build_with_flags(tmp_path):
    out = tmp_path / "out.dat"
    code = cli.main(["build", "-o", str(out), "--vid", "0x1234",
                     "--pid", "0xABCD", "--product", "Acme"])
    assert code == 0
    cfg = config.decode(out.read_bytes())
    assert cfg.vid == 0x1234 and cfg.pid == 0xABCD and cfg.product == "Acme"


def test_build_from_json_with_flag_override(tmp_path):
    src = tmp_path / "c.json"
    src.write_text(json.dumps({"vid": 0x0424, "pid": 0x2240,
                               "manufacturer": "Base"}))
    out = tmp_path / "out.dat"
    code = cli.main(["build", "--from", str(src), "--manufacturer", "Override",
                     "-o", str(out)])
    assert code == 0
    cfg = config.decode(out.read_bytes())
    assert cfg.manufacturer == "Override" and cfg.pid == 0x2240


def test_dump_prints_fields(tmp_path, capsys):
    out = tmp_path / "out.dat"
    out.write_bytes(config.encode(Config(vid=0x0424, pid=0x2240)))
    code = cli.main(["dump", str(out)])
    assert code == 0
    printed = capsys.readouterr().out
    assert "0424" in printed and "2240" in printed and "Generic" in printed


def test_verify_good_and_bad(tmp_path, capsys):
    good = tmp_path / "good.dat"
    good.write_bytes(config.encode(Config()))
    assert cli.main(["verify", str(good)]) == 0

    bad = tmp_path / "bad.dat"
    raw = bytearray(config.encode(Config()))
    raw[0xFC] = 0
    bad.write_bytes(bytes(raw))
    assert cli.main(["verify", str(bad)]) == 1
    assert "signature" in capsys.readouterr().err.lower()


def test_device_commands_still_stubbed(capsys):
    assert cli.main(["list"]) == 3
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/test_cli_files.py -v`
Expected: FAIL — build/dump/verify not implemented (stubs return 3 / unknown args)

- [ ] **Step 3: Write the implementation — replace `src/usb2244/cli.py` entirely**

Replace `src/usb2244/cli.py` with:
```python
"""Command-line surface for the USB2244 EEPROM programmer.

File-based commands (build/dump/verify) are implemented via the config codec.
Device commands (list/backup/read/write/set) remain stubs until Plan C wires
the DFU/WinUSB transport.
"""
from __future__ import annotations

import argparse
import dataclasses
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
```

- [ ] **Step 4: Run the full test suite**

Run: `.\.venv\Scripts\python.exe -m pytest -v`
Expected: PASS — all tests (existing scaffold + config + cli) green. Note the
existing `tests/test_cli.py::test_known_subcommands_are_registered` asserts the
set `{list, backup, dump, read, write, set, verify}`; the new `build` command is
added, so update that test's expected set to include `"build"` (edit
`tests/test_cli.py` to add `"build"`), then re-run.

- [ ] **Step 5: Smoke-test the real CLI**

Run:
```powershell
.\.venv\Scripts\usb2244.exe build -o C:\temp\demo.dat --product "Intrepid Reader"
.\.venv\Scripts\usb2244.exe dump C:\temp\demo.dat
.\.venv\Scripts\usb2244.exe verify C:\temp\demo.dat
```
Expected: build writes 256 bytes; dump shows VID 0424 / PID 2240 / Product "Intrepid Reader"; verify prints OK.

- [ ] **Step 6: Commit**

```powershell
git add src/usb2244/cli.py tests/test_cli_files.py tests/test_cli.py
git commit -m "feat: CLI build/dump/verify for config .dat files"
```

---

## Self-Review

- **Spec coverage:** encode (Task 2), decode + signature (Task 3), helpers (Task 1), and file-based CLI build/dump/verify (Task 4) cover "generate/parse/validate the config image from the datasheet." Every field in `protocol/USB2244-eeprom-map.md` is encoded/decoded. Device write (DFU) is explicitly Plan C.
- **Placeholder scan:** no TBD/handwaving; all steps include complete code and exact commands.
- **Type consistency:** `Config` field names are identical across `encode`/`decode`/CLI (`vid`, `pid`, `serial_number`, `manufacturer`, `product`, `dev_lun_map`, ...). Constants (`CONFIG_SIZE=256`, `SIGNATURE=b"ATA2"`, `SIGNATURE_OFFSET=0xFC`) used consistently. `main()` return codes: 0 success, 1 file/signature error, 2 no command, 3 device stub — matches tests. Task 4 explicitly updates the older `test_cli.py` subcommand-set assertion to include `build`, preventing a known regression.
- **Image size:** Plan B uses `config.CONFIG_SIZE = 256` end to end and deliberately does not touch `imagefile.py` (512); reconciliation noted for Plan C.
