"""Mock tests of the Jacdac bus: sending, receiving, device table, registers, events."""

import random

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    FakeTxPin,
    cleanup_jacdac,
    load_jacdac,
)

RING = "2bb90c00943aa9036cc36b98080000003f070200f0d40916"
LIGHT = "11990c00e031165675cb77ef080000001f0300001c9adc17"
SHUTDOWN = "1559 0405 5ac9a41f aaaaaaaa 003d8000"
LED = 0x1609D4F0
LIGHT_LEVEL = 0x17DC9A1C


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def jd(clock):
    module = load_jacdac(clock=clock)
    yield module
    cleanup_jacdac()


@pytest.fixture
def line(clock):
    return FakeLine(clock)


@pytest.fixture
def bus(jd, line):
    return jd.Bus(line.stm32_port())


def _writes(line):
    return [entry[1] for entry in line.log if entry[0] == "write"]


def test_send_drives_the_line_in_order_mock(jd, bus, line):
    bus.send(bytes.fromhex("943aa9036cc36b98"), 1, 0x2001, b"\x20")
    frame = _writes(line)[0]
    assert frame == jd.pack_frame(
        bytes.fromhex("943aa9036cc36b98"), jd.CMD_FLAG, 1, 0x2001, b"\x20"
    )
    # Interrupts off from the break to the release: fewer KittenBot module
    # restarts under board traffic (bench, issue #784).
    assert line.log == [
        ("disable_irq",),
        ("start", 100),  # the line is watched, then at once the break, in one native call
        ("sendbreak",),
        ("pause", 53, 0),
        ("write", frame),
        ("pause", 12, 0x3000),  # PB6 leaves the UART: low output
        ("init", FakeTxPin.ALT_OPEN_DRAIN, FakeTxPin.PULL_UP, None, FakeTxPin.AF7_USART1),
        ("enable_irq", 0x5A),
    ]


def test_poll_fills_the_table_from_bench_announces_mock(bus, line):
    line.inject(bytes.fromhex(RING))
    line.inject(bytes.fromhex(LIGHT))
    bus.poll()
    ring, light = bus.devices()
    assert (ring.id.hex(), ring.services, ring.restarts) == ("943aa9036cc36b98", (LED,), 15)
    assert (light.id.hex(), light.services, light.restarts) == (
        "e031165675cb77ef",
        (LIGHT_LEVEL,),
        15,
    )
    assert ring.index_of(LED) == 1
    assert ring.index_of(LIGHT_LEVEL) == -1


def test_frame_split_across_polls_is_kept_mock(bus, line):
    data = bytes.fromhex(RING)
    line.inject(data[:10])
    bus.poll()
    assert bus.devices() == []
    line.inject(data[10:], break_byte=False)
    bus.poll()
    assert [d.id.hex() for d in bus.devices()] == ["943aa9036cc36b98"]


def test_noise_and_bad_crc_are_skipped_mock(bus, line):
    rng = random.Random(770)
    line.inject(bytes(rng.randrange(256) for _ in range(500)))
    flipped = bytearray.fromhex(RING)
    flipped[20] ^= 1
    line.inject(bytes(flipped))
    line.inject(bytes.fromhex(LIGHT))
    for _ in range(3):
        bus.poll()
    assert [d.id.hex() for d in bus.devices()] == ["e031165675cb77ef"]


def test_receive_buffer_stays_bounded_mock(bus, line):
    rng = random.Random(771)
    for _ in range(100):
        line.inject(bytes(rng.randrange(256) for _ in range(100)), break_byte=False)
        bus.poll()
    assert len(bus._port._rx) <= 512


def test_own_echo_is_not_an_announce_mock(bus, line):
    bus.send(bytes.fromhex("0102030405060708"), 0, 0x0000, bytes(8))
    bus.poll()
    assert bus.devices() == []


def test_power_shutdown_frame_is_ignored_mock(bus, line):
    line.inject(bytes.fromhex(SHUTDOWN.replace(" ", "")))
    line.inject(bytes.fromhex(LIGHT))
    bus.poll()
    assert [d.id.hex() for d in bus.devices()] == ["e031165675cb77ef"]
    assert _writes(line) == []


def test_device_gone_after_2_s_mock(bus, line, clock):
    light = FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL])
    line.plug(light)
    bus.poll()
    assert len(bus.devices()) == 1
    line.unplug(light)
    clock.advance(2_001_000)
    bus.poll()
    assert bus.devices() == []


def test_device_kept_while_it_announces_mock(bus, line, clock):
    line.plug(FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL]))
    for _ in range(10):
        clock.advance(500_000)
        bus.poll()
    assert len(bus.devices()) == 1


def test_start_broadcasts_services_and_waits_mock(jd, bus, line, clock):
    ring = FakeJacdacDevice("943aa9036cc36b98", [LED], answers_services=True)
    line.devices.append(ring)
    ring.last_announce = clock.ticks_ms()  # announced just before: next one in 500 ms
    t0 = clock.ticks_ms()
    bus.start()
    [frame] = _writes(line)
    assert frame == jd.pack_frame(bytes(4) + b"\xaa" * 4, 0x05, 0x3D, 0x0000)
    assert [d.id.hex() for d in bus.devices()] == ["943aa9036cc36b98"]
    assert clock.ticks_ms() - t0 >= jd.DISCOVERY_MS == 600


def _plugged(bus, line, device):
    line.plug(device)
    bus.poll()
    return next(d for d in bus.devices() if d.id == device.id)


def test_get_returns_the_report_mock(bus, line):
    light = _plugged(
        bus, line, FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], {0x101: b"\x00\x80"})
    )
    assert bus.get(light, 1, 0x101) == b"\x00\x80"


def _gets(line, reg):
    """GET frames of a register the board wrote."""
    return [f for f in _writes(line) if (f[14] | f[15] << 8) == 0x1000 | reg]


def test_get_reuses_a_reply_younger_than_50_ms_mock(bus, line, clock):
    fake = FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], {0x101: b"\x00\x80"})
    light = _plugged(bus, line, fake)
    assert bus.get(light, 1, 0x101) == b"\x00\x80"
    fake.registers[(1, 0x101)] = b"\x00\x40"
    clock.advance(49_000)
    assert bus.get(light, 1, 0x101) == b"\x00\x80"
    assert len(_gets(line, 0x101)) == 1


def test_get_asks_again_after_50_ms_mock(bus, line, clock):
    fake = FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], {0x101: b"\x00\x80"})
    light = _plugged(bus, line, fake)
    bus.get(light, 1, 0x101)
    fake.registers[(1, 0x101)] = b"\x00\x40"
    clock.advance(50_000)
    assert bus.get(light, 1, 0x101) == b"\x00\x40"
    assert len(_gets(line, 0x101)) == 2


def _wrapped_diff(a, b):
    """ticks_diff() of MicroPython: the ticks wrap every 2^30 ms, 12.4 days."""
    return ((a - b + (1 << 29)) & ((1 << 30) - 1)) - (1 << 29)


@pytest.mark.parametrize("days", [5, 7, 12])
def test_a_value_read_days_ago_is_asked_again_mock(jd, bus, line, clock, monkeypatch, days):
    # Issue #976: after 6.2 days its age is negative.
    monkeypatch.setattr(jd, "ticks_diff", _wrapped_diff)
    fake = FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], {0x101: b"\x00\x80"})
    light = _plugged(bus, line, fake)
    bus.get(light, 1, 0x101)
    fake.registers[(1, 0x101)] = b"\x00\x40"
    clock.us += days * 86_400_000_000
    assert bus.get(light, 1, 0x101) == b"\x00\x40"


def test_an_event_days_after_the_last_one_is_no_copy_mock(jd, bus, line, clock, monkeypatch):
    monkeypatch.setattr(jd, "ticks_diff", _wrapped_diff)
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263], restarts=5)
    _plugged(bus, line, fake)
    seen, down = _down_heard(bus, line, fake)
    _restarted(fake)
    line.inject(fake.announce())
    bus.poll()
    clock.us += 7 * 86_400_000_000
    line.inject(down)  # the first press since the restart: the same counter and code
    bus.poll()
    assert seen == [0x01, 0x01]


def test_get_keeps_registers_apart_mock(bus, line):
    fake = FakeJacdacDevice(
        "e031165675cb77ef", [LIGHT_LEVEL], {0x101: b"\x00\x80", 0x105: b"\x10\x00"}
    )
    light = _plugged(bus, line, fake)
    assert bus.get(light, 1, 0x101) == b"\x00\x80"
    assert bus.get(light, 1, 0x105) == b"\x10\x00"


def test_get_without_reply_is_not_kept_mock(bus, line):
    silent = FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], {0x101: b"\x00\x80"})
    light = _plugged(bus, line, silent)
    silent.silent = True
    assert bus.get(light, 1, 0x101) is None
    silent.silent = False
    assert bus.get(light, 1, 0x101) == b"\x00\x80"


def test_set_forgets_the_kept_reply_mock(bus, line):
    fake = FakeJacdacDevice("943aa9036cc36b98", [LED], {0x01: b"\x10"})
    ring = _plugged(bus, line, fake)
    assert bus.get(ring, 1, 0x01) == b"\x10"
    assert bus.set(ring, 1, 0x01, b"\x1a") is True
    assert bus.get(ring, 1, 0x01) == b"\x1a"


def test_restart_of_a_module_leaves_the_kept_replies_of_the_others_mock(bus, line):
    first = FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], {0x101: b"\x00\x80"})
    second = FakeJacdacDevice("943aa9036cc36b98", [LED], {0x01: b"\x10"}, restarts=5)
    light = _plugged(bus, line, first)
    ring = _plugged(bus, line, second)
    assert (bus.get(light, 1, 0x101), bus.get(ring, 1, 0x01)) == (b"\x00\x80", b"\x10")
    first.registers[(1, 0x101)] = b"\x00\x40"
    second.registers[(1, 0x01)] = b"\x20"
    second.restarts = 1
    line.inject(second.announce())
    bus.poll()
    ring = next(d for d in bus.devices() if d.id == second.id)
    sent = len(_writes(line))
    assert bus.get(light, 1, 0x101) == b"\x00\x80"  # still the reply kept: it did not restart
    assert len(_writes(line)) == sent
    assert bus.get(ring, 1, 0x01) == b"\x20"  # asked again


def test_get_ignores_own_echo_mock(bus, line):
    silent = FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL])
    light = _plugged(bus, line, silent)
    silent.silent = True
    assert bus.get(light, 1, 0x101) is None


def test_get_times_out_within_budget_mock(bus, line, clock):
    silent = FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL])
    light = _plugged(bus, line, silent)
    silent.silent = True
    t0 = clock.ticks_ms()
    assert bus.get(light, 1, 0x101) is None
    assert clock.ticks_ms() - t0 <= 3 * 30 + 1
    assert len(_writes(line)) == 3


def test_set_waits_for_ack_and_retries_mock(bus, line):
    fake = FakeJacdacDevice("943aa9036cc36b98", [LED])
    fake.ack_after = 1
    ring = _plugged(bus, line, fake)
    assert bus.set(ring, 1, 0x01, b"\x1a") is True
    assert len(_writes(line)) == 2
    assert fake.writes == [(1, 0x01, b"\x1a")]


def test_set_gives_up_after_three_frames_mock(bus, line):
    ring = _plugged(bus, line, FakeJacdacDevice("943aa9036cc36b98", [LED], acks=False))
    assert bus.set(ring, 1, 0x01, b"\x1a") is False
    assert len(_writes(line)) == 3


def test_a_device_object_kept_across_a_restart_is_tried_again_mock(bus, line):
    # Issue #879: the bus makes a new Device at a restart, and only that one was
    # told at each announce that its module answers again.
    fake = FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], {0x101: b"\x34\x12"}, restarts=5)
    light = _plugged(bus, line, fake)
    fake.restarts = 1
    line.announce_all()
    bus.poll()
    fake.silent = True
    assert bus.get(light, 1, 0x101) is None
    assert len(_gets(line, 0x101)) == 3
    assert bus.set(light, 1, 0x01, b"\x01") is False  # one try: probably unplugged
    fake.silent = False
    line.announce_all()
    bus.poll()
    fake.silent = True
    line.log.clear()
    assert bus.get(light, 1, 0x101) is None
    assert len(_gets(line, 0x101)) == 3
    fake.silent = False
    line.announce_all()
    bus.poll()
    fake.silent = True
    line.log.clear()
    assert bus.set(light, 1, 0x01, b"\x01") is False
    assert len(_writes(line)) == 3


def test_command_is_sent_without_ack_mock(jd, bus, line):
    fake = FakeJacdacDevice("943aa9036cc36b98", [LED])
    ring = _plugged(bus, line, fake)
    bus.command(ring, 0, 0x81)
    assert fake.commands == [(0, 0x81, b"")]
    assert _writes(line)[0][3] == jd.CMD_FLAG


def test_event_counted_once_mock(bus, line):
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append((code, payload)))
    line.emit(fake, 1, 0x01, repeats=3)
    bus.poll()
    assert seen == [(0x01, b"")]
    line.emit(fake, 1, 0x02, b"\x10\x00", repeats=3)
    bus.poll()
    assert seen == [(0x01, b""), (0x02, b"\x10\x00")]


def test_events_of_unsubscribed_devices_are_dropped_mock(bus, line):
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    seen = []

    def handler(code, payload):
        seen.append(code)

    bus.subscribe(fake.id, 1, handler)
    bus.unsubscribe(fake.id, 1, handler)
    line.emit(fake, 1, 0x01)
    bus.poll()
    assert seen == []


def test_idle_poll_allocates_nothing_mock(bus, line):
    line.inject(bytes.fromhex(LIGHT))
    line.inject(bytes.fromhex(RING)[:10])  # a frame still arriving
    bus.poll()
    rx = bus._port._rx
    bus.poll()
    assert bus._port._rx is rx
    line.inject(bytes.fromhex(RING)[10:], break_byte=False)
    bus.poll()
    assert len(bus.devices()) == 2


def test_poll_never_waits_on_the_uart_mock(bus, line):
    line.plug(FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], {0x101: b"\x00\x80"}))
    bus.poll()
    bus.get(bus.devices()[0], 1, 0x101)
    assert ("read waits",) not in line.log


def test_same_announce_keeps_the_device_mock(bus, line):
    line.inject(bytes.fromhex(LIGHT))
    bus.poll()
    device = bus.devices()[0]
    services = device.services
    line.inject(bytes.fromhex(LIGHT))
    bus.poll()
    assert bus.devices()[0] is device
    assert device.services is services


def test_restart_gives_a_new_device_mock(bus, line):
    fake = FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], restarts=5)
    line.plug(fake)
    bus.poll()
    before = bus.devices()[0]
    fake.restarts = 1
    line.announce_all()
    fake.restarts = 5
    line.announce_all()
    bus.poll()
    assert bus.devices()[0] is not before


def test_late_repeat_of_an_older_event_is_dropped_mock(bus, line):
    # A short press: a repeat of "down" may come after "up" (review finding 1).
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append(code))
    down = fake.event(1, 0x01)
    up = fake.event(1, 0x02, b"\x10\x00\x00\x00")
    for data in (down, up, down, up):
        line.inject(data)
    bus.poll()
    assert seen == [0x01, 0x02]


def test_event_counter_wraps_mock(bus, line):
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append(code))
    fake.counter = 0x7E
    for _ in range(4):  # counters 0x7F, 0, 1, 2
        line.inject(fake.event(1, 0x01))
    bus.poll()
    assert seen == [0x01] * 4


def test_a_restart_is_a_counter_that_does_not_climb_mock(bus, line):
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263], restarts=13)
    line.plug(fake)
    bus.poll()
    device = bus.devices()[0]
    for restarts, same in ((14, True), (15, True), (15, True), (1, False), (1, False), (2, True)):
        fake.restarts = restarts  # 15 stays: a module that runs for long
        line.inject(fake.announce())
        bus.poll()
        assert (bus.devices()[0] is device) is same, restarts
        device = bus.devices()[0]


def test_restart_forgets_the_event_counters_mock(bus, line):
    # Review finding 3: after a restart the module counts its events from 1 again.
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263], restarts=5)
    _plugged(bus, line, fake)
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append(code))
    for _ in range(3):
        line.inject(fake.event(1, 0x01))
    bus.poll()
    fake.restarts = 1
    fake.counter = 0
    line.announce_all()
    line.inject(fake.event(1, 0x01))  # counter 1, older than 3 before the restart
    bus.poll()
    assert seen == [0x01] * 4


class Listener:
    """An object that listens, as a module object does: its handler is a method.

    A new handler at each look, equal to no other: a bound method on MicroPython.
    """

    def __init__(self):
        self.codes = []
        self._configured = True
        self._idle = False

    @property
    def _event(self):
        return lambda code, payload: self.codes.append(code)

    def call(self, bus, fake):
        """What any method of a module object starts with: Module._bind()."""
        self._idle = False
        if not self._configured:
            bus.subscribe(fake.id, 1, self._event, self)
            self._configured = True


class Plain:
    """A handler without owner. As a function on MicroPython, it takes no attribute."""

    __slots__ = ("codes",)

    def __init__(self):
        self.codes = []

    def __call__(self, code, payload):
        self.codes.append(code)


def _listening(bus, fake, count):
    listeners = [Listener() for _ in range(count)]
    for listener in listeners:
        bus.subscribe(fake.id, 1, listener._event, listener)
    return listeners


def test_two_listeners_both_hear_an_event_mock(bus, line, clock):
    # Issue #929: two objects of the same module, each one hears the event, once.
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    first, second = _listening(bus, fake, 2)
    assert list(bus._handlers) == [(fake.id, 1)]  # one service heard, by two
    event = fake.event(1, 0x01)
    line.inject(event)
    line.inject(event)  # the copy the module sends
    bus.poll()
    assert (first.codes, second.codes) == ([0x01], [0x01])
    clock.advance(250_000)  # past the copies: only the event counter tells it is a repeat
    line.inject(event)
    bus.poll()
    assert (first.codes, second.codes) == ([0x01], [0x01])
    line.inject(fake.event(1, 0x02))
    bus.poll()
    assert (first.codes, second.codes) == ([0x01, 0x02], [0x01, 0x02])


def test_unsubscribing_one_listener_leaves_the_other_mock(bus, line, clock):
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    first, second = _listening(bus, fake, 2)
    event = fake.event(1, 0x01)
    line.inject(event)
    bus.poll()
    bus.unsubscribe(fake.id, 1, second)
    clock.advance(250_000)
    line.inject(event)  # a late repeat: the event counter stayed with the listener left
    bus.poll()
    assert first.codes == [0x01]
    line.inject(fake.event(1, 0x02))
    bus.poll()
    assert (first.codes, second.codes) == ([0x01, 0x02], [0x01])
    bus.unsubscribe(fake.id, 1, second)  # gone already: nothing changes
    assert [last[0] for last in bus._counters.values()] == [0x8202]  # counter 2, code 2
    bus.unsubscribe(fake.id, 1, first)
    assert (bus._handlers, bus._counters) == ({}, {})  # the last one: the counter goes too


def test_the_same_listener_twice_hears_once_mock(bus, line):
    # An object configured again after a restart of its module subscribes again, with
    # another handler object: the owner tells that it is the same listener.
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    (listener,) = _listening(bus, fake, 1)
    bus.subscribe(fake.id, 1, listener._event, listener)
    line.inject(fake.event(1, 0x01))
    bus.poll()
    assert listener.codes == [0x01]
    bus.unsubscribe(fake.id, 1, listener)
    assert bus._handlers == {}


def test_a_handler_without_owner_is_its_own_mock(bus, line):
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    seen = []

    def first(code, payload):
        seen.append(("first", code))

    def second(code, payload):
        seen.append(("second", code))

    bus.subscribe(fake.id, 1, first)
    bus.subscribe(fake.id, 1, second)
    bus.subscribe(fake.id, 1, first)
    bus.unsubscribe(fake.id, 1, second)
    line.inject(fake.event(1, 0x01))
    bus.poll()
    assert seen == [("first", 0x01)]


def _heard_by(bus, fake):
    return set(bus._handlers[(fake.id, 1)])


def test_a_new_listener_takes_away_those_that_made_no_call_mock(bus, line):
    # No object tells that it is dropped, and a board must not keep the handler of each
    # button made in a loop. From four listeners on, a new one marks those present, and
    # takes away those still marked from the time before: they made no call since.
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    kept, silent, dropped, last = listeners = _listening(bus, fake, 4)
    bus.subscribe(fake.id, 1, last._event, last)  # the same again: nobody new
    assert [listener._idle for listener in listeners] == [False] * 4
    fifth, sixth = Listener(), Listener()
    bus.subscribe(fake.id, 1, fifth._event, fifth)
    assert [listener._idle for listener in listeners] == [fifth] * 4  # marked by it, and kept
    assert _heard_by(bus, fake) == {kept, silent, dropped, last, fifth}
    line.inject(fake.event(1, 0x01))
    bus.poll()
    assert [listener.codes for listener in [*listeners, fifth]] == [[0x01]] * 5
    kept.call(bus, fake)
    last.call(bus, fake)
    assert (kept._idle, kept._configured) == (False, True)  # the mark went, nothing else
    bus.subscribe(fake.id, 1, sixth._event, sixth)
    assert _heard_by(bus, fake) == {kept, last, fifth, sixth}
    assert (silent._configured, dropped._configured) == (False, False)
    assert (kept._configured, last._configured, fifth._configured) == (True, True, True)
    line.inject(fake.event(1, 0x02))
    bus.poll()
    kept.call(bus, fake)
    silent.call(bus, fake)  # still in use after all: it listens again, from now on
    line.inject(fake.event(1, 0x01))
    bus.poll()
    assert (kept.codes, silent.codes, dropped.codes) == ([1, 2, 1], [1, 1], [1])


def test_a_handler_without_owner_is_never_taken_away_mock(bus, line):
    # choose() listens with plain functions, and removes them itself.
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    plain = Plain()
    bus.subscribe(fake.id, 1, plain)
    for _ in range(12):
        listener = Listener()
        bus.subscribe(fake.id, 1, listener._event, listener)
    line.inject(fake.event(1, 0x01))
    bus.poll()
    assert plain.codes == [0x01]
    assert len(bus._handlers[(fake.id, 1)]) <= 5


def test_an_owner_that_is_no_module_object_is_taken_away_as_well_mock(bus, line):
    # Any object may own a handler: it carries no mark before the bus gives it one.
    class Bare:
        def __init__(self):
            self.codes = []

        def event(self, code, payload):
            self.codes.append(code)

    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    owners = [Bare() for _ in range(9)]
    for owner in owners:
        bus.subscribe(fake.id, 1, owner.event, owner)
    line.inject(fake.event(1, 0x01))
    bus.poll()
    assert owners[-1].codes == [0x01]
    assert owners[0].codes == []  # made no call: taken away, and told so
    assert owners[0]._configured is False
    assert len(bus._handlers[(fake.id, 1)]) <= 5


def test_eight_listeners_at_most_even_when_all_are_in_use_mock(bus, line):
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    listeners = [Listener() for _ in range(12)]
    most = 0
    for i, listener in enumerate(listeners):
        for other in listeners[:i]:
            other.call(bus, fake)  # all of them make a call before each new one
        listener.call(bus, fake)
        bus.subscribe(fake.id, 1, listener._event, listener)
        most = max(most, len(bus._handlers[(fake.id, 1)]))
    assert most == 8
    # Those taken away were told: each one listens again at its next call.
    away = [listener for listener in listeners if listener not in _heard_by(bus, fake)]
    assert away and not any(listener._configured for listener in away)


def _restarted(fake):
    """The module restarts: it counts its events from 1 again, and will announce it."""
    fake.restarts = 1
    fake.counter = 0


@pytest.mark.parametrize("copies_before", [0, 1, 2, 3])
def test_event_around_the_announce_of_a_restart_is_counted_once_mock(
    bus, line, clock, copies_before
):
    # Issue #918: the announce forgot the counter between two copies of the same event,
    # and the next copy was a new event. The copies leave at 0, 20 and 120 ms.
    # Cases 1 and 2 are the defect: the announce comes between two copies. Cases 0 and 3
    # are baselines that the counter alone settles: 0, the announce before the first copy
    # (the copies meet a known counter); 3, the announce after the last one (the next
    # event, with another counter, must not be taken for a copy).
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263], restarts=5)
    _plugged(bus, line, fake)
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append(code))
    _restarted(fake)
    down = fake.event(1, 0x01)
    for copy, wait_ms in enumerate((0, 20, 100)):
        clock.advance(wait_ms * 1000)
        if copy == copies_before:
            line.inject(fake.announce())
        line.inject(down)
        bus.poll()
    if copies_before == 3:
        line.inject(fake.announce())
        bus.poll()
    assert seen == [0x01]
    line.inject(fake.event(1, 0x02))  # another counter: heard at once
    bus.poll()
    assert seen == [0x01, 0x02]


def test_event_before_the_announce_of_a_module_plugged_again_mock(bus, line, clock):
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append(code))
    line.unplug(fake)
    clock.advance(2_500_000)
    bus.poll()
    assert bus.devices() == []
    _restarted(fake)
    down = fake.event(1, 0x01)
    line.inject(down)
    bus.poll()
    line.inject(fake.announce())
    line.inject(down)
    bus.poll()
    assert seen == [0x01]


def test_same_counter_after_a_restart_is_a_new_event_once_the_copies_are_over_mock(
    bus, line, clock
):
    # One press, a restart, one press: both have the counter 1 and the same code.
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263], restarts=5)
    _plugged(bus, line, fake)
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append(code))
    line.inject(fake.event(1, 0x01))
    bus.poll()
    _restarted(fake)
    line.inject(fake.announce())
    bus.poll()
    clock.advance(400_000)
    down = fake.event(1, 0x01)
    line.inject(down)
    line.inject(down)
    bus.poll()
    assert seen == [0x01, 0x01]


def _down_heard(bus, line, fake):
    """One event heard, with the counter 1; its frame, to send copies of it."""
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append(code))
    down = fake.event(1, 0x01)
    line.inject(down)
    bus.poll()
    assert seen == [0x01]
    return seen, down


def test_copies_are_dropped_for_400_ms_after_the_event_heard_mock(bus, line, clock):
    # After a restart, an event is a late copy when it has the counter and the code of
    # the last one heard, less than 400 ms after THAT EVENT, wherever the announce fell.
    # The third copy leaves 120 ms after the first; the rest is the time to read it. The
    # Arduino library does the same with 200 ms (JACDAC_COPIES_MS).
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263], restarts=5)
    _plugged(bus, line, fake)
    seen, down = _down_heard(bus, line, fake)
    clock.advance(10_000)
    _restarted(fake)
    line.inject(fake.announce())
    bus.poll()
    for wait_ms in (110, 279):  # 120 ms after the event: the third copy; then 399 ms
        clock.advance(wait_ms * 1000)
        line.inject(down)
        bus.poll()
        assert seen == [0x01], wait_ms
    # The price: a new press with the same counter is lost in that window.
    clock.advance(1000)  # 400 ms after the event: no copy is read that late, a new press
    line.inject(down)
    bus.poll()
    assert seen == [0x01, 0x01]


def test_the_last_copy_read_late_after_a_restart_is_no_new_event_mock(bus, line, clock):
    # The time is counted when the bus is read, not when the module sends: a program
    # that looks every 100 ms reads the copy of 120 ms 200 ms after the first one.
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263], restarts=5)
    _plugged(bus, line, fake)
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append(code))
    _restarted(fake)
    down = fake.event(1, 0x01)
    line.inject(down)
    bus.poll()
    line.inject(fake.announce())
    clock.advance(20_000)
    line.inject(down)
    clock.advance(80_000)
    bus.poll()
    clock.advance(20_000)
    line.inject(down)
    clock.advance(80_000)
    bus.poll()
    assert seen == [0x01]


def test_another_code_after_a_restart_is_no_copy_mock(bus, line):
    # A press held, the module restarts, the release comes with the same counter: heard.
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263], restarts=5)
    _plugged(bus, line, fake)
    seen, _ = _down_heard(bus, line, fake)
    _restarted(fake)
    line.inject(fake.announce())
    line.inject(fake.event(1, 0x02))  # counter 1 again, at once
    bus.poll()
    assert seen == [0x01, 0x02]


def test_same_event_long_after_the_last_one_is_new_at_the_announce_mock(bus, line, clock):
    # The window starts at the event heard, not at the announce: a press made seconds
    # after the last one, just after the announce of a restart, is a new press.
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263], restarts=5)
    _plugged(bus, line, fake)
    seen, down = _down_heard(bus, line, fake)
    clock.advance(1_500_000)
    _restarted(fake)
    line.inject(fake.announce())
    line.inject(down)  # same counter, same code
    line.inject(down)
    bus.poll()
    assert seen == [0x01, 0x01]


@pytest.mark.parametrize("before", [1, 2, 5, 64, 65, 127])
def test_event_between_a_restart_and_its_announce_is_counted_mock(bus, line, clock, before):
    # Issue #973: counted from 1 again, the event looked older than the last one heard.
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263], restarts=5)
    _plugged(bus, line, fake)
    fake.counter = before - 1
    seen, _ = _down_heard(bus, line, fake)
    clock.advance(150_000)
    bus.poll()
    clock.advance(150_000)
    _restarted(fake)
    down = fake.event(1, 0x01)
    for wait_ms in (0, 20, 100):  # its three copies
        clock.advance(wait_ms * 1000)
        line.inject(down)
        bus.poll()
    assert seen == [0x01, 0x01]
    line.inject(fake.announce())
    line.inject(fake.event(1, 0x02))
    bus.poll()
    assert seen == [0x01, 0x01, 0x02]


@pytest.mark.parametrize("held_ms", [300, 5000])
def test_copies_read_late_by_a_program_that_holds_the_board_mock(bus, line, clock, held_ms):
    # Two events 60 ms apart, then a long call: the last copies, the older event first,
    # wait in the UART. The time they are read tells nothing, the read before them does.
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    _plugged(bus, line, fake)
    seen, down = _down_heard(bus, line, fake)
    clock.advance(60_000)
    up = fake.event(1, 0x02)
    line.inject(up)
    bus.poll()
    line.inject(down)
    line.inject(up)
    clock.advance(held_ms * 1000)
    bus.poll()
    assert seen == [0x01, 0x02]


def test_two_restarts_in_a_row_still_drop_the_late_copy_mock(bus, line, clock):
    # Review: each restart wrapped the counter once more, and a second restart with no
    # event in between let the late copy through.
    fake = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263], restarts=5)
    _plugged(bus, line, fake)
    seen, down = _down_heard(bus, line, fake)
    for restarts in (4, 3, 2):
        fake.restarts = restarts
        line.inject(fake.announce())
        bus.poll()
    clock.advance(120_000)
    line.inject(down)
    bus.poll()
    assert seen == [0x01]


def test_restart_of_a_module_leaves_the_counters_of_the_others_mock(bus, line, clock):
    # Review: nothing told that only the counters of the module that restarted start a
    # new count. Else a late copy from another module is a new event 400 ms later.
    aa = FakeJacdacDevice("5bed83affb0c5dae", [0x1473A263])
    bb = FakeJacdacDevice("910e2ad0aa3f41c0", [0x1473A263], restarts=5)
    _plugged(bus, line, aa)
    line.plug(bb)
    bus.poll()
    seen, down = _down_heard(bus, line, aa)
    heard_b = []
    bus.subscribe(bb.id, 1, lambda code, payload: heard_b.append(code))
    line.inject(bb.event(1, 0x01))
    bus.poll()
    _restarted(bb)
    line.inject(bb.announce())
    bus.poll()
    clock.advance(450_000)
    line.inject(down)  # a repeat of the event of A: its counter is still known
    line.inject(bb.event(1, 0x01))  # while B counts from 1 again
    bus.poll()
    assert (seen, heard_b) == ([0x01], [0x01, 0x01])


class _EventFirst(FakeJacdacDevice):
    """It tells an event just before it answers a frame of the board."""

    def handle(self, data):
        return [self.event(1, 0x01), *super().handle(data)]


def test_a_get_in_a_handler_leaves_the_one_in_progress_mock(bus, line, clock):
    # Issue #974: the bus cannot read inside a handler. The get in progress gave None.
    fake = _EventFirst(
        "e031165675cb77ef", [LIGHT_LEVEL], {(1, 0x101): b"\x34\x12", (1, 0x102): b"\x77"}
    )
    light = _plugged(bus, line, fake)
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append(bus.get(light, 1, 0x102)))
    start = clock.ticks_ms()
    assert bus.get(light, 1, 0x101) == b"\x34\x12"
    assert clock.ticks_ms() - start < 30  # at the first try
    assert seen == [None]
    assert not light.mute
    assert _gets(line, 0x102) == []  # nothing sent for an answer nobody could read
    assert bus.get(light, 1, 0x102) == b"\x77"


def test_a_handler_gets_a_reply_kept_mock(bus, line):
    fake = FakeJacdacDevice("e031165675cb77ef", [LIGHT_LEVEL], {0x101: b"\x34\x12"})
    light = _plugged(bus, line, fake)
    bus.get(light, 1, 0x101)
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append(bus.get(light, 1, 0x101)))
    line.inject(fake.event(1, 0x01))
    bus.poll()
    assert seen == [b"\x34\x12"]


def test_a_set_in_a_handler_leaves_the_one_in_progress_mock(bus, line):
    fake = _EventFirst("e031165675cb77ef", [LIGHT_LEVEL])
    light = _plugged(bus, line, fake)
    seen = []

    def handler(code, payload):
        if not seen:
            seen.append(code)
            bus.set(light, 1, 0x02, b"\x02")

    bus.subscribe(fake.id, 1, handler)
    assert bus.set(light, 1, 0x01, b"\x01") is True
    assert (1, 0x02, b"\x02") in fake.writes
