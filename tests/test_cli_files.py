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


def test_device_commands_still_stubbed():
    assert cli.main(["list"]) == 3
