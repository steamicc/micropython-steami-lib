"""Mock tests of the Accelerometer module."""

import math
import struct

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

ACCELEROMETER = 0x1F140409
SHAKE, FACE_UP = 0x8B, 0x85


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.uart, line.tx)
    yield module
    cleanup_jacdac()


def _accelerometer(x=0.0, y=0.0, z=-1.0):
    forces = struct.pack("<3i", *(int(v * (1 << 20)) for v in (x, y, z)))
    return FakeJacdacDevice("c1b2c3d4e5f60718", [ACCELEROMETER], {0x101: forces})


def test_axes_in_g_mock(jd, line):
    line.plug(_accelerometer(0.5, -0.25, -1.0))
    sensor = jd.Accelerometer()
    assert sensor.read() == pytest.approx((0.5, -0.25, -1.0))
    assert (sensor.x(), sensor.y(), sensor.z()) == pytest.approx((0.5, -0.25, -1.0))


def test_strength_mock(jd, line):
    line.plug(_accelerometer(3.0, 0.0, -4.0))
    assert jd.Accelerometer().strength() == pytest.approx(5.0)


def test_gesture_once_per_event_mock(jd, line):
    fake = _accelerometer()
    line.plug(fake)
    sensor = jd.Accelerometer()
    assert sensor.was_gesture("shake") is False
    line.emit(fake, 1, SHAKE)
    line.emit(fake, 1, FACE_UP)
    assert sensor.was_gesture("shake") is True
    assert sensor.was_gesture("shake") is False
    assert sensor.was_gesture("face_up") is True  # reading one keeps the others


@pytest.mark.parametrize(
    ("code", "name"),
    [
        (0x81, "tilt_up"),
        (0x82, "tilt_down"),
        (0x83, "tilt_left"),
        (0x84, "tilt_right"),
        (0x85, "face_up"),
        (0x86, "face_down"),
        (0x87, "freefall"),
        (0x88, "3g"),
        (0x89, "6g"),
        (0x8A, "8g"),
        (0x8B, "shake"),
        (0x8C, "2g"),
    ],
)
def test_gesture_names_mock(jd, line, code, name):
    fake = _accelerometer()
    line.plug(fake)
    sensor = jd.Accelerometer()
    sensor.is_connected()
    line.emit(fake, 1, code)
    assert [g for g in jd.Accelerometer.GESTURES if sensor.was_gesture(g)] == [name]


def test_other_events_ignored_mock(jd, line):
    fake = _accelerometer()
    line.plug(fake)
    sensor = jd.Accelerometer()
    sensor.is_connected()
    line.emit(fake, 1, 0x01)
    line.emit(fake, 1, 0x8D)
    assert not any(sensor.was_gesture(g) for g in jd.Accelerometer.GESTURES)


def test_gesture_after_a_reset_mock(jd, line):
    fake = _accelerometer()
    line.plug(fake)
    sensor = jd.Accelerometer()
    sensor.is_connected()
    line.unplug(fake)
    line.clock.advance(3_000_000)
    assert sensor.is_connected() is False
    line.plug(fake)
    assert sensor.is_connected() is True
    line.emit(fake, 1, SHAKE)
    assert sensor.was_gesture("shake") is True


def test_unknown_gesture_mock(jd):
    with pytest.raises(ValueError, match="jump"):
        jd.Accelerometer().was_gesture("jump")


def test_missing_accelerometer_mock(jd, capsys):
    sensor = jd.Accelerometer()
    assert all(math.isnan(v) for v in sensor.read())
    assert math.isnan(sensor.x())
    assert math.isnan(sensor.strength())
    assert sensor.was_gesture("shake") is False
    assert (
        capsys.readouterr().out == "[STeaMi] Accelerometer module: not on the Jacdac bus (J01)\n"
    )


def test_silent_accelerometer_mock(jd, line):
    fake = _accelerometer()
    line.plug(fake)
    sensor = jd.Accelerometer()
    sensor.is_connected()
    fake.silent = True
    assert all(math.isnan(v) for v in sensor.read())
