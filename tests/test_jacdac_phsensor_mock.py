"""Mock tests of the pH Sensor of Forward Education.

The module was not tried yet: the values follow the Jacdac specification (u4.12).
"""

import math

import pytest

from tests import test_jacdac_hardware as hardware
from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    SleepingSensor,
    cleanup_jacdac,
    load_jacdac,
)

ID = "d1b2c3d4e5f60718"
ACIDITY = 0x1E9778C5
PRODUCT = 931094303
NEUTRAL, NEUTRAL_PH = b"\x00\x70", 7.0


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.stm32_port())
    yield module
    cleanup_jacdac()


def _device(raw=NEUTRAL, **options):
    return FakeJacdacDevice(ID, [ACIDITY], {0x101: raw}, product=PRODUCT, **options)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b"\x00\x00", 0.0),
        (b"\x01\x00", 1 / 4096),
        (b"\x00\x40", 4.0),
        (NEUTRAL, NEUTRAL_PH),
        (b"\x00\xa8", 10.5),  # unsigned
        (b"\x00\xe0", 14.0),
    ],
)
def test_reading_mock(jd, line, raw, expected):
    line.plug(_device(raw))
    value = jd.PhSensor().ph()
    assert value == expected
    assert type(value) is float


def test_missing_then_unplugged_mock(jd, line, capsys):
    sensor = jd.PhSensor()
    assert math.isnan(sensor.ph())
    assert capsys.readouterr().out == "[STeaMi] pH sensor: not on the Jacdac bus (J01)\n"
    fake = _device()
    line.plug(fake)
    assert sensor.ph() == NEUTRAL_PH
    assert sensor.device_id() == ID
    line.unplug(fake)
    line.clock.advance(100_000)
    assert math.isnan(sensor.ph())


def test_short_reply_mock(jd, line):
    line.plug(_device(NEUTRAL[:1]))
    assert math.isnan(jd.PhSensor().ph())


def test_a_sleeping_module_never_reads_zero_mock(jd, line):
    # 0 would be a very strong acid: nan until the sensor is ready.
    fake = SleepingSensor(
        line.clock, ID, [ACIDITY], {0x101: NEUTRAL}, stale=b"\x00\x00", wake_ms=1_000_000
    )
    line.plug(fake)
    sensor = jd.PhSensor()
    assert math.isnan(sensor.ph())
    assert sensor.is_connected()
    fake._wake_ms = 0
    assert sensor.ph() == NEUTRAL_PH


class FakeBridge:
    """Runs the script of the bench test on the fake line, instead of on a board."""

    def run(self, script):
        scope = {}
        exec(script, scope)
        return scope["result"]


def test_bench_test_mock(jd, line):
    with pytest.raises(pytest.skip.Exception):
        hardware.test_ph_sensor_hardware(FakeBridge())
    line.plug(_device())
    hardware.test_ph_sensor_hardware(FakeBridge())
