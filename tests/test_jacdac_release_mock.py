"""Mock tests of release(): an object gives its module back (issue #929)."""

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
MAGNET = 0x12FE180F
ACCELEROMETER = 0x1F140409
LED = 0x1609D4F0
POWER = 0x1FA4C95A
DOWN, UP = 0x01, 0x02
SHAKE = 0x8B
A, B = "aa00000000000001", "bb00000000000002"
J01 = "[STeaMi] Keycap button: not on the Jacdac bus (J01)\n"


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


def _keycap(id_hex=A):
    return FakeJacdacDevice(id_hex, [BUTTON], {0x101: b"\x00\x00"})


def _press(line, device, index=1):
    line.emit(device, index, DOWN)
    line.emit(device, index, UP, b"\x8c\x00\x00\x00")


def _ring(id_hex=A):
    return FakeJacdacDevice(id_hex, [LED], {0x182: b"\x08\x00"})


def _accelerometer():
    forces = struct.pack("<3i", 0, 0, -(1 << 20))
    return FakeJacdacDevice(A, [ACCELEROMETER], {0x101: forces})


def test_one_button_is_chosen_again_at_each_turn_mock(jd, line, capsys):
    # The game of the issue: one button for all the players, each one in turn.
    fake = _keycap()
    line.plug(fake)
    bus = jd._bus
    at(line, 500, lambda: _press(line, fake))
    button = jd.KeycapButton.choose("Press your button")
    for turn in range(12):
        assert button.device_id() == A, turn
        _press(line, fake)
        assert button.get_presses() == 1, turn  # the game of this player
        assert len(bus._holders) == 1, turn
        button.release()
        assert (bus._holders, bus._handlers) == ({}, {}), turn
        at(line, 500, lambda: _press(line, fake))
        # A delay, so that a module still held fails the test and does not hang it.
        button = jd.KeycapButton.choose("Next player", timeout_ms=6000)
        assert button.get_presses() == 0, turn  # the choosing press is no press of the game
    assert capsys.readouterr().out == "Press your button\n" + "Next player\n" * 12  # no J04
    assert len(bus._handlers) == 1
    assert len(bus._counters) == 1


@pytest.mark.parametrize("held_ms", [60, 150, 400])
def test_the_press_that_ended_a_turn_does_not_choose_for_the_next_one_mock(
    jd, line, clock, held_ms
):
    # A press is sent three times, at 0, 20 and 120 ms: the copies that leave after
    # release() are not a gesture of the next player. choose() looks every 100 ms, so
    # the last copy is read 200 ms after the first. Held less than 120 ms, the release
    # of the button comes first and the counter alone drops the copy; held longer, only
    # the time tells the copy from a new press.
    fake = _keycap()
    line.plug(fake)
    at(line, 500, lambda: _press(line, fake))
    button = jd.KeycapButton.choose("Press your button")
    down = fake.event(1, DOWN)
    line.inject(down)
    assert button.was_pressed() is True
    button.release()
    at(line, 20, lambda: line.inject(down))
    at(line, 120, lambda: line.inject(down))
    at(line, held_ms, lambda: line.emit(fake, 1, UP, b"\x8c\x00\x00\x00"))
    start = clock.ticks_ms()
    button = jd.KeycapButton.choose("Next player", timeout_ms=1000)
    assert clock.ticks_ms() - start >= 1000
    assert button.is_connected() is False
    at(line, 300, lambda: line.emit(fake, 1, DOWN))
    assert jd.KeycapButton.choose("Next player", timeout_ms=6000).device_id() == A


def test_a_late_copy_is_no_press_after_release_mock(jd, line, clock):
    fake = _keycap()
    line.plug(fake)
    button = jd.KeycapButton()
    assert button.is_connected()
    down = fake.event(1, DOWN)
    line.inject(down)
    assert button.get_presses() == 1
    button.release()
    assert button.is_connected()  # it listens again
    clock.advance(120_000)
    line.inject(down)  # the last copy of the press told before
    assert button.get_presses() == 0
    clock.advance(100_000)
    line.emit(fake, 1, DOWN)
    assert button.get_presses() == 1


def test_any_event_is_new_long_after_release_mock(jd, line, clock):
    # The counter kept for the late copies must not hide what the module tells later.
    fake = _keycap()
    line.plug(fake)
    button = jd.KeycapButton()
    assert button.is_connected()
    line.emit(fake, 1, DOWN)
    assert button.get_presses() == 1
    button.release()
    clock.advance(400_000)
    assert button.is_connected()
    fake.counter -= 1  # as if it had counted 128 events meanwhile: the same counter again
    line.emit(fake, 1, DOWN)
    assert button.get_presses() == 1


def test_release_frees_the_module_at_once_mock(jd, line, capsys):
    fake = _keycap()
    line.plug(fake)
    at(line, 500, lambda: _press(line, fake))
    chosen = jd.KeycapButton.choose("Press")
    other = jd.KeycapButton()
    assert other.is_connected() is False  # held by the chosen object
    chosen.release()
    assert other.is_connected() is True
    assert jd._bus._holders == {(jd.KeycapButton, 0): fake.id}
    assert capsys.readouterr().out == "Press\n" + J01


def test_a_numbered_object_binds_again_as_a_new_one_mock(jd, line, capsys):
    aa, bb = _keycap(A), _keycap(B)
    line.plug(aa)
    line.plug(bb)
    button = jd.KeycapButton(1)
    assert button.device_id() == B
    out = capsys.readouterr().out
    assert out.count("(J02)") == 1
    _press(line, bb)
    jd._bus.poll()
    button.release()
    assert (jd._bus._holders, jd._bus._handlers) == ({}, {})
    # What it heard before is forgotten; its number designates the same module.
    assert (button.was_pressed(), button.was_released(), button.get_presses()) == (False, False, 0)
    assert button.device_id() == B
    assert capsys.readouterr().out == out  # told as to a new object
    clock = line.clock
    clock.advance(250_000)
    _press(line, bb)
    assert button.get_presses() == 1


def test_a_numbered_object_takes_its_number_not_the_first_free_one_mock(jd, line):
    # Not as an object that lost its module, which takes any free one.
    aa, bb = _keycap(A), _keycap(B)
    line.plug(aa)
    line.plug(bb)
    second = jd.KeycapButton(1)
    assert second.device_id() == B
    second.release()
    line.unplug(bb)
    line.clock.advance(2_001_000)
    assert second.is_connected() is False  # no second button: not the first one
    assert jd._bus._holders == {}


def test_a_chosen_object_stays_without_module_after_release_mock(jd, line, capsys):
    aa, bb = _keycap(A), _keycap(B)
    line.plug(aa)
    line.plug(bb)
    at(line, 500, lambda: _press(line, aa))
    button = jd.KeycapButton.choose("Press")
    _press(line, aa)
    jd._bus.poll()
    button.release()
    for _ in range(3):
        assert button.is_connected() is False  # neither its old module nor the free one
        assert button.is_pressed() is False
        assert (button.was_pressed(), button.was_released()) == (False, False)
        assert button.get_presses() == 0
        assert button.device_id() is None
    assert capsys.readouterr().out == "Press\n" + J01
    assert (jd._bus._holders, jd._bus._handlers) == ({}, {})


def test_release_of_an_object_never_bound_or_twice_is_harmless_mock(jd, line, capsys):
    never = jd.KeycapButton()
    never.release()
    never.release()
    fake = _keycap()
    line.plug(fake)
    button = jd.KeycapButton()
    assert button.is_connected()
    button.release()
    button.release()
    assert (jd._bus._holders, jd._bus._handlers) == ({}, {})
    assert never.is_connected() is True
    timed_out = jd.KeycapButton.choose("Press", timeout_ms=300)
    timed_out.release()
    assert timed_out.is_connected() is False
    assert never.device_id() == A
    assert capsys.readouterr().out.count("(J0") == 1  # the J01 of the timed out one


def test_release_of_an_object_never_bound_leaves_the_module_of_its_number_mock(jd, line, capsys):
    # It has nothing to give back: the object of the same number that holds a module
    # keeps it, and another choose() does not take it.
    fake = _keycap()
    line.plug(fake)
    game = jd.KeycapButton()
    assert game.is_connected()
    never = jd.KeycapButton()
    never.release()
    assert jd._bus._holders == {(jd.KeycapButton, 0): fake.id}
    at(line, 300, lambda: _press(line, fake))
    chosen = jd.KeycapButton.choose("Press", timeout_ms=600)
    assert chosen.is_connected() is False  # held by the object of the game
    assert game.device_id() == A
    assert capsys.readouterr().out.count("(J0") == 1  # the J01 of the chosen one


def test_release_of_an_object_never_bound_does_not_start_the_bus_mock(jd, line):
    jd._bus = None
    started = []
    jd.get_bus = lambda: started.append(1)
    for name in ("KeycapButton", "RotaryButton", "MagnetSensor", "Accelerometer"):
        getattr(jd, name)().release()
    for name in ("PowerModule", "RgbRing", "Slider"):
        getattr(jd, name)().release()
    assert started == []


def test_release_of_an_unplugged_module_leaves_no_holder_mock(jd, line, clock):
    fake = _keycap()
    line.plug(fake)
    button = jd.KeycapButton()
    assert button.is_connected()
    line.unplug(fake)
    clock.advance(2_001_000)
    assert button.is_connected() is False
    assert jd._bus._holders == {(jd.KeycapButton, 0): fake.id}  # kept for it
    button.release()
    assert (jd._bus._holders, jd._bus._handlers) == ({}, {})


def test_the_other_object_of_the_number_binds_the_module_again_mock(jd, line, capsys):
    # Two objects of one number share the module: one gives it back, the number of the
    # other one still designates it. With the first button free, not to take it.
    aa, bb = _keycap(A), _keycap(B)
    line.plug(aa)
    line.plug(bb)
    first, second = jd.KeycapButton(1), jd.KeycapButton(1)
    assert (first.device_id(), second.device_id()) == (B, B)
    capsys.readouterr()
    _press(line, bb)
    jd._bus.poll()
    first.release()
    assert jd._bus._holders == {}
    assert list(jd._bus._handlers[(bb.id, 1)]) == [second]
    assert second.device_id() == B
    assert jd._bus._holders == {(jd.KeycapButton, 1): bb.id}
    assert second.get_presses() == 1  # it never left: what it heard is kept
    assert capsys.readouterr().out == ""
    assert first.get_presses() == 0
    assert capsys.readouterr().out.count("(J02)") == 1  # the one released: as a new object
    _press(line, bb)
    assert (first.get_presses(), second.get_presses()) == (1, 1)  # shared again


def test_the_other_object_loses_the_module_chosen_meanwhile_mock(jd, line):
    # The module is free at once: another choose() may take it before the other object
    # of the number makes a call.
    fake = _keycap()
    line.plug(fake)
    first, second = jd.KeycapButton(), jd.KeycapButton()
    assert first.is_connected() and second.is_connected()
    first.release()
    at(line, 500, lambda: _press(line, fake))
    chosen = jd.KeycapButton.choose("Press", timeout_ms=6000)
    assert chosen.device_id() == A
    assert second.is_connected() is False


def test_the_other_object_takes_a_free_module_not_the_one_chosen_meanwhile_mock(jd, line):
    # Its old module is on the bus, but held by the chosen object: it is a lost object.
    aa, bb = _keycap(A), _keycap(B)
    line.plug(aa)
    line.plug(bb)
    first, second = jd.KeycapButton(), jd.KeycapButton()
    assert (first.device_id(), second.device_id()) == (A, A)
    first.release()
    at(line, 500, lambda: _press(line, aa))
    chosen = jd.KeycapButton.choose("Press", timeout_ms=6000)
    assert (chosen.device_id(), second.device_id()) == (A, B)
    assert jd._bus._holders == {(jd.KeycapButton, -1): aa.id, (jd.KeycapButton, 0): bb.id}


def _rotary():
    return FakeJacdacDevice(
        A, [ROTARY, BUTTON], {(1, 0x101): b"\x00" * 4, (2, 0x101): b"\x00\x00"}
    )


def _magnet():
    return FakeJacdacDevice(A, [MAGNET], {0x101: b"\x00\x00"})


def _slider():
    return FakeJacdacDevice(A, [POTENTIOMETER], {0x101: b"\x00\x80"})


def _power():
    return FakeJacdacDevice(A, [POWER], {0x181: b"\x01"})


@pytest.mark.parametrize(
    ("name", "make", "listens"),
    [
        ("KeycapButton", _keycap, True),
        ("RotaryButton", _rotary, True),
        ("MagnetSensor", _magnet, True),
        ("Accelerometer", _accelerometer, True),
        ("RgbRing", _ring, False),
        ("Slider", _slider, False),
        ("PowerModule", _power, True),
    ],
)
def test_every_kind_gives_its_module_back_mock(jd, line, name, make, listens):
    fake = make()
    line.plug(fake)
    cls = getattr(jd, name)
    module = cls()
    assert module.is_connected()
    if name == "PowerModule":
        module.status()  # it listens from its first look at the channels
    assert len(jd._bus._handlers) == listens
    module.release()
    assert (jd._bus._holders, jd._bus._handlers) == ({}, {})
    other = cls()
    assert other.device_id() == A  # free for another object
    other.release()
    assert module.device_id() == A  # and for itself, at its next call
    module.release()
    assert (jd._bus._holders, jd._bus._handlers) == ({}, {})


def test_a_released_rotary_button_forgets_its_presses_mock(jd, line):
    fake = _rotary()
    line.plug(fake)
    knob = jd.RotaryButton()
    assert knob.is_connected()
    _press(line, fake, 2)
    jd._bus.poll()
    knob.release()
    assert (knob.was_pressed(), knob.was_released(), knob.get_presses()) == (False, False, 0)


def test_a_released_magnet_sensor_forgets_the_magnet_mock(jd, line):
    fake = _magnet()
    line.plug(fake)
    sensor = jd.MagnetSensor()
    assert sensor.is_detected() is False
    line.emit(fake, 1, 0x01)
    jd._bus.poll()
    sensor.release()
    assert (sensor.was_detected(), sensor.is_detected()) == (False, False)  # the strength read


def test_a_released_accelerometer_forgets_the_gestures_mock(jd, line):
    fake = _accelerometer()
    line.plug(fake)
    sensor = jd.Accelerometer()
    assert sensor.was_gesture("shake") is False
    line.emit(fake, 1, SHAKE)
    jd._bus.poll()
    sensor.release()
    assert sensor.was_gesture("shake") is False
    line.clock.advance(250_000)
    line.emit(fake, 1, SHAKE)
    assert sensor.was_gesture("shake") is True


def test_a_released_power_module_forgets_the_overload_of_both_channels_mock(jd, line):
    fakes = _power(), FakeJacdacDevice(B, [POWER], {0x181: b"\x01"})
    for fake in fakes:
        line.plug(fake)
    power = jd.PowerModule()
    assert power.was_overloaded() is False
    assert len(jd._bus._handlers) == 2
    line.emit(fakes[1], 1, 0x03, b"\x02")
    jd._bus.poll()
    power.release()
    assert (jd._bus._holders, jd._bus._handlers) == ({}, {})
    line.emit(fakes[0], 1, 0x03, b"\x02")  # nobody listens
    assert power.was_overloaded() is False
    line.emit(fakes[1], 1, 0x03, b"\x02")
    assert power.was_overloaded() is True


def _caps(fake):
    return [payload[0] for index, reg, payload in fake.writes if (index, reg) == (1, 0x07)]


def test_a_released_ring_keeps_its_part_of_the_current_mock(jd, line):
    # The ring is still on the bus, maybe lit: its part is not given to the other one.
    aa, bb = _ring(A), _ring(B)
    line.plug(aa)
    line.plug(bb)
    first, second = jd.RgbRing(0), jd.RgbRing(1)
    first.fill((255, 0, 0))
    second.fill((255, 0, 0))
    assert (_caps(aa)[-1], _caps(bb)[-1]) == (30, 30)
    first.release()
    second.fill((0, 255, 0))
    assert (_caps(aa)[-1], _caps(bb)[-1]) == (30, 30)
    assert jd._bus._holders == {(jd.RgbRing, 1): bb.id}


@pytest.mark.parametrize(
    ("name", "make", "code", "payload", "heard"),
    [
        ("KeycapButton", _keycap, DOWN, b"", lambda module: module.was_pressed()),
        ("MagnetSensor", _magnet, 0x01, b"", lambda module: module.was_detected()),
        ("Accelerometer", _accelerometer, SHAKE, b"", lambda module: module.was_gesture("shake")),
        ("PowerModule", _power, 0x03, b"\x02", lambda module: module.was_overloaded()),
    ],
)
def test_a_copy_that_leaves_after_release_is_no_event_of_any_kind_mock(
    jd, line, clock, name, make, code, payload, heard
):
    # The second copy leaves 20 ms after the event: the object that listens again by
    # then must not take it for a new one.
    fake = make()
    line.plug(fake)
    module = getattr(jd, name)()
    assert heard(module) is False  # it listens
    event = fake.event(1, code, payload)
    line.inject(event)
    assert heard(module) is True
    line.inject(event)
    assert heard(module) is False  # the counter is known
    module.release()
    assert heard(module) is False  # it listens again
    clock.advance(20_000)
    line.inject(event)
    assert heard(module) is False
    line.emit(fake, 1, code, payload)
    assert heard(module) is True
