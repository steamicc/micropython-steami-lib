"""Mock tests of the silence asked on the line before a frame.

A module pulls the line low for its start pulse, then leaves it idle for 46 us
(KittenBot, measured) to 89 us (Jacdac specification) before its first byte.
The UART has taken the byte of the pulse by then and holds nothing new: a board
that only counts the bytes waiting starts its own frame in that gap. So the
port of the STeaMi watches PB7 (RX) for QUIET_US before a frame, and counts the
bytes around the look. Not checked here: the real timing, measured on the bench
with the emulator.
"""

import builtins
import importlib
import sys

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    frame,
    load_jacdac,
)
from tests.test_jacdac_pauses_mock import FakeSysTick

KEY = "0102030405060708"
SLIDER = bytes.fromhex("73f271bb3926c9db")
REPORT = frame(bytes.fromhex(KEY), 0x00, 1, 0x1101, b"\x2a\x00")
IDR = 0x48000410  # GPIOB_IDR: PB7 (RX) is bit 7
HIGH = 0xFFFF


class FakeIdr:
    """GPIOB_IDR as bytes: PB7 is low from `low_from` to `low_to`, in cycles of the SysTick."""

    def __init__(self, systick, low_from=None, low_to=None):
        self.systick = systick
        self.low_from = low_from
        self.low_to = low_to
        self.looks = 0

    def __len__(self):
        return 4

    def __getitem__(self, i):
        if i == 0:
            self.looks += 1
        word = HIGH
        if self.low_from is not None and self.low_from <= self.systick.cycles < self.low_to:
            word &= ~0x80
        return word >> 8 * i & 0xFF


@pytest.fixture
def quiet(monkeypatch):
    """The native quiet(), run on fake registers."""
    load_jacdac()
    native = importlib.import_module("jacdac_native")
    word_view = builtins.ptr32

    def run(systick, us, idr=None):
        registers = {0xE000E010: systick, IDR: idr or FakeIdr(systick)}
        monkeypatch.setattr(builtins, "ptr32", lambda address: word_view(registers[address]))
        return native.quiet(us)

    yield run
    cleanup_jacdac()


# -- the native look at the line


@pytest.mark.parametrize("value", [60000, 100])  # 100: the counter wraps during the look
def test_a_quiet_line_is_watched_for_the_time_asked_mock(quiet, value):
    systick = FakeSysTick(value)
    idr = FakeIdr(systick)
    assert quiet(systick, 100, idr) is True
    assert 100 * 64 <= systick.cycles <= 100 * 64 + 60
    assert idr.looks > 100  # often enough for a pulse of 10 us


def test_the_look_follows_the_cpu_frequency_mock(quiet):
    systick = FakeSysTick(20000, reload=31999)  # 1 ms at 32 MHz
    assert quiet(systick, 100) is True
    assert 100 * 32 <= systick.cycles <= 100 * 32 + 60


@pytest.mark.parametrize("gap_us", [0, 46, 89])  # already low, KittenBot, specification
def test_a_start_bit_inside_the_window_is_seen_mock(quiet, gap_us):
    systick = FakeSysTick(60000)
    low_from = gap_us * 64
    idr = FakeIdr(systick, low_from, low_from + 640)  # the start bit and zeros: 10 us
    assert quiet(systick, 100, idr) is False
    assert systick.cycles <= low_from + 60  # told at once, not at the end of the window


def test_a_line_low_after_the_window_is_not_waited_for_mock(quiet):
    systick = FakeSysTick(60000)
    assert quiet(systick, 100, FakeIdr(systick, 110 * 64, 120 * 64)) is True


def test_the_look_ends_when_the_counter_is_stopped_mock(quiet):
    """A stopped SysTick must not hang the board (seen on the bench with ticks_cpu)."""
    assert quiet(FakeSysTick(1000, step=0), 100) is True


# -- busy() of the port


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
def port(jd, line):
    return line.stm32_port()


def polled(port):
    buf = bytearray(252)
    out = []
    while n := port.poll(buf):
        out.append(bytes(buf[:n]))
    return out


def looks(line):
    return [entry for entry in line.log if entry[0] == "quiet"]


def test_the_window_is_100_us_mock(jd):
    assert sys.modules["jacdac_port_stm32wb"].QUIET_US == 100


@pytest.mark.parametrize("gap_us", [46, 89])
def test_busy_in_the_gap_after_the_start_pulse_of_a_module_mock(port, line, gap_us):
    line.inject(b"", break_byte=True)  # the byte of the start pulse
    assert polled(port) == []  # taken: no byte waits any more
    line.later(gap_us, REPORT)
    assert port.busy() is True
    assert polled(port) == [REPORT]  # and nothing of the frame was lost


def test_busy_when_the_line_is_low_without_a_byte_mock(port, line):
    line.later(30)  # a start pulse under way
    assert port.busy() is True


def test_busy_when_bytes_came_during_an_unseen_low_level_mock(port, line):
    """An interrupt may run during the look, for longer than a pulse of 10 us."""
    line.later(50, b"\x00", low=False)
    assert port.busy() is True


def test_not_busy_on_a_quiet_line_mock(port, line, clock):
    before = clock.us
    assert port.busy() is False
    assert clock.us - before == 100
    assert looks(line) == [("quiet", 100)]


def test_not_busy_with_old_bytes_nobody_read_on_a_quiet_line_mock(port, line):
    """In the event handler of a module, the bus cannot read: what waits there is
    old, and says nothing of the line now."""
    line.inject(REPORT)
    assert port.busy() is False
    assert polled(port) == [REPORT]


def test_a_module_that_starts_after_the_window_is_not_seen_mock(port, line):
    """What this look cannot close: the time between it and the start pulse of the board."""
    line.later(101, REPORT)
    assert port.busy() is False


def test_a_window_of_0_gives_the_old_test_mock(port, line):
    sys.modules["jacdac_port_stm32wb"].QUIET_US = 0
    line.later(46, REPORT)
    assert port.busy() is False  # the gap is not seen
    line.inject(REPORT)
    assert port.busy() is True  # bytes waiting
    assert looks(line) == []


def test_without_native_code_the_old_test_stays_mock(clock):
    """The simulator of the editor has no GPIO register to read, nor a clock for 100 us."""
    load_jacdac(native=False, clock=clock)
    try:
        line = FakeLine(clock)
        port = line.stm32_port()
        before = clock.us
        assert port.busy() is False
        line.inject(REPORT)
        assert port.busy() is True
        assert clock.us == before
        assert not [entry for entry in line.log if entry[0] == "mem32"]
    finally:
        cleanup_jacdac()


# -- the bus over it


@pytest.fixture
def bus(jd, line):
    return jd.Bus(line.stm32_port())


def first(line, kind):
    return next(i for i, entry in enumerate(line.log) if entry[0] == kind)


def test_the_last_look_comes_right_before_the_frame_mock(bus, line):
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    start = first(line, "disable_irq")
    assert line.log[start - 1] == ("quiet", 100)


def test_a_frame_waits_for_the_frame_a_module_starts_mock(bus, line, clock):
    line.plug(FakeJacdacDevice(KEY, [0x17DC9A1C], {0x101: b"\x2a\x00"}), announce=False)
    line.inject(b"", break_byte=True)  # the start pulse of the module, then its gap
    line.later(60, REPORT)
    line.later(60 + 10 * len(REPORT), b"\x00")  # its final break
    start = clock.us
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    sent = first(line, "sendbreak")
    assert line.log[sent - 2 - 1] == ("quiet", 100)
    # Not over the frame, and after 100 us of silence behind it. No 1 ms more:
    # only the frames of the board are kept 1 ms apart (issue #924).
    assert 60 + 10 * len(REPORT) + 100 <= clock.us - start < 60 + 10 * len(REPORT) + 1000


def test_a_handler_does_not_send_inside_the_frame_of_a_module_mock(bus, line, clock):
    """A frame sent by the event handler of a module: the bus cannot read meanwhile,
    and the copies of the event wait unread."""
    line.inject(REPORT)  # an old frame, unread
    line.later(60, REPORT)  # a module starts a frame
    bus._busy = True  # as inside a handler
    start = clock.us
    bus._write(b"\x00" * 16)
    assert clock.us - start >= 60 + 100  # it waited, then saw 100 us of silence
    assert len(looks(line)) >= 2


def test_a_handler_sends_at_once_on_a_quiet_line_mock(bus, line, clock):
    """It waited 10 times 100 us for old bytes it cannot read, then sent without a look."""
    clock.advance(2000)
    line.inject(REPORT)  # old, unread
    bus._busy = True
    line.log.clear()
    start = clock.us
    bus._write(b"\x00" * 16)
    assert looks(line) == [("quiet", 100)]
    assert first(line, "sendbreak") > first(line, "quiet")
    assert clock.us - start < 400
