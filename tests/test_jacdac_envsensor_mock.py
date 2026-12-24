"""Mock tests of the Env Sensor module."""

import math

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

TEMPERATURE = 0x1421BAC7
HUMIDITY = 0x16C810B8


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.uart, line.tx)
    yield module
    cleanup_jacdac()


def _env(temperature=b"\x00\x5a\x00\x00", humidity=b"\x00\xb6\x00\x00"):
    return FakeJacdacDevice(
        "a1b2c3d4e5f60718",
        [TEMPERATURE, HUMIDITY],
        {(1, 0x101): temperature, (2, 0x101): humidity},
    )


@pytest.mark.parametrize(
    ("raw", "celsius"),
    [(b"\x00\x5a\x00\x00", 22.5), (b"\x00\xec\xff\xff", -5.0), (b"\x01\x00\x00\x00", 1 / 1024)],
)
def test_temperature_celsius_mock(jd, line, raw, celsius):
    line.plug(_env(temperature=raw))
    assert jd.EnvSensor().temperature() == pytest.approx(celsius)


def test_humidity_percent_mock(jd, line):
    line.plug(_env())
    assert jd.EnvSensor().humidity() == pytest.approx(45.5)


def test_services_in_the_other_order_mock(jd, line):
    line.plug(
        FakeJacdacDevice(
            "a1b2c3d4e5f60718",
            [HUMIDITY, TEMPERATURE],
            {(1, 0x101): b"\x00\xb6\x00\x00", (2, 0x101): b"\x00\x5a\x00\x00"},
        )
    )
    sensor = jd.EnvSensor()
    assert (sensor.temperature(), sensor.humidity()) == (22.5, 45.5)


def test_missing_env_sensor_mock(jd, capsys):
    sensor = jd.EnvSensor()
    assert math.isnan(sensor.temperature())
    assert math.isnan(sensor.humidity())
    assert capsys.readouterr().out == "[STeaMi] Env sensor: not on the Jacdac bus (J01)\n"


def test_silent_env_sensor_mock(jd, line):
    fake = _env()
    line.plug(fake)
    sensor = jd.EnvSensor()
    sensor.is_connected()
    fake.silent = True
    assert math.isnan(sensor.temperature())
    assert math.isnan(sensor.humidity())


def test_short_reply_gives_nan_mock(jd, line):
    line.plug(_env(temperature=b"\x00\x5a", humidity=b"\x00"))
    sensor = jd.EnvSensor()
    assert math.isnan(sensor.temperature())
    assert math.isnan(sensor.humidity())
