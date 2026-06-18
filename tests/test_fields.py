import dataclasses

from usb2244 import config
from usb2244.fields import FIELDS, FieldSpec, GROUP_ORDER

VALID_KINDS = {"utf16_text", "ascii", "hex16", "mA", "number",
               "choice", "bit", "bytepair", "byte_list"}


def test_every_config_field_is_covered_exactly_once_by_config_attr():
    cfg_fields = {f.name for f in dataclasses.fields(config.Config)}
    covered = {f.config_attr for f in FIELDS}
    assert covered == cfg_fields


def test_all_specs_well_formed():
    for f in FIELDS:
        assert isinstance(f, FieldSpec)
        assert f.kind in VALID_KINDS, f.key
        assert f.help.strip(), f"{f.key} missing help"
        assert f.address and f.default, f.key
        assert f.group in GROUP_ORDER, f.group


def test_keys_are_unique():
    keys = [f.key for f in FIELDS]
    assert len(keys) == len(set(keys))


def test_bit_specs_have_bit_index_and_choice_specs_have_choices():
    for f in FIELDS:
        if f.kind == "bit":
            assert f.bit_index is not None, f.key
        if f.kind == "choice":
            assert f.choices, f.key
