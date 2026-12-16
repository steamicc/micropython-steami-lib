"""Mock tests of the Light Sensor module."""

import math

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

LIGHT_LEVEL = 0x17DC9A1C


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.uart, line.tx, line.tx_complete)
    yield module
    cleanup_jacdac()


def _sensor(level):
    return FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], {0x101: level})


def test_light_level_in_percent_mock(jd, line):
    from jacdac import LightSensor

    line.plug(_sensor(b"\x00\x80"))
    assert LightSensor().light_level() == pytest.approx(50.0, abs=0.01)


def test_full_light_is_100_mock(jd, line):
    line.plug(_sensor(b"\xff\xff"))
    assert jd.LightSensor().light_level() == pytest.approx(100.0)


def test_missing_sensor_gives_nan_mock(jd, capsys):
    assert math.isnan(jd.LightSensor().light_level())
    assert capsys.readouterr().out == "[STeaMi] Light sensor: not on the Jacdac bus (J01)\n"


def test_silent_sensor_gives_nan_mock(jd, line):
    fake = _sensor(b"\x00\x80")
    line.plug(fake)
    sensor = jd.LightSensor()
    sensor.is_connected()
    fake.silent = True
    assert math.isnan(sensor.light_level())
