"""Mock tests of the Power module."""

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

POWER = 0x1FA4C95A
DISALLOWED, POWERING, OVERLOAD, OVERPROVISION = range(4)
CHANGED = 0x03


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.uart, line.tx)
    yield module
    cleanup_jacdac()


def _power(status=POWERING, id_hex="1c7547bcdbb3e9d8"):
    return FakeJacdacDevice(id_hex, [POWER], {0x181: bytes((status,))})


@pytest.mark.parametrize(
    ("status", "text"),
    [
        (DISALLOWED, "DISALLOWED"),
        (POWERING, "POWERING"),
        (OVERLOAD, "OVERLOAD"),
        (OVERPROVISION, "OVERPROVISION"),
        (9, ""),
    ],
)
def test_status_mock(jd, line, status, text):
    line.plug(_power(status))
    assert jd.PowerModule().status() == text


@pytest.mark.parametrize(
    ("first", "second", "text"),
    [
        (OVERPROVISION, POWERING, "POWERING"),
        (POWERING, OVERPROVISION, "POWERING"),
        (POWERING, OVERLOAD, "OVERLOAD"),
        (DISALLOWED, OVERPROVISION, "OVERPROVISION"),
    ],
)
def test_one_module_is_two_devices_mock(jd, line, capsys, first, second, text):
    line.plug(_power(first))
    line.plug(_power(second, "622078af1513fdd4"))
    assert jd.PowerModule().status() == text
    assert capsys.readouterr().out == ""  # not two modules: no J02


@pytest.mark.parametrize("source", [0, 1])
def test_overload_is_kept_mock(jd, line, source):
    fakes = _power(), _power(id_hex="622078af1513fdd4")
    for fake in fakes:
        line.plug(fake)
    power = jd.PowerModule()
    assert power.was_overloaded() is False
    line.emit(fakes[source], 1, CHANGED, bytes((OVERLOAD,)))
    line.emit(fakes[source], 1, CHANGED, bytes((POWERING,)))
    assert power.was_overloaded() is True
    assert power.was_overloaded() is False


def test_other_changes_are_not_overloads_mock(jd, line):
    fake = _power()
    line.plug(fake)
    power = jd.PowerModule()
    power.was_overloaded()
    line.emit(fake, 1, CHANGED, bytes((OVERPROVISION,)))
    line.emit(fake, 1, CHANGED)  # no payload
    assert power.was_overloaded() is False


def test_no_switch_mock(jd):
    # Off, a module that feeds the chain alone also cuts itself until its charger is replugged.
    assert not hasattr(jd.PowerModule(), "off")


def test_missing_power_module_mock(jd, capsys):
    power = jd.PowerModule()
    assert power.status() == ""
    assert power.was_overloaded() is False
    assert capsys.readouterr().out == "[STeaMi] Power module: not on the Jacdac bus (J01)\n"


def test_silent_power_module_mock(jd, line):
    fake = _power()
    line.plug(fake)
    power = jd.PowerModule()
    power.is_connected()
    fake.silent = True
    assert power.status() == ""
