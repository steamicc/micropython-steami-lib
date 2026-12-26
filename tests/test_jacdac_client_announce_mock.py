"""Mock tests of the announce that tells the modules a brain is connected (issue #847)."""

import sys

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

SLIDER = "01020304050607aa"
POTENTIOMETER = 0x1F274746
BOARD = bytes(range(0x31, 0x39))  # first 8 bytes of the fake unique_id()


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


@pytest.fixture
def background(jd, bus):
    """One tick of the background timer, its scheduled callback included."""
    timers = []

    class Timer:
        PERIODIC = 1

        def __init__(self, number, mode, period, callback):
            assert (number, mode, period) == (-1, self.PERIODIC, 50)
            timers.append(callback)

    sys.modules["jacdac_port_stm32wb"].Timer = Timer
    sys.modules["micropython"].schedule = lambda function, arg: function(arg)
    try:
        jd._start_background(bus)
        yield lambda: timers[0](None)
    finally:
        del sys.modules["micropython"].schedule


def _announces(line):
    frames = [entry[1] for entry in line.log if entry[0] == "write"]
    return [f for f in frames if f[4:12] == BOARD]


def test_announce_is_a_client_report_of_the_board_mock(jd, line, background):
    background()
    [frame] = _announces(line)
    [(flags, device_id, index, command, payload)] = list(jd.iter_packets(frame, 0, len(frame)))
    assert (flags, device_id, index, command) == (0, BOARD, 0, 0)  # a report, not a command
    assert payload == b"\x01\x0f\x01\x00"  # restart counter 1, client with acks, one packet


def test_announce_goes_out_every_500_ms_without_any_read_mock(line, background, clock):
    for _ in range(100):  # 5 s
        background()
        clock.advance(50_000)
    assert len(_announces(line)) == 10


def test_restart_counter_climbs_to_15_mock(jd, line, background, clock):
    for _ in range(200):  # 10 s
        background()
        clock.advance(50_000)
    counters = [f[16] for f in _announces(line)]
    assert counters == list(range(1, 16)) + [15] * 5


def test_no_announce_while_an_answer_is_awaited_mock(bus, line, background, clock):
    """The announce would collide with the answer of the module."""
    line.plug(FakeJacdacDevice(SLIDER, (POTENTIOMETER,), {0x101: b"\x01\x02"}))
    bus.poll()
    [device] = bus.devices()
    seen = []

    def tick(original=line.tick):
        background()
        seen.append((bus._wanted, bus._ack, len(_announces(line))))
        original()

    line.tick = tick
    line.devices[0].silent = True  # the get and the set wait to the end
    bus.get(device, 1, 0x101)
    device.mute = False
    bus.set(device, 1, 0x101, b"\x00\x00")
    waiting = [n for wanted, ack, n in seen if wanted or ack]
    assert waiting and set(waiting) == {0}
    background()
    assert len(_announces(line)) == 1  # late, not lost


def test_no_announce_inside_another_frame_mock(bus, line, background):
    """A callback pending when interrupts go off still runs, in the middle of _write."""
    port = sys.modules["jacdac_port_stm32wb"]
    send_bytes = port.send_bytes

    def interrupted(*args):
        background()
        send_bytes(*args)

    port.send_bytes = interrupted
    bus.send(bytes.fromhex(SLIDER), 1, 0x2001, b"\x20")
    assert _announces(line) == []
    assert [e[0] for e in line.log].count("sendbreak") == 1
    port.send_bytes = send_bytes
    background()
    assert len(_announces(line)) == 1


def test_a_send_from_an_event_handler_keeps_the_poll_guard_mock(bus, line):
    """_write marks the bus busy: it must give back the state it found."""
    states = []

    def handler(code, payload):
        bus.send(bytes.fromhex(SLIDER), 1, 0x2001, b"\x20")
        states.append(bus._busy)

    module = FakeJacdacDevice(SLIDER, (POTENTIOMETER,))
    line.plug(module)
    bus.subscribe(module.id, 1, handler)
    line.emit(module, 1, 0x01, repeats=1)
    bus.poll()
    assert states == [True]
    assert bus._busy is False


def test_the_board_and_other_brains_are_not_modules_mock(bus, line, background):
    background()  # its own announce comes back on the line
    line.inject(FakeJacdacDevice("aabbccddeeff0011", ()).announce())  # a brain: no service
    line.plug(FakeJacdacDevice(SLIDER, (POTENTIOMETER,)))
    bus.poll()
    assert [d.id.hex() for d in bus.devices()] == [SLIDER]


def test_announce_leaves_interrupts_on_mock(bus, line, background):
    """The REPL UART has no FIFO: a file sent to the board meanwhile would lose bytes."""
    background()
    assert len(_announces(line)) == 1
    assert not [e for e in line.log if e[0] in ("disable_irq", "enable_irq")]
    line.log.clear()
    bus.send(bytes.fromhex(SLIDER), 1, 0x2001, b"\x20")  # the other frames keep the cut
    assert [e[0] for e in line.log if e[0].endswith("_irq")] == ["disable_irq", "enable_irq"]
