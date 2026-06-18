import pytest

from usb2244 import cli, __version__


def test_version_flag_prints_version(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_known_subcommands_are_registered():
    parser = cli.build_parser()
    subparsers_action = next(
        a for a in parser._actions if a.dest == "command"
    )
    assert set(subparsers_action.choices) == {
        "list", "backup", "read", "write", "set", "build", "dump", "verify",
    }


def test_set_command_still_stubbed(capsys):
    code = cli.main(["set"])
    assert code == 3
    assert "not implemented" in capsys.readouterr().err.lower()


def test_no_command_prints_help_and_errors(capsys):
    code = cli.main([])
    assert code == 2


def _write_args(**kw):
    import argparse
    ns = argparse.Namespace(from_image=None)
    for f in cli._STR_FIELDS + cli._INT_FIELDS:
        setattr(ns, f, None)
    for k, v in kw.items():
        setattr(ns, k, v)
    return ns


def test_image_to_write_read_modify_write_preserves_other_fields():
    from usb2244 import config
    current = config.encode(config.Config(product="Old Name"))
    image = cli._image_to_write(_write_args(product="New Name"), current)
    assert len(image) == 512
    assert image[:256] == image[256:]            # duplicated into both slots
    new = config.decode(image[:256])
    assert new.product == "New Name"
    assert new.serial_number == config.Config().serial_number  # unchanged


def test_image_to_write_no_edits_reproduces_current():
    from usb2244 import config
    cfg256 = config.encode(config.Config())
    img = cli._image_to_write(_write_args(), cfg256)
    assert img == cfg256 * 2


def test_image_to_write_from_image_file_256_duplicates(tmp_path):
    from usb2244 import config
    cfg256 = config.encode(config.Config())
    p = tmp_path / "img256.bin"
    p.write_bytes(cfg256)
    img = cli._image_to_write(_write_args(from_image=str(p)), b"\x00" * 256)
    assert img == cfg256 * 2
