import pytest

from paper_flamingo_engine import __version__
from paper_flamingo_engine.cli import main


def test_version(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"flamingo {__version__}"


def test_no_arguments_prints_help(capsys):
    assert main([]) == 0
    assert "usage: flamingo" in capsys.readouterr().out
