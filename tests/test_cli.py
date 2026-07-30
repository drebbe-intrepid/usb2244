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


def test_all_commands_are_registered():
    # every subcommand now has a handler (no stubs remain)
    for name in cli.COMMANDS:
        assert name in cli._HANDLERS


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


class _FakeDrive:
    """Fake ScsiDrive backed by a shared store, so re-opens see persisted data.

    Set `persist=False` on the class to simulate a write that doesn't stick.
    """
    store: dict = {}
    persist = True
    read_count = 0

    def __init__(self, index, ioctl=None):
        self.index = index

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read_config(self):
        _FakeDrive.read_count += 1
        return _FakeDrive.store[self.index]

    def write_image(self, image):
        if _FakeDrive.persist:
            _FakeDrive.store[self.index] = image[:256]


def _install_fake_drive(monkeypatch, index, current_bytes, persist=True):
    from usb2244 import scsi
    _FakeDrive.store = {index: current_bytes}
    _FakeDrive.persist = persist
    _FakeDrive.read_count = 0
    monkeypatch.setattr(scsi, "ScsiDrive", _FakeDrive)
    monkeypatch.setattr(scsi, "find_usb2244_drives", lambda *a, **k: [(index, None)])


def test_write_verifies_readback_success(monkeypatch, capsys):
    from usb2244 import config
    _install_fake_drive(monkeypatch, 4, config.encode(config.Config(product="Old")))
    code = cli.main(["write", "--drive", "4", "--product", "New Name", "--yes"])
    out = capsys.readouterr().out
    assert code == 0
    assert "VERIFIED" in out
    assert config.decode(_FakeDrive.store[4]).product == "New Name"


def test_write_from_image_skips_prewrite_config_read(monkeypatch, capsys, tmp_path):
    from usb2244 import config

    original = config.encode(config.Config(product="Old"))
    replacement = config.encode(config.Config(product="New"))
    image_path = tmp_path / "replacement.dat"
    image_path.write_bytes(replacement)
    _install_fake_drive(monkeypatch, 4, original)

    code = cli.main([
        "write", "--drive", "4", "--from-image", str(image_path), "--yes",
    ])

    assert code == 0
    assert "VERIFIED" in capsys.readouterr().out
    # The only read is verification after the write. A --from-image write does
    # not need to read and immediately reopen the device before programming.
    assert _FakeDrive.read_count == 1


def test_write_no_verify_skips_readback(monkeypatch, capsys, tmp_path):
    from usb2244 import config

    original = config.encode(config.Config(product="Old"))
    replacement = config.encode(config.Config(product="New"))
    image_path = tmp_path / "replacement.dat"
    image_path.write_bytes(replacement)
    _install_fake_drive(monkeypatch, 4, original)

    code = cli.main([
        "write", "--drive", "4", "--from-image", str(image_path),
        "--yes", "--no-verify",
    ])

    assert code == 0
    assert "verification skipped" in capsys.readouterr().out.lower()
    assert _FakeDrive.read_count == 0
    assert config.decode(_FakeDrive.store[4]).product == "New"


def test_write_reports_mismatch_when_not_persisted(monkeypatch, capsys):
    from usb2244 import config
    _install_fake_drive(monkeypatch, 4, config.encode(config.Config(product="Old")),
                        persist=False)
    code = cli.main(["write", "--drive", "4", "--product", "New Name", "--yes"])
    err = capsys.readouterr().err
    assert code == 1
    assert "MISMATCH" in err


def test_write_preview_does_not_touch_device(monkeypatch, capsys):
    from usb2244 import config
    original = config.encode(config.Config(product="Old"))
    _install_fake_drive(monkeypatch, 4, original)
    code = cli.main(["write", "--drive", "4", "--product", "New Name"])  # no --yes
    assert code == 0
    assert "preview only" in capsys.readouterr().out
    assert _FakeDrive.store[4] == original  # unchanged


def test_set_command_changes_field_and_verifies(monkeypatch, capsys):
    from usb2244 import config
    _install_fake_drive(monkeypatch, 4, config.encode(config.Config(product="Old")))
    code = cli.main(["set", "--drive", "4", "--product", "New Name", "--yes"])
    assert code == 0
    assert "VERIFIED" in capsys.readouterr().out
    assert config.decode(_FakeDrive.store[4]).product == "New Name"


def test_set_increment_serial_bumps_and_persists(monkeypatch, capsys):
    from usb2244 import config
    start = config.encode(config.Config(serial_number="000000225001"))
    _install_fake_drive(monkeypatch, 4, start)
    code = cli.main(["set", "--drive", "4", "--increment-serial", "--yes"])
    assert code == 0
    assert config.decode(_FakeDrive.store[4]).serial_number == "000000225002"


def test_write_increment_serial_flag(monkeypatch, capsys):
    from usb2244 import config
    start = config.encode(config.Config(serial_number="000000225009"))
    _install_fake_drive(monkeypatch, 4, start)
    code = cli.main(["write", "--drive", "4", "--increment-serial", "--yes"])
    assert code == 0
    assert config.decode(_FakeDrive.store[4]).serial_number == "000000225010"
