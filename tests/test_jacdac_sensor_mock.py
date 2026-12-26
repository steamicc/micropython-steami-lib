"""Mock tests of the sensors of the kit B, asleep until the board wakes them."""

import math
import struct

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    SleepingSensor,
    cleanup_jacdac,
    frame,
    load_jacdac,
)

SHAKE = 0x8B
FORCES = struct.pack("<3i", 0, 0, 1 << 20)


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.uart, line.tx)
    yield module
    cleanup_jacdac()


def _accelerometer(line, **options):
    options.setdefault("stale", bytes(12))
    return SleepingSensor(
        line.clock, "c1b2c3d4e5f60718", [0x1F140409], {0x101: FORCES}, wake_ms=70, **options
    )


def test_first_forces_are_measured_mock(jd, line):
    line.plug(_accelerometer(line))
    assert jd.Accelerometer().read() == pytest.approx((0.0, 0.0, -1.0))


def test_first_temperature_and_humidity_are_measured_mock(jd, line):
    registers = {(1, 0x101): b"\x00\x50\x00\x00", (2, 0x101): b"\x00\xa0\x00\x00"}
    line.plug(SleepingSensor(line.clock, "a1b2c3d4e5f60718", [0x1421BAC7, 0x16C810B8], registers))
    sensor = jd.EnvSensor()
    assert sensor.temperature() == pytest.approx(20.0)
    assert sensor.humidity() == pytest.approx(40.0)


def test_env_sensor_is_ready_only_once_asked_mock(jd, line):
    registers = {(1, 0x101): b"\x00\x50\x00\x00", (2, 0x101): b"\x00\xa0\x00\x00"}
    line.plug(
        SleepingSensor(
            line.clock,
            "a1b2c3d4e5f60718",
            [0x1421BAC7, 0x16C810B8],
            registers,
            ready_once_asked=True,
        )
    )
    sensor = jd.EnvSensor()
    assert sensor.temperature() == pytest.approx(20.0)
    assert sensor.humidity() == pytest.approx(40.0)


def test_first_distance_is_measured_mock(jd, line):
    registers = {0x101: b"\x00\x80\x00\x00"}
    line.plug(
        SleepingSensor(line.clock, "b1b2c3d4e5f60718", [0x141A6B8A], registers, stale=bytes(4))
    )
    assert jd.UltrasonicSensor().distance() == pytest.approx(50.0)


def test_was_gesture_wakes_the_module_mock(jd, line):
    fake = _accelerometer(line)
    line.plug(fake)
    sensor = jd.Accelerometer()
    assert sensor.was_gesture("shake") is False
    assert fake.awake()  # asleep, it would never tell a gesture
    line.emit(fake, 1, SHAKE)
    assert sensor.was_gesture("shake") is True


def test_woken_again_after_a_reset_mock(jd, line):
    fake = _accelerometer(line)
    line.plug(fake)
    sensor = jd.Accelerometer()
    sensor.read()
    fake._woken.clear()  # a reset puts it back to sleep, and its announces start again
    fake.restarts = 0
    line.inject(fake.announce())
    assert sensor.read() == pytest.approx((0.0, 0.0, -1.0))


def test_woken_once_mock(jd, line):
    fake = _accelerometer(line)
    line.plug(fake)
    sensor = jd.Accelerometer()
    for _ in range(5):
        sensor.read()
    assert [w for w in fake.writes if w[1] == 0x001] == [(1, 0x001, b"\x01")]


def test_never_ready_does_not_block_mock(jd, line):
    fake = _accelerometer(line)
    fake._wake_ms = 1_000_000
    line.plug(fake)
    before = line.clock.ticks_ms()
    jd.Accelerometer().read()
    assert line.clock.ticks_ms() - before < 1000


def test_silent_while_waking_mock(jd, line):
    fake = _accelerometer(line)
    line.plug(fake)
    fake.silent = True
    assert all(math.isnan(v) for v in jd.Accelerometer().read())


def test_ready_told_too_early_mock(jd, line):
    # Seen on the kit: ready told after 5 ms, and forces still at 0, then 0.84 g.
    fake = _accelerometer(line)
    ready_early = fake.handle

    def handle(data):
        if data[14] | data[15] << 8 == 0x1103:
            return [frame(fake.id, 0x00, 1, 0x1103, bytes(4))]
        return ready_early(data)

    fake.handle = handle
    fake._wake_ms = 190
    line.plug(fake)
    assert jd.Accelerometer().read() == pytest.approx((0.0, 0.0, -1.0))


def _never_ready(fake, *indexes):
    """These services tell that they initialize; the others follow the fake module."""
    usual = fake.handle

    def handle(data):
        if data[13] in indexes and data[14] | data[15] << 8 == 0x1103:
            return [frame(fake.id, 0x00, data[13], 0x1103, b"\x01\x00\x00\x00")]
        return usual(data)

    fake.handle = handle


@pytest.mark.parametrize(
    ("waiting", "temperature", "humidity"),
    [((2,), 20.0, math.nan), ((1,), math.nan, math.nan), ((1, 2), math.nan, math.nan)],
)
def test_env_sensor_gives_what_is_ready_mock(jd, line, waiting, temperature, humidity):
    # The humidity is not asked while the temperature is not ready.
    registers = {(1, 0x101): b"\x00\x50\x00\x00", (2, 0x101): b"\x00\xa0\x00\x00"}
    fake = FakeJacdacDevice("a1b2c3d4e5f60718", [0x1421BAC7, 0x16C810B8], registers)
    line.plug(fake)
    _never_ready(fake, *waiting)
    sensor = jd.EnvSensor()
    assert sensor.temperature() == pytest.approx(temperature, nan_ok=True)
    assert sensor.humidity() == pytest.approx(humidity, nan_ok=True)
    del fake.handle  # ready now
    assert sensor.humidity() == pytest.approx(40.0)
    assert sensor.temperature() == pytest.approx(20.0)


def test_no_distance_before_the_sensor_is_ready_mock(jd, line):
    fake = FakeJacdacDevice("b1b2c3d4e5f60718", [0x141A6B8A], {0x101: bytes(4)})
    line.plug(fake)
    _never_ready(fake, 1)
    assert math.isnan(jd.UltrasonicSensor().distance())


def test_no_forces_before_the_sensor_is_ready_mock(jd, line):
    # Forces other than zeros, but too small: not a measure either.
    fake = _accelerometer(line, stale=struct.pack("<3i", 0, 0, 1 << 18))
    fake._wake_ms = 1_000_000
    line.plug(fake)
    sensor = jd.Accelerometer()
    assert all(math.isnan(v) for v in sensor.read())
    assert math.isnan(sensor.strength())
    line.emit(fake, 1, SHAKE)
    assert sensor.was_gesture("shake") is True  # an event is not a reading
    fake._wake_ms = 70
    assert sensor.read() == pytest.approx((0.0, 0.0, -1.0))


def test_no_forces_until_a_sleeping_module_is_woken_mock(jd, line):
    # It fell asleep, and no longer acks its wake-up: its status is not asked again.
    fake = _accelerometer(line)
    line.plug(fake)
    sensor = jd.Accelerometer()
    sensor.read()
    line.clock.advance(100_000)  # the bus keeps a reply for a moment
    fake._woken.clear()
    usual = fake.handle
    fake.handle = lambda data: [] if data[14] | data[15] << 8 == 0x2001 else usual(data)
    assert all(math.isnan(v) for v in sensor.read())
    line.clock.advance(100_000)
    fake._stale = FORCES
    assert all(math.isnan(v) for v in sensor.read())
    del fake.handle
    assert sensor.read() == pytest.approx((0.0, 0.0, -1.0))


def test_light_sensor_status_is_not_asked_mock(jd, line):
    # The Light Sensor of the kit A does not sleep: it is neither woken nor waited for.
    fake = FakeJacdacDevice(
        "e1b2c3d4e5f60718", [0x17DC9A1C], {0x101: b"\xff\xff", 0x103: b"\x01\x00\x00\x00"}
    )
    line.plug(fake)
    assert jd.LightSensor().light_level() == pytest.approx(100.0)
    assert fake.writes == []
