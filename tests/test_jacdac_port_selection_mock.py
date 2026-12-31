"""Which port lib/jacdac loads, from sys.platform."""

import re
import sys
import types
from pathlib import Path

import pytest

from tests.fake_machine.jacdac_line import cleanup_jacdac, load_jacdac

LIB = Path(__file__).parent.parent / "lib" / "jacdac"


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    cleanup_jacdac()


@pytest.mark.parametrize("platform", ["pyboard", "webassembly", "a board without a port"])
def test_the_steami_port_is_the_default_mock(monkeypatch, platform):
    """The STeaMi is "pyboard"; the simulator of the editor, "webassembly", runs its port."""
    monkeypatch.setattr(sys, "platform", platform)
    jacdac = load_jacdac()
    assert jacdac._port is sys.modules["jacdac_port_stm32wb"]


def test_a_board_of_the_table_loads_its_port_and_no_other_mock(monkeypatch):
    load_jacdac()  # the fakes of the MicroPython modules
    del sys.modules["jacdac_port_stm32wb"]
    port = types.ModuleType("jacdac_port_fake")
    monkeypatch.setitem(sys.modules, "jacdac_port_fake", port)
    monkeypatch.setattr(sys, "platform", "fakeboard")
    source = (LIB / "jacdac.py").read_text(encoding="utf-8")
    source, tables = re.subn(
        r"^_PORTS = \{", '_PORTS = {"fakeboard": "fake", ', source, flags=re.M
    )
    source = source.replace('"fake", }', '"fake"}')
    assert tables == 1
    module = types.ModuleType("jacdac")
    exec(source, module.__dict__)
    assert module._port is port
    assert "jacdac_port_stm32wb" not in sys.modules


def test_the_microbit_loads_its_port_mock(monkeypatch):
    port = types.ModuleType("jacdac_port_microbit")
    monkeypatch.setitem(sys.modules, "jacdac_port_microbit", port)
    monkeypatch.setattr(sys, "platform", "microbit")
    assert load_jacdac()._port is port


def _port_files():
    return {p.stem[len("jacdac_port_") :] for p in LIB.glob("jacdac_port_*.py")}


def test_every_port_file_can_be_chosen_mock():
    """A port that no platform leads to would never load."""
    assert _port_files() == {"stm32wb", *load_jacdac()._PORTS.values()}


def test_every_port_file_passes_the_contract_mock():
    """A port that cannot run on the PC has to say so here."""
    from tests.test_jacdac_port_contract_mock import PORTS

    assert _port_files() <= {name.split()[0] for name in PORTS}
