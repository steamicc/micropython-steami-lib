"""Mock tests of the Ultrasonic Sensor module."""

import math

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

DISTANCE = 0x141A6B8A


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.uart, line.tx)
    yield module
    cleanup_jacdac()


def _ultrasonic(raw=b"\x00\x80\x00\x00"):
    return FakeJacdacDevice("b1b2c3d4e5f60718", [DISTANCE], {0x101: raw})


@pytest.mark.parametrize(
    ("raw", "cm"),
    [(b"\x00\x80\x00\x00", 50.0), (b"\x00\x00\x04\x00", 400.0), (b"\x1f\x05\x00\x00", 2.0)],
)
def test_distance_in_centimetres_mock(jd, line, raw, cm):
    line.plug(_ultrasonic(raw))
    assert jd.UltrasonicSensor().distance() == pytest.approx(cm, abs=0.01)


def test_missing_ultrasonic_mock(jd, capsys):
    assert math.isnan(jd.UltrasonicSensor().distance())
    assert capsys.readouterr().out == "[STeaMi] Ultrasonic sensor: not on the Jacdac bus (J01)\n"


def test_silent_ultrasonic_mock(jd, line):
    fake = _ultrasonic()
    line.plug(fake)
    sensor = jd.UltrasonicSensor()
    sensor.is_connected()
    fake.silent = True
    assert math.isnan(sensor.distance())


def test_short_reply_gives_nan_mock(jd, line):
    line.plug(_ultrasonic(b"\x00\x80"))
    assert math.isnan(jd.UltrasonicSensor().distance())
