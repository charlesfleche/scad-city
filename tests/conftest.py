"""Shared fixtures. Everything runs offline and without usdrecord."""

import pytest
from click.testing import CliRunner

from scad_city.cli import main


@pytest.fixture
def cli(monkeypatch):
    """Invoke the scad-city CLI in-process: `cli("sheet", "tree", ...)` -> Result (exit code checked)."""
    runner = CliRunner()

    def run(*args, ok=True):
        # the CLI records sys.argv in the metadata it writes (needed by `regen`)
        monkeypatch.setattr("sys.argv", ["scad-city", *map(str, args)])
        res = runner.invoke(main, [str(a) for a in args], catch_exceptions=False)
        if ok:
            assert res.exit_code == 0, res.output
        return res

    return run


@pytest.fixture(autouse=True)
def no_usdrecord(monkeypatch):
    """Never try to render: point the USD root at nothing so render() just warns."""
    monkeypatch.setenv("SCAD_CITY_USD_ROOT", "/nonexistent")
