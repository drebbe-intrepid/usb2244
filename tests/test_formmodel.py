from usb2244 import formmodel
from usb2244.config import Config


def test_roundtrip_defaults_is_identity():
    cfg = Config()
    vals = formmodel.config_to_values(cfg)
    assert formmodel.values_to_config(vals, base=cfg) == cfg


def test_roundtrip_custom_config_is_identity():
    cfg = Config(product="My Reader", vid=0x1234, max_power=0x32,
                 bm_attributes=0xC0, sd_power=(0x11, 0x22),
                 dev_lun_map=(0x00, 0x01, 0x02, 0x03), dyn_num_lun=2)
    vals = formmodel.config_to_values(cfg)
    assert formmodel.values_to_config(vals, base=cfg) == cfg


def test_bit_decode_reads_individual_attribute_bits():
    cfg = Config(att_lb=0x40)  # b6 set (reverse SD_WP), b4 clear
    vals = formmodel.config_to_values(cfg)
    assert vals["att_lb.b6"] is True
    assert vals["att_lb.b4"] is False


def test_values_to_config_preserves_unexposed_bits():
    cfg = Config(att_lb=0x4F)  # b0..b3 set (unexposed), b6 set, b4 clear
    vals = formmodel.config_to_values(cfg)
    assert formmodel.values_to_config(vals, base=cfg).att_lb == 0x4F


def test_mA_value_is_milliamps_and_halves_on_encode():
    vals = formmodel.config_to_values(Config(max_power=0x30))
    assert vals["max_power"] == 96
    vals["max_power"] = 50
    assert formmodel.values_to_config(vals).max_power == 25


def test_validate_flags_overlong_string_and_bad_hex_and_power():
    vals = formmodel.config_to_values(Config())
    vals["manufacturer"] = "x" * 30
    vals["vid"] = "ZZZZ"
    vals["max_power"] = 200
    errors = formmodel.validate(vals)
    assert "manufacturer" in errors
    assert "vid" in errors
    assert "max_power" in errors


def test_validate_passes_for_defaults():
    assert formmodel.validate(formmodel.config_to_values(Config())) == {}


def test_is_dirty_detects_changes():
    base = formmodel.config_to_values(Config())
    assert formmodel.is_dirty(dict(base), base) is False
    changed = dict(base)
    changed["product"] = "Changed"
    assert formmodel.is_dirty(changed, base) is True
