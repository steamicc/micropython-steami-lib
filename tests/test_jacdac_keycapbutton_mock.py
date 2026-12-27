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
    # Same counter and same code as the press before the restart: less than 400 ms after
    # it, the bus takes it for a late copy (#918; 200 ms in the Arduino library).
    line.clock.advance(400_000)
    line.emit(fake, 1, DOWN)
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


def _read_in_a_helper(jd):
    """What a program does when it reads the button in a function: an object made, then dropped."""
    return jd.KeycapButton().is_pressed()


@pytest.mark.parametrize("when", ["before", "after", "both"])
def test_a_button_kept_hears_every_press_beside_those_of_a_helper_mock(jd, line, when):
    # Issue #929, review: a fifth object took the four others away, the one of the main
    # program too, which lost the presses made until its next call: one loop in three.
    fake = _keycap()
    line.plug(fake)
    main = jd.KeycapButton()
    assert main.get_presses() == 0
    for turn in range(20):
        if when != "after":
            _press(line, fake)
        assert _read_in_a_helper(jd) is False
        if when != "before":
            _press(line, fake)
        assert main.get_presses() == (2 if when == "both" else 1), turn


def test_buttons_made_in_a_loop_are_not_kept_mock(jd, line):
    # MicroPython tells nobody that an object is dropped: the bus takes away those that
    # made no call since two others came. Here five listeners at most; eight in any case.
    fake = _keycap()
    line.plug(fake)
    button = jd.KeycapButton()
    assert button.is_connected()
    most = 0
    for _ in range(50):
        _read_in_a_helper(jd)
        button.is_connected()
        most = max(most, len(jd._bus._handlers[(fake.id, 1)]))
    assert most == 5
    assert button in jd._bus._handlers[(fake.id, 1)]


def test_a_button_silent_while_others_are_made_hears_again_at_its_next_call_mock(jd, line):
    # The window left: an object that makes no call while others are made cannot be told
    # from a dropped one. It may be taken away, and listens again at its next call.
    fake = _keycap()
    line.plug(fake)
    main = jd.KeycapButton()
    assert main.get_presses() == 0
    for _ in range(6):
        _read_in_a_helper(jd)
    assert main not in jd._bus._handlers[(fake.id, 1)]  # as deaf as a dropped one
    _press(line, fake)  # lost for it
    assert main.get_presses() == 0
    _press(line, fake)
    assert (main.get_presses(), main.was_released()) == (1, True)


def test_a_press_of_the_module_left_is_not_one_of_the_new_module_mock(jd, line, clock):
    # Review of #929: two objects of one number; the first one moves their number to
    # another module. The second one still listened to the old module until its next
    # call, and told a press made there as one of the module it uses from that call on.
    aa, bb = _keycap("aa00000000000001"), _keycap("bb00000000000002")
    line.plug(aa)
    line.plug(bb)
    first, second = jd.KeycapButton(), jd.KeycapButton()
    assert (first.device_id(), second.device_id()) == ("aa00000000000001",) * 2
    line.unplug(aa)
    clock.advance(2_001_000)
    assert first.device_id() == "bb00000000000002"
    line.plug(aa)  # free now, and pressed
    _press(line, aa)
    jd._bus.poll()  # heard by the background listening, before the program calls
    assert (second.was_pressed(), second.was_released(), second.get_presses()) == (False, False, 0)
    assert second.device_id() == "bb00000000000002"
    _press(line, bb)
    assert (second.was_pressed(), second.was_released(), second.get_presses()) == (True, True, 1)


def test_a_press_waits_for_the_module_that_is_plugged_back_mock(jd, line, clock):
    # Only a move to another module forgets the events not read yet.
    fake = _keycap()
    line.plug(fake)
    button = jd.KeycapButton()
    assert button.is_connected()
    _press(line, fake)
    jd._bus.poll()
    line.unplug(fake)
    clock.advance(2_001_000)
    assert button.is_connected() is False
    line.plug(fake)
    assert (button.was_pressed(), button.was_released(), button.get_presses()) == (True, True, 1)


def test_a_press_of_the_module_gone_is_not_one_of_a_module_taken_later_mock(jd, line, clock):
    # The object saw its module gone (J01) before another one was plugged: the press of
    # the first one is not told on the second one either.
    aa, bb = _keycap("aa00000000000001"), _keycap("bb00000000000002")
    line.plug(aa)
    button = jd.KeycapButton()
    assert button.is_connected()
    _press(line, aa)
    jd._bus.poll()
    line.unplug(aa)
    clock.advance(2_001_000)
    assert button.is_pressed() is False  # J01
    line.plug(bb)
    assert button.device_id() == "bb00000000000002"
    assert (button.was_pressed(), button.was_released(), button.get_presses()) == (False, False, 0)
    _press(line, bb)
    assert (button.was_pressed(), button.was_released(), button.get_presses()) == (True, True, 1)
    assert list(jd._bus._handlers) == [(bb.id, 1)]
