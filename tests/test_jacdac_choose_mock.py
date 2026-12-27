"""Mock tests of choose(): binding a button or a slider by touching it."""

import struct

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
POTENTIOMETER = 0x1F274746
DOWN, UP = 0x01, 0x02
A, B = "aa00000000000001", "bb00000000000002"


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


def at(line, ms, action):
    """Run `action` once the line's clock reaches `ms` after now (a gesture)."""
    when = line.clock.ticks_ms() + ms
    tick = line.tick

    def ticked():
        nonlocal when
        if when is not None and line.clock.ticks_ms() >= when:
            when = None
            action()
        tick()

    line.tick = ticked


def _keycap(id_hex):
    return FakeJacdacDevice(id_hex, [BUTTON], {0x101: b"\x00\x00"})


def _press(line, device, index=1):
    def action():
        line.emit(device, index, DOWN)
        line.emit(device, index, UP, b"\x8c\x00\x00\x00")

    return action


def test_choose_prints_the_text_and_waits_for_a_press_mock(jd, line, capsys):
    aa, bb = _keycap(A), _keycap(B)
    line.plug(aa)
    line.plug(bb)
    at(line, 1000, _press(line, bb))
    left = jd.KeycapButton.choose("Appuie sur le bouton gauche")
    assert left.device_id() == B
    out = capsys.readouterr().out
    assert out == "Appuie sur le bouton gauche\n"  # no J01 nor J02


def test_choose_waits_even_with_one_module_mock(jd, line, clock):
    line.plug(_keycap(A))
    start = clock.ticks_ms()
    button = jd.KeycapButton.choose("Appuie", timeout_ms=3000)
    assert clock.ticks_ms() - start >= 3000
    assert button.is_connected() is False


def test_second_choose_skips_the_taken_button_mock(jd, line):
    aa, bb = _keycap(A), _keycap(B)
    line.plug(aa)
    line.plug(bb)
    at(line, 500, _press(line, aa))
    left = jd.KeycapButton.choose("gauche")
    at(line, 500, _press(line, aa))
    at(line, 1500, _press(line, bb))
    right = jd.KeycapButton.choose("droite")
    assert (left.device_id(), right.device_id()) == (A, B)


def test_late_repeat_of_the_choosing_press_mock(jd, line):
    aa = _keycap(A)
    line.plug(aa)
    down = aa.event(1, DOWN)
    at(line, 500, lambda: line.inject(down))
    button = jd.KeycapButton.choose("gauche")
    line.inject(down)  # a repeat of the choosing press, after choose() returned
    assert button.get_presses() == 0
    _press(line, aa)()
    assert button.get_presses() == 1


def test_choose_reminds_every_5s_mock(jd, capsys):
    jd.KeycapButton.choose("Appuie", timeout_ms=12000)
    out = capsys.readouterr().out
    assert out.count("[STeaMi] Keycap button: no free one on the Jacdac bus (J04)\n") == 2


def test_timed_out_object_stays_missing_mock(jd, line, capsys):
    button = jd.KeycapButton.choose("Appuie", timeout_ms=1000)
    line.plug(_keycap(A))
    for _ in range(3):
        assert button.is_connected() is False
    assert capsys.readouterr().out.count("(J01)") == 1


def test_choose_slider_by_moving_it_mock(jd, line):
    still = FakeJacdacDevice(A, [POTENTIOMETER], {0x101: b"\x00\x80"})
    moved = FakeJacdacDevice(B, [POTENTIOMETER], {0x101: b"\x00\x80"})
    line.plug(still)
    line.plug(moved)

    def jitter():
        still.registers[(1, 0x101)] = b"\x00\x81"  # 0.4 point: not a move

    def move():
        moved.registers[(1, 0x101)] = b"\x00\xa0"  # 12.5 points

    at(line, 500, jitter)
    at(line, 1000, move)
    assert jd.Slider.choose("Bouge le curseur").device_id() == B


def test_choose_rotary_by_turning_it_mock(jd, line):
    registers = {(1, 0x101): struct.pack("<i", 0), (2, 0x101): b"\x00\x00"}
    one = FakeJacdacDevice(A, [ROTARY, BUTTON], dict(registers))
    two = FakeJacdacDevice(B, [ROTARY, BUTTON], dict(registers))
    line.plug(one)
    line.plug(two)

    def turn():
        two.registers[(1, 0x101)] = struct.pack("<i", -1)

    at(line, 800, turn)
    assert jd.RotaryButton.choose("Tourne").device_id() == B


def test_choose_rotary_by_pressing_it_mock(jd, line):
    registers = {(1, 0x101): struct.pack("<i", 0), (2, 0x101): b"\x00\x00"}
    one = FakeJacdacDevice(A, [ROTARY, BUTTON], dict(registers))
    line.plug(one)
    at(line, 800, _press(line, one, index=2))
    assert jd.RotaryButton.choose("Appuie").device_id() == A


def _rotary(position, **kwargs):
    registers = {(1, 0x101): struct.pack("<i", position), (2, 0x101): b"\x00\x00"}
    return FakeJacdacDevice(A, [ROTARY, BUTTON], registers, **kwargs)


def _restart(line, device):
    def action():
        device.restarts = 1
        device.registers[(1, 0x101)] = struct.pack("<i", 0)  # counted from 0 again
        line.announce_all()

    return action


def test_rotary_that_restarts_is_not_taken_for_a_turn_mock(jd, line):
    # Issue #929: a new Device of the same id, and a position back to 0, are no gesture.
    one = _rotary(7, restarts=5)
    line.plug(one)
    at(line, 800, _restart(line, one))
    knob = jd.RotaryButton.choose("Tourne", timeout_ms=2000)
    assert knob.is_connected() is False
    assert jd._bus._handlers == {}  # the listener of its button went with the others


def test_rotary_turned_after_a_restart_is_chosen_mock(jd, line, clock):
    one = _rotary(7, restarts=5)
    line.plug(one)
    at(line, 800, _restart(line, one))

    def turn():
        one.registers[(1, 0x101)] = struct.pack("<i", 1)

    at(line, 1600, turn)
    start = clock.ticks_ms()
    assert jd.RotaryButton.choose("Tourne", timeout_ms=3000).device_id() == A
    assert clock.ticks_ms() - start >= 1600


def test_rotary_pressed_after_a_restart_is_chosen_mock(jd, line):
    one = _rotary(7, restarts=5)
    line.plug(one)
    at(line, 800, _restart(line, one))

    def press():
        one.counter = 0
        _press(line, one, index=2)()

    at(line, 1600, press)
    knob = jd.RotaryButton.choose("Appuie", timeout_ms=3000)
    assert knob.device_id() == A
    assert list(jd._bus._handlers[bytes.fromhex(A), 2]) == [knob]


class _RestartsWhenAsked(FakeJacdacDevice):
    """Restarts just as its position is asked: the announce comes with the answer."""

    armed = False

    def handle(self, data):
        if not self.armed or bytes(data[13:16]) != b"\x01\x01\x11":
            return super().handle(data)
        self.armed = False
        self.restarts = 1
        self.registers[(1, 0x101)] = struct.pack("<i", 0)
        return [self.announce(), *super().handle(data)]


def test_rotary_that_restarts_while_asked_is_not_taken_for_a_turn_mock(jd, line):
    registers = {(1, 0x101): struct.pack("<i", 7), (2, 0x101): b"\x00\x00"}
    one = _RestartsWhenAsked(A, [ROTARY, BUTTON], registers, restarts=5)
    line.plug(one)

    def arm():
        one.armed = True

    at(line, 800, arm)
    assert jd.RotaryButton.choose("Tourne", timeout_ms=2000).is_connected() is False
    assert one.armed is False


def test_keycap_choose_ignores_a_rotary_button_mock(jd, line):
    registers = {(1, 0x101): struct.pack("<i", 0), (2, 0x101): b"\x00\x00"}
    rotary = FakeJacdacDevice(B, [ROTARY, BUTTON], registers)
    aa = _keycap(A)
    line.plug(rotary)
    line.plug(aa)
    at(line, 500, _press(line, rotary, index=2))
    at(line, 1000, _press(line, aa))
    assert jd.KeycapButton.choose("Appuie").device_id() == A


def test_chosen_object_survives_a_restart_mock(jd, line):
    aa = FakeJacdacDevice(A, [BUTTON], {0x101: b"\x00\x00"}, restarts=5)
    line.plug(aa)
    at(line, 500, _press(line, aa))
    button = jd.KeycapButton.choose("Appuie")
    aa.restarts = 1
    aa.counter = 0
    line.announce_all()
    assert button.device_id() == A
    _press(line, aa)()
    assert button.get_presses() == 1


def test_temporary_listeners_are_removed_mock(jd, line):
    aa, bb = _keycap(A), _keycap(B)
    line.plug(aa)
    line.plug(bb)
    at(line, 500, _press(line, aa))
    jd.KeycapButton.choose("Appuie")
    assert list(jd._bus._handlers) == [(bytes.fromhex(A), 1)]  # the chosen object's own


def test_the_listener_of_the_chosen_button_is_removed_too_mock(jd, line):
    # Issue #929: several listeners hear a service, so the one of choose() no longer goes
    # when the object subscribes. The event counter stays: see the late repeat above.
    aa = _keycap(A)
    line.plug(aa)
    at(line, 500, lambda: line.emit(aa, 1, DOWN))
    button = jd.KeycapButton.choose("Appuie")
    key = (bytes.fromhex(A), 1)
    assert list(jd._bus._handlers[key]) == [button]
    assert jd._bus._counters[key][0] == 0x8101  # counter 1, code down


def test_a_chosen_button_gone_before_it_binds_leaves_no_listener_mock(jd, line, clock):
    aa = _keycap(A)
    line.plug(aa)

    def press_then_unplug():
        line.emit(aa, 1, DOWN)
        jd._bus.poll()
        line.unplug(aa)
        clock.advance(2_500_000)

    at(line, 500, press_then_unplug)
    button = jd.KeycapButton.choose("Appuie")
    assert button.is_connected() is False
    assert (jd._bus._handlers, jd._bus._counters) == ({}, {})


def test_replugged_chosen_button_is_not_chosen_again_mock(jd, line, clock):
    # Review finding 4: a chosen button unplugged for more than 2 s stays its object's.
    aa, bb = _keycap(A), _keycap(B)
    line.plug(aa)
    line.plug(bb)
    at(line, 500, _press(line, aa))
    left = jd.KeycapButton.choose("gauche")
    line.unplug(aa)
    clock.advance(2_500_000)
    jd._bus.poll()
    line.plug(aa)
    at(line, 500, _press(line, aa))
    at(line, 1500, _press(line, bb))
    right = jd.KeycapButton.choose("droite")
    assert (left.device_id(), right.device_id()) == (A, B)
    _press(line, aa)()
    _press(line, bb)()
    # left also heard the press on A made during the second choose(): A is its button.
    assert (left.get_presses(), right.get_presses()) == (2, 1)


def test_release_of_the_choosing_press_is_not_counted_mock(jd, line):
    # Issue #776: the up event comes after choose() returned, with a new counter.
    aa = _keycap(A)
    line.plug(aa)
    at(line, 500, lambda: line.emit(aa, 1, DOWN))
    button = jd.KeycapButton.choose("gauche")
    line.emit(aa, 1, UP)
    assert button.was_released() is False
    _press(line, aa)()
    assert button.was_released() is True


def test_release_counts_when_the_choosing_one_was_lost_mock(jd, line):
    aa = _keycap(A)
    line.plug(aa)
    at(line, 500, lambda: line.emit(aa, 1, DOWN))
    button = jd.KeycapButton.choose("gauche")
    _press(line, aa)()  # the next press: its release is counted
    assert button.was_released() is True


def test_repeat_heard_while_choose_binds_mock(jd, line):
    # Issue #776: the background listening may run before choose() returns.
    aa = _keycap(A)
    line.plug(aa)
    down = aa.event(1, DOWN)
    at(line, 500, lambda: line.inject(down))
    buttons = __import__("jacdac_keycapbutton")
    configure = buttons._Presses._configure

    def configure_then_hear(self):
        configure(self)
        line.inject(down)
        jd._bus.poll()

    buttons._Presses._configure = configure_then_hear
    button = jd.KeycapButton.choose("gauche")
    assert button.get_presses() == 0
    assert button.was_pressed() is False


def test_ctrl_c_removes_the_temporary_listeners_mock(jd, line):
    # Issue #776: the subscriptions of choose() stayed after a Ctrl-C.
    line.plug(_keycap(A))
    line.plug(_keycap(B))

    def ctrl_c():
        raise KeyboardInterrupt

    at(line, 500, ctrl_c)
    with pytest.raises(KeyboardInterrupt):
        jd.KeycapButton.choose("Appuie")
    assert jd._bus._handlers == {}


def test_ctrl_c_after_the_press_removes_the_listeners_too_mock(jd, line):
    # The press is heard, but Ctrl-C comes before the object is bound to the module.
    keycap = _keycap(A)
    line.plug(keycap)

    def press_then_ctrl_c():
        _press(line, keycap)()
        jd._bus.poll()
        raise KeyboardInterrupt

    at(line, 500, press_then_ctrl_c)
    with pytest.raises(KeyboardInterrupt):
        jd.KeycapButton.choose("Appuie")
    assert jd._bus._handlers == {}


def test_ctrl_c_while_the_chosen_object_binds_leaves_no_listener_mock(jd, line):
    # The press is heard and the module is chosen, but Ctrl-C comes while the object is
    # configured (0.2 s and more for a sensor): the listener of choose() must go too.
    keycap = _keycap(A)
    line.plug(keycap)
    at(line, 500, _press(line, keycap))
    buttons = __import__("jacdac_keycapbutton")

    def interrupted(self):
        raise KeyboardInterrupt

    buttons._Presses._configure = interrupted
    with pytest.raises(KeyboardInterrupt):
        jd.KeycapButton.choose("Appuie")
    assert jd._bus._handlers == {}
