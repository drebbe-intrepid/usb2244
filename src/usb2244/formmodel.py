"""Tk-free conversion and validation between Config and form values.

Each value is keyed by FieldSpec.key. Display representations: str for text,
hex and byte-pair/list fields; int for mA/number/choice; bool for bit fields.
"""
from __future__ import annotations

from .config import Config
from .fields import FIELDS


def _bit(value: int, idx: int) -> bool:
    return bool((value >> idx) & 1)


def _read(spec, cfg) -> object:
    v = getattr(cfg, spec.config_attr)
    k = spec.kind
    if k in ("utf16_text", "ascii"):
        return v
    if k == "hex16":
        return f"{v:04X}"
    if k == "mA":
        return v * 2
    if k in ("number", "choice"):
        return v
    if k == "bit":
        return _bit(v, spec.bit_index)
    if k == "bytepair":
        return f"{v[0]:02X} {v[1]:02X}"
    if k == "byte_list":
        return " ".join(f"{b:02X}" for b in v)
    raise ValueError(f"unknown kind {k!r}")


def config_to_values(cfg: Config) -> dict[str, object]:
    return {s.key: _read(s, cfg) for s in FIELDS}


def values_to_config(values: dict, base: Config | None = None) -> Config:
    base = base or Config()
    kwargs: dict[str, object] = {}
    bit_bytes: dict[str, int] = {}
    for s in FIELDS:
        val = values[s.key]
        k = s.kind
        if k in ("utf16_text", "ascii"):
            kwargs[s.config_attr] = val
        elif k == "hex16":
            kwargs[s.config_attr] = int(val, 16)
        elif k == "mA":
            kwargs[s.config_attr] = int(val) // 2
        elif k in ("number", "choice"):
            kwargs[s.config_attr] = int(val)
        elif k == "bit":
            cur = bit_bytes.get(s.config_attr, getattr(base, s.config_attr))
            mask = 1 << s.bit_index
            bit_bytes[s.config_attr] = (cur | mask) if val else (cur & ~mask)
        elif k == "bytepair":
            a, b = (int(x, 16) for x in str(val).split())
            kwargs[s.config_attr] = (a, b)
        elif k == "byte_list":
            kwargs[s.config_attr] = tuple(int(x, 16) for x in str(val).split())
        else:
            raise ValueError(f"unknown kind {k!r}")
    kwargs.update(bit_bytes)
    return Config(**kwargs)


def _validate_one(spec, val) -> str | None:
    k = spec.kind
    try:
        if k == "utf16_text":
            if len(val) > spec.max_chars:
                return f"max {spec.max_chars} characters"
        elif k == "ascii":
            val.encode("ascii")
            if len(val) > spec.max_chars:
                return f"max {spec.max_chars} characters"
        elif k == "hex16":
            if not 0 <= int(val, 16) <= 0xFFFF:
                return "must be 0000–FFFF"
        elif k == "mA":
            if not 0 <= int(val) <= 100:
                return "0–100 mA"
        elif k == "number":
            if not 0 <= int(val) <= 255:
                return "0–255"
        elif k == "choice":
            if int(val) not in [v for _, v in spec.choices]:
                return "invalid selection"
        elif k == "bit":
            return None
        elif k in ("bytepair", "byte_list"):
            want = 2 if k == "bytepair" else 4
            parts = str(val).split()
            if len(parts) != want:
                return f"{want} hex bytes (e.g. {'08 00' if want == 2 else 'FF FF FF FF'})"
            for p in parts:
                if not 0 <= int(p, 16) <= 0xFF:
                    return "bytes 00–FF"
    except (ValueError, UnicodeEncodeError):
        return "invalid value"
    return None


def validate(values: dict) -> dict[str, str]:
    errors = {}
    for s in FIELDS:
        msg = _validate_one(s, values[s.key])
        if msg:
            errors[s.key] = msg
    return errors


def is_dirty(values: dict, baseline: dict) -> bool:
    return values != baseline
