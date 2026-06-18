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


def test_stub_command_reports_not_implemented(capsys):
    code = cli.main(["read"])
    assert code == 3
    assert "not implemented" in capsys.readouterr().err.lower()


def test_no_command_prints_help_and_errors(capsys):
    code = cli.main([])
    assert code == 2
