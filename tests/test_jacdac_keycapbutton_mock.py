"""Mock tests of the Keycap Button module."""

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

BUTTON = 0x1473A263
ROTARY = 0x10FA29C9
DOWN, UP, HOLD = 0x01, 0x02, 0x81


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def line(clock):
    return FakeLine(clock)


@pytest.fixture
def jd(clock, line):
    module = load_jacdac(clock=clock)
    module._bus = module.Bus(line.stm32_port())
    yield module
    cleanup_jacdac()


def _keycap(id_hex="5bed83affb0c5dae", pressure=b"\x00\x00", **kwargs):
    return FakeJacdacDevice(id_hex, [BUTTON], {0x101: pressure}, **kwargs)


def _press(line, device, index=1):
    line.emit(device, index, DOWN)
    line.emit(device, index, UP, b"\x8c\x00\x00\x00")


def test_is_pressed_reads_the_pressure_mock(jd, line):
    fake = _keycap(pressure=b"\xff\xff")
    line.plug(fake)
    button = jd.KeycapButton()
    assert button.is_pressed() is True
    fake.registers[(1, 0x101)] = b"\x00\x00"
    line.clock.advance(50_000)  # past the reply kept by get
    assert button.is_pressed() is False


def test_was_pressed_once_per_press_mock(jd, line):
    fake = _keycap()
    line.plug(fake)
    button = jd.KeycapButton()
    assert button.was_pressed() is False  # binds and listens
    line.emit(fake, 1, DOWN)  # the module repeats the event: counted once
    assert button.was_pressed() is True
    assert button.was_pressed() is False
    assert button.get_presses() == 1
    assert button.get_presses() == 0


def test_press_while_sleeping_is_kept_mock(jd, line, clock):
    fake = _keycap()
    line.plug(fake)
    button = jd.KeycapButton()
    button.is_connected()
    _press(line, fake)
    jd._bus.poll()  # the background poll, while the program sleeps
    clock.advance(2_000_000)
    jd._bus.poll()
    assert button.was_pressed() is True
    assert button.was_released() is True
    assert button.was_released() is False


def test_hold_is_not_a_press_mock(jd, line):
    fake = _keycap()
    line.plug(fake)
    button = jd.KeycapButton()
    button.is_connected()
    line.emit(fake, 1, DOWN)
    line.emit(fake, 1, HOLD, b"\xf4\x01\x00\x00")
    line.emit(fake, 1, HOLD, b"\xe8\x03\x00\x00")
    assert button.get_presses() == 1


def test_presses_stop_at_255_mock(jd, line):
    fake = _keycap()
    line.plug(fake)
    button = jd.KeycapButton()
    button.is_connected()
    for _ in range(300):
        line.emit(fake, 1, DOWN, repeats=1)
        jd._bus.poll()
    assert button.get_presses() == 255


def test_missing_button_mock(jd, capsys):
    button = jd.KeycapButton()
    assert button.is_pressed() is False
    assert button.was_pressed() is False
    assert button.was_released() is False
    assert button.get_presses() == 0
    assert capsys.readouterr().out == "[STeaMi] Keycap button: not on the Jacdac bus (J01)\n"


def test_presses_follow_the_bound_button_mock(jd, line, clock):
    aa, bb = _keycap("aa00000000000001"), _keycap("bb00000000000002")
    line.plug(aa)
    line.plug(bb)
    zero = jd.KeycapButton(0)
    assert zero.device_id() == "aa00000000000001"
    line.unplug(aa)
    clock.advance(2_001_000)
    assert zero.device_id() == "bb00000000000002"
    line.plug(aa)
    _press(line, aa)
    assert zero.get_presses() == 0
    _press(line, bb)
    assert zero.get_presses() == 1


def test_restart_keeps_listening_mock(jd, line):
    fake = _keycap(restarts=5)
    line.plug(fake)
    button = jd.KeycapButton()
    button.is_connected()
    line.emit(fake, 1, DOWN)
    assert button.get_presses() == 1
    fake.restarts = 1  # the module restarted: its event counter starts again
    fake.counter = 0
    line.announce_all()
    button.is_connected()
    line.clock.advance(200_000)  # sooner, it would be a late copy of the press before (#918)
    line.emit(fake, 1, DOWN)  # same counter value as the press before the restart
    assert button.get_presses() == 1


def test_rotary_button_is_not_a_keycap_mock(jd, line, capsys):
    line.plug(FakeJacdacDevice("f09666b4eb3f157c", [ROTARY, BUTTON]))
    assert jd.KeycapButton().is_connected() is False
    assert "(J01)" in capsys.readouterr().out


def test_late_copy_of_a_press_after_a_restart_mock(jd, line):
    # Issue #879: the configuration after the announce forgot the event counter.
    fake = _keycap(restarts=5)
    line.plug(fake)
    button = jd.KeycapButton()
    button.is_connected()
    fake.restarts = 1
    fake.counter = 0
    line.announce_all()
    data = fake.event(1, DOWN)
    line.inject(data)
    jd._bus.poll()  # heard by the background listening, before the program calls
    assert button.get_presses() == 1
    line.inject(data)
    assert button.get_presses() == 0


def test_two_objects_of_the_same_number_both_hear_mock(jd, line):
    # Issue #929: the second object took the events of the first one.
    fake = _keycap()
    line.plug(fake)
    first, second = jd.KeycapButton(), jd.KeycapButton()
    assert first.is_connected() and second.is_connected()
    _press(line, fake)
    assert (first.was_pressed(), second.was_pressed()) == (True, True)
    assert (first.was_released(), second.was_released()) == (True, True)
    assert (first.get_presses(), second.get_presses()) == (1, 1)
    assert list(jd._bus._handlers[(fake.id, 1)]) == [first, second]  # known by the object


def test_an_object_that_stops_listening_leaves_the_other_hearing_mock(jd, line):
    fake = _keycap()
    line.plug(fake)
    button, local = jd.KeycapButton(), jd.KeycapButton()
    assert button.is_connected() and local.is_connected()
    down = fake.event(1, DOWN)
    line.inject(down)
    assert button.get_presses() == 1
    local._unbound()  # what an object does when it leaves its module
    line.inject(down)  # a late copy: the event counter stayed with the one left
    assert button.get_presses() == 0
    line.emit(fake, 1, UP)
    line.emit(fake, 1, DOWN)
    assert (button.get_presses(), button.was_released()) == (1, True)
    assert list(jd._bus._handlers[(fake.id, 1)]) == [button]


def test_buttons_made_in_a_loop_are_not_kept_mock(jd, line):
    # MicroPython tells nobody that an object is dropped: the bus keeps four listeners at most.
    fake = _keycap()
    line.plug(fake)
    button = jd.KeycapButton()
    assert button.is_connected()
    for _ in range(9):
        assert jd.KeycapButton().is_pressed() is False  # "read the button in a helper"
    assert len(jd._bus._handlers[(fake.id, 1)]) <= 4
    button.is_connected()  # the one still in use listens again at its next call
    _press(line, fake)
    assert button.get_presses() == 1
