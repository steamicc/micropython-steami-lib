"""Mock tests of the Magnet Sensor module."""

import math

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

MAGNETIC_FIELD_LEVEL = 0x12FE180F
ACTIVE, INACTIVE = 0x01, 0x02


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.stm32_port())
    yield module
    cleanup_jacdac()


def _magnet(strength=b"\x00\x00", id_hex="9fd8c3df4f628820"):
    return FakeJacdacDevice(id_hex, [MAGNETIC_FIELD_LEVEL], {0x101: strength})


@pytest.mark.parametrize(
    ("raw", "percent"),
    [(b"\x00\x00", 0.0), (b"\x00\xc0", 50.0), (b"\x00\x40", 50.0), (b"\xff\x7f", 100.0)],
)
def test_strength_percent_mock(jd, line, raw, percent):
    line.plug(_magnet(raw))
    assert jd.MagnetSensor().strength() == pytest.approx(percent, abs=0.01)


def test_detected_follows_events_mock(jd, line):
    fake = _magnet()
    line.plug(fake)
    sensor = jd.MagnetSensor()
    assert sensor.was_detected() is False
    line.emit(fake, 1, ACTIVE)
    assert sensor.is_detected() is True
    assert sensor.was_detected() is True
    assert sensor.was_detected() is False
    line.emit(fake, 1, INACTIVE)
    assert sensor.is_detected() is False


def test_detected_before_any_event_mock(jd, line):
    fake = _magnet(b"\xff\x7f")
    line.plug(fake)
    sensor = jd.MagnetSensor()
    assert sensor.is_detected() is True
    fake.registers[(1, 0x101)] = b"\x00\x00"
    line.clock.advance(50_000)  # past the reply kept by get
    assert sensor.is_detected() is False


def test_detected_from_the_module_threshold_mock(jd, line):
    # Bench (k5b_magnet): the module sends "active" at about 19-20 %, read 0 below 12.5 %.
    fake = _magnet(b"\x00\xe6")  # -6656: 20.3 %
    line.plug(fake)
    sensor = jd.MagnetSensor()
    assert sensor.is_detected() is True
    fake.registers[(1, 0x101)] = b"\x00\xf0"  # -4096: 12.5 %
    line.clock.advance(50_000)  # past the reply kept by get
    assert sensor.is_detected() is False


def test_missing_magnet_mock(jd, capsys):
    sensor = jd.MagnetSensor()
    assert math.isnan(sensor.strength())
    assert sensor.is_detected() is False
    assert sensor.was_detected() is False
    assert capsys.readouterr().out == "[STeaMi] Magnet sensor: not on the Jacdac bus (J01)\n"


def test_late_copy_of_an_arrival_after_a_restart_mock(jd, line):
    # Issue #879: the configuration after the announce forgot the event counter.
    fake = _magnet()
    fake.restarts = 5
    line.plug(fake)
    sensor = jd.MagnetSensor()
    sensor.is_connected()
    fake.restarts = 1
    fake.counter = 0
    line.announce_all()
    data = fake.event(1, ACTIVE)
    line.inject(data)
    jd._bus.poll()
    assert sensor.was_detected() is True
    line.inject(data)
    assert sensor.was_detected() is False


def test_two_objects_both_hear_an_arrival_mock(jd, line):
    # Issue #929: the second object took the events of the first one.
    fake = _magnet()
    line.plug(fake)
    first, second = jd.MagnetSensor(), jd.MagnetSensor()
    assert (first.was_detected(), second.was_detected()) == (False, False)
    line.emit(fake, 1, ACTIVE)
    assert (first.was_detected(), second.was_detected()) == (True, True)
    second._unbound()  # what an object does when it leaves its module
    line.emit(fake, 1, INACTIVE)
    assert (first.is_detected(), second._state) == (False, True)
    assert list(jd._bus._handlers[(fake.id, 1)]) == [first]


def test_a_sensor_kept_keeps_its_state_beside_those_of_a_helper_mock(jd, line):
    # Issue #929, review: taken away by a fifth object, the sensor of the main program was
    # configured again, forgot the last event and read the strength instead.
    fake = _magnet(b"\x00\x00")  # the strength read says "no magnet": only the event tells
    line.plug(fake)
    sensor = jd.MagnetSensor()
    assert sensor.is_detected() is False
    line.emit(fake, 1, ACTIVE)
    assert sensor.is_detected() is True
    for turn in range(20):
        assert jd.MagnetSensor().strength() == 0.0  # made in a helper, then dropped
        assert sensor.is_detected() is True, turn
    assert sensor.was_detected() is True


def test_a_magnet_at_the_module_left_is_not_one_at_the_new_module_mock(jd, line):
    # Review of #929: see the same test of the Keycap Button.
    aa, bb = _magnet(id_hex="aa00000000000001"), _magnet(id_hex="bb00000000000002")
    line.plug(aa)
    line.plug(bb)
    first, second = jd.MagnetSensor(), jd.MagnetSensor()
    assert (first.device_id(), second.device_id()) == ("aa00000000000001",) * 2
    line.unplug(aa)
    line.clock.advance(2_001_000)
    assert first.device_id() == "bb00000000000002"
    line.plug(aa)
    line.emit(aa, 1, ACTIVE)
    jd._bus.poll()
    assert (second.was_detected(), second.is_detected()) == (False, False)
    line.emit(bb, 1, ACTIVE)
    assert (second.was_detected(), second.is_detected()) == (True, True)


def test_a_magnet_waits_for_the_module_that_is_plugged_back_mock(jd, line):
    # Only a move to another module forgets the arrival not read yet.
    fake = _magnet()
    line.plug(fake)
    sensor = jd.MagnetSensor()
    assert sensor.is_connected()
    line.emit(fake, 1, ACTIVE)
    jd._bus.poll()
    line.unplug(fake)
    line.clock.advance(2_001_000)
    assert sensor.is_connected() is False
    line.plug(fake)
    assert sensor.was_detected() is True


def test_a_magnet_at_the_module_gone_is_not_one_at_a_module_taken_later_mock(jd, line):
    # See the same test of the Keycap Button.
    aa, bb = _magnet(id_hex="aa00000000000001"), _magnet(id_hex="bb00000000000002")
    line.plug(aa)
    sensor = jd.MagnetSensor()
    assert sensor.is_connected()
    line.emit(aa, 1, ACTIVE)
    jd._bus.poll()
    line.unplug(aa)
    line.clock.advance(2_001_000)
    assert sensor.is_detected() is False  # J01
    line.plug(bb)
    assert sensor.device_id() == "bb00000000000002"
    assert sensor.was_detected() is False
    line.emit(bb, 1, ACTIVE)
    assert sensor.was_detected() is True
    assert list(jd._bus._handlers) == [(bb.id, 1)]
