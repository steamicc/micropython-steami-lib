"""Mock tests of the Accelerometer module."""

import math
import struct

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    SleepingSensor,
    cleanup_jacdac,
    load_jacdac,
)

ACCELEROMETER = 0x1F140409
SHAKE, FACE_UP = 0x8B, 0x86  # the module calls 0x86 face down


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.stm32_port())
    yield module
    cleanup_jacdac()


def _accelerometer(x=0.0, y=0.0, z=-1.0, id_hex="c1b2c3d4e5f60718"):
    forces = struct.pack("<3i", *(int(v * (1 << 20)) for v in (x, y, z)))
    return FakeJacdacDevice(id_hex, [ACCELEROMETER], {0x101: forces})


def test_axes_in_g_mock(jd, line):
    line.plug(_accelerometer(0.5, -0.25, -1.0))
    sensor = jd.Accelerometer()
    assert sensor.read() == pytest.approx((0.25, 0.5, 1.0))
    assert (sensor.x(), sensor.y(), sensor.z()) == pytest.approx((0.25, 0.5, 1.0))


def test_zeros_are_not_forces_mock(jd, line):
    # this one never wakes: its status stays at 3
    fake = _accelerometer(0.0, 0.0, 0.0)
    fake.registers[(1, 0x103)] = b"\x03\x00\x00\x00"
    line.plug(fake)
    sensor = jd.Accelerometer()
    assert all(math.isnan(v) for v in sensor.read())
    assert math.isnan(sensor.strength())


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
        (0x81, "tilt_left"),
        (0x82, "tilt_right"),
        (0x83, "tilt_down"),
        (0x84, "tilt_up"),
        (0x85, "face_down"),
        (0x86, "face_up"),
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


# Forces read on a real module held with its text readable, and the gesture it told.
@pytest.mark.parametrize(
    "told, code, forces, name",
    [
        ((0.03, 0.07, 0.97), 0x86, (-0.07, 0.03, -0.97), "face_up"),
        ((-0.05, -0.09, -1.05), 0x85, (0.09, -0.05, 1.05), "face_down"),
        ((0.05, 0.97, -0.19), 0x81, (-0.97, 0.05, 0.19), "tilt_left"),
        ((-0.05, -0.95, -0.01), 0x82, (0.95, -0.05, 0.01), "tilt_right"),
        ((-1.04, 0.18, 0.0), 0x83, (-0.18, -1.04, 0.0), "tilt_down"),
        ((0.92, 0.08, -0.17), 0x84, (-0.08, 0.92, 0.17), "tilt_up"),
    ],
)
def test_forces_and_gesture_agree_mock(jd, line, told, code, forces, name):
    fake = _accelerometer(*told)
    line.plug(fake)
    sensor = jd.Accelerometer()
    assert sensor.read() == pytest.approx(forces, abs=1e-5)
    line.emit(fake, 1, code)
    assert sensor.was_gesture(name) is True


def _sleeping(line):
    """An accelerometer as the real one: asleep after a restart until woken."""
    forces = struct.pack("<3i", 0, 0, -(1 << 20))
    fake = SleepingSensor(
        line.clock,
        "c1b2c3d4e5f60718",
        [ACCELEROMETER],
        {0x101: forces},
        stale=bytes(12),
        wake_ms=70,
    )
    fake.restarts = 5
    line.plug(fake)
    return fake


def _restart(line, fake):
    """The module restarts; its next announce comes later."""
    fake._woken.clear()
    fake.counter = 0
    fake.last_announce = line.clock.ticks_ms()


def test_restarted_module_is_woken_once_mock(jd, line):
    # Issue #879: read() wakes it, then its announce configured it again.
    fake = _sleeping(line)
    sensor = jd.Accelerometer()
    sensor.read()
    _restart(line, fake)
    line.clock.advance(60_000)  # past the reply kept by get
    fake.last_announce = line.clock.ticks_ms()
    assert sensor.read() == pytest.approx((0.0, 0.0, 1.0))  # woken by read()
    fake.restarts = 1
    line.announce_all()
    start = line.clock.ticks_ms()
    assert sensor.read() == pytest.approx((0.0, 0.0, 1.0))
    assert line.clock.ticks_ms() - start < 100  # no second wake-up of 0.2 s


def test_second_restart_is_woken_again_mock(jd, line):
    fake = _sleeping(line)
    sensor = jd.Accelerometer()
    sensor.read()
    _restart(line, fake)
    line.clock.advance(60_000)
    fake.last_announce = line.clock.ticks_ms()
    sensor.read()  # woken by read()
    _restart(line, fake)  # again, before the announce of the first restart
    fake.restarts = 1
    line.announce_all()
    assert sensor.was_gesture("shake") is False  # configures: asleep, so woken
    assert fake.awake()


def test_late_copy_of_a_gesture_after_a_restart_mock(jd, line):
    # Issue #879: the configuration after the announce forgot the event counter.
    fake = _sleeping(line)
    sensor = jd.Accelerometer()
    sensor.is_connected()
    _restart(line, fake)
    fake.restarts = 1
    line.announce_all()
    data = fake.event(1, SHAKE)
    line.inject(data)
    jd._bus.poll()  # heard by the background listening, before the program calls
    assert sensor.was_gesture("shake") is True
    line.inject(data)
    assert sensor.was_gesture("shake") is False


def test_counter_starts_again_after_a_restart_seen_by_read_mock(jd, line):
    # The announce does not show this restart: its restart count did not go down.
    fake = _sleeping(line)
    sensor = jd.Accelerometer()
    sensor.is_connected()
    for _ in range(5):
        line.emit(fake, 1, SHAKE)
    assert sensor.was_gesture("shake") is True
    _restart(line, fake)
    sensor.read()
    line.emit(fake, 1, SHAKE)  # counted from 1 again
    assert sensor.was_gesture("shake") is True


def test_zeros_with_a_lost_status_are_not_forces_mock(jd, line):
    # Issue #879: three lost status replies gave the zeros back.
    fake = _accelerometer(0.0, 0.0, 0.0)  # no status register: no reply
    line.plug(fake)
    assert all(math.isnan(v) for v in jd.Accelerometer().read())


def test_free_fall_of_an_awake_module_mock(jd, line):
    fake = _accelerometer(0.0, 0.0, 0.0)
    fake.registers[(1, 0x103)] = b"\x00\x00\x00\x00"
    line.plug(fake)
    assert jd.Accelerometer().read() == (0.0, 0.0, 0.0)


def test_two_objects_both_hear_a_gesture_mock(jd, line):
    # Issue #929: the second object took the events of the first one.
    fake = _accelerometer()
    line.plug(fake)
    first, second = jd.Accelerometer(), jd.Accelerometer()
    assert (first.was_gesture("shake"), second.was_gesture("shake")) == (False, False)
    line.emit(fake, 1, SHAKE)
    assert (first.was_gesture("shake"), second.was_gesture("shake")) == (True, True)
    second._unbound()  # what an object does when it leaves its module
    line.emit(fake, 1, SHAKE)
    assert (first.was_gesture("shake"), second._seen) == (True, 0)
    assert list(jd._bus._handlers[(fake.id, 1)]) == [first]


def test_a_sensor_kept_is_not_configured_again_beside_those_of_a_helper_mock(jd, line):
    # Issue #929, review: taken away by a fifth object, the sensor of the main program
    # wrote its settings again (and waited 0.2 s) though its module had not restarted.
    fake = _accelerometer()
    line.plug(fake)
    sensor = jd.Accelerometer()
    assert sensor.was_gesture("shake") is False
    for turn in range(20):
        assert jd.Accelerometer().was_gesture("shake") is False  # made in a helper
        mine = len(fake.writes)
        line.emit(fake, 1, SHAKE)
        assert sensor.was_gesture("shake") is True, turn
        assert len(fake.writes) == mine, turn  # no setting written by the one kept


def test_a_gesture_of_the_module_left_is_not_one_of_the_new_module_mock(jd, line):
    # Review of #929: see the same test of the Keycap Button.
    aa, bb = _accelerometer(id_hex="aa00000000000001"), _accelerometer(id_hex="bb00000000000002")
    line.plug(aa)
    line.plug(bb)
    first, second = jd.Accelerometer(), jd.Accelerometer()
    assert (first.device_id(), second.device_id()) == ("aa00000000000001",) * 2
    line.unplug(aa)
    line.clock.advance(2_001_000)
    assert first.device_id() == "bb00000000000002"
    line.plug(aa)
    line.emit(aa, 1, SHAKE)
    jd._bus.poll()
    assert second.was_gesture("shake") is False
    line.emit(bb, 1, SHAKE)
    assert second.was_gesture("shake") is True


def test_a_gesture_waits_for_the_module_that_is_plugged_back_mock(jd, line):
    # Only a move to another module forgets the gestures not read yet.
    fake = _accelerometer()
    line.plug(fake)
    sensor = jd.Accelerometer()
    assert sensor.is_connected()
    line.emit(fake, 1, SHAKE)
    jd._bus.poll()
    line.unplug(fake)
    line.clock.advance(2_001_000)
    assert sensor.is_connected() is False
    line.plug(fake)
    assert sensor.was_gesture("shake") is True


def test_a_gesture_of_the_module_gone_is_not_one_of_a_module_taken_later_mock(jd, line):
    # See the same test of the Keycap Button.
    aa, bb = _accelerometer(id_hex="aa00000000000001"), _accelerometer(id_hex="bb00000000000002")
    line.plug(aa)
    sensor = jd.Accelerometer()
    assert sensor.is_connected()
    line.emit(aa, 1, SHAKE)
    jd._bus.poll()
    line.unplug(aa)
    line.clock.advance(2_001_000)
    assert sensor.is_connected() is False  # J01
    line.plug(bb)
    assert sensor.device_id() == "bb00000000000002"
    assert sensor.was_gesture("shake") is False
    line.emit(bb, 1, SHAKE)
    assert sensor.was_gesture("shake") is True
    assert list(jd._bus._handlers) == [(bb.id, 1)]
