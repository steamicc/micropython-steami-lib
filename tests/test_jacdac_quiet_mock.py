"""Mock tests of the silence asked on the line before a frame.

A module pulls the line low for its start pulse, then leaves it idle for 46 us
(KittenBot, measured) to 89 us (Jacdac specification) before its first byte.
The UART has taken the byte of the pulse by then and holds nothing new: a board
that only counts the bytes waiting starts its own frame in that gap. So the
port of the STeaMi watches PB7 (RX) for QUIET_US, then starts its own pulse and
sends the frame in the same native call: from Python, the time between the look
and the pulse was long enough for a module to start (bench of 2026-12-28), and a
jump of the bytecode after the pulse lets a Ctrl-C or a scheduled callback run. Not checked here: the real timing,
measured on the bench with the emulator.
"""

import builtins
import importlib
import itertools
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
GPIOB = 0x48000400  # MODER, OTYPER, then IDR at 0x10 (PB7, RX) and BRR at 0x28
USART1 = 0x40013800  # RQR at 0x18
OTYPER, IDR, BRR, RQR = 1, 4, 10, 6  # word indexes


class FakeRegisters:
    """A block of registers as bytes; logs (word, value, cycles) for each word stored."""

    def __init__(self, systick, words=None):
        self.systick = systick
        self.data = bytearray(64)
        self.log = []
        for i, value in (words or {}).items():
            self.data[4 * i : 4 * i + 4] = value.to_bytes(4, "little")

    def __len__(self):
        return len(self.data)

    def __getitem__(self, i):
        return self.data[i]

    def __setitem__(self, i, value):
        self.data[i] = value
        if i % 4 == 3:
            word = int.from_bytes(self.data[i - 3 : i + 1], "little")
            self.log.append((i // 4, word, self.systick.cycles))


class FakeGpioB(FakeRegisters):
    """PB7 is low in IDR from `low_from` to `low_to`, in cycles of the SysTick."""

    def __init__(self, systick, low_from=None, low_to=None):
        super().__init__(systick, {OTYPER: 0x00C0, IDR: 0xFFFF})
        self.low_from = low_from
        self.low_to = low_to
        self.looks = 0

    def __getitem__(self, i):
        if i == 4 * IDR:
            self.looks += 1
            low = self.low_from is not None and self.low_from <= self.systick.cycles < self.low_to
            return 0x7F if low else 0xFF
        return self.data[i]


@pytest.fixture
def start(monkeypatch):
    """The native start(), run on fake registers: (answer, GPIOB, USART1). `calls`
    gets what it calls, pause() and send_bytes(), with the stores made before."""
    load_jacdac()
    native = importlib.import_module("jacdac_native")
    word_view = builtins.ptr32

    calls = []

    def run(systick, us, low_from=None, low_to=None):
        def called(*entry):
            calls.append((entry, stored(gpio), stored(usart)))

        monkeypatch.setattr(native, "pause", lambda us, flip: called("pause", us, flip))
        monkeypatch.setattr(native, "send_bytes", lambda *args: called("send_bytes", *args))
        gpio = FakeGpioB(systick, low_from, low_to)
        usart = FakeRegisters(systick)
        registers = {0xE000E010: systick, GPIOB: gpio, USART1: usart}
        monkeypatch.setattr(builtins, "ptr32", lambda address: word_view(registers[address]))
        return native.start(us, "uart", b"abcd", 4), gpio, usart

    run.calls = calls
    yield run
    cleanup_jacdac()


def stored(registers):
    return [(word, value) for word, value, _ in registers.log]


# -- the native start of a frame


@pytest.mark.parametrize("value", [60000, 100])  # 100: the counter wraps during the look
def test_a_quiet_line_is_watched_then_the_frame_sent_mock(start, value):
    systick = FakeSysTick(value)
    silent, gpio, usart = start(systick, 100)
    assert silent is True
    assert gpio.looks > 100  # often enough for a pulse of 10 us
    # PB6 low once an output (BRR), then push-pull (OTYPER bit 6, PB7 left as it was),
    # and open drain again once the frame has left.
    begun = [(BRR, 0x40), (OTYPER, 0x80)]
    assert stored(gpio) == [*begun, (OTYPER, 0xC0)]
    assert stored(usart) == [(RQR, 2)]  # SBKRQ
    for _, _, cycles in gpio.log[:2] + usart.log:
        assert 100 * 64 <= cycles <= 100 * 64 + 60
    assert start.calls == [
        (("pause", 45, 0), begun, [(RQR, 2)]),
        (("send_bytes", "uart", b"abcd", 4), begun, [(RQR, 2)]),
    ]


def test_the_look_follows_the_cpu_frequency_mock(start):
    systick = FakeSysTick(20000, reload=31999)  # 1 ms at 32 MHz
    assert start(systick, 100)[0] is True
    assert 100 * 32 <= systick.cycles <= 100 * 32 + 60


@pytest.mark.parametrize("gap_us", [0, 46, 89])  # already low, KittenBot, specification
def test_a_start_bit_inside_the_window_sends_nothing_mock(start, gap_us):
    systick = FakeSysTick(60000)
    low_from = gap_us * 64
    silent, gpio, usart = start(systick, 100, low_from, low_from + 640)  # 10 us low
    assert silent is False
    assert systick.cycles <= low_from + 60  # told at once, not at the end of the window
    assert gpio.log == [] and usart.log == []
    assert start.calls == []


def test_a_line_low_after_the_window_is_not_waited_for_mock(start):
    assert start(FakeSysTick(60000), 100, 110 * 64, 120 * 64)[0] is True


def test_the_look_ends_when_the_counter_is_stopped_mock(start):
    """A stopped SysTick must not hang the board (seen on the bench with ticks_cpu)."""
    assert start(FakeSysTick(1000, step=0), 100)[0] is True


# -- send() of the port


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


def kinds(line):
    return [entry[0] for entry in line.log]


def test_the_window_is_100_us_mock(jd):
    assert sys.modules["jacdac_port_stm32wb"].QUIET_US == 100


@pytest.mark.parametrize("gap_us", [46, 89])
def test_a_frame_is_refused_in_the_gap_after_the_start_pulse_of_a_module_mock(port, line, gap_us):
    line.inject(b"", break_byte=True)  # the byte of the start pulse
    assert polled(port) == []  # taken: no byte waits any more
    line.later(gap_us, REPORT)
    line.log.clear()
    assert port.send(b"\x00" * 16) is False
    assert line.log == [("disable_irq",), ("start", 100), ("enable_irq", 0x5A)]
    assert polled(port) == [REPORT]  # and nothing of the frame was lost


def test_a_refused_background_frame_gives_the_interrupts_back_mock(port, line):
    line.later(30)  # a start pulse under way, no byte yet
    assert port.send(b"\x00" * 16, True) is False
    assert kinds(line) == [
        "disable_irq",
        "irqs_off",
        "enable_irq",
        "start",
        "irqs_on",
        "enable_irq",
    ]


@pytest.mark.parametrize("background", [False, True])
def test_python_does_nothing_between_the_start_pulse_and_the_release_mock(
    port, line, monkeypatch, background
):
    """MicroPython runs a pending Ctrl-C and the scheduled callbacks at a jump of the
    bytecode: after the start pulse, one would hold the line or keep PB6 push-pull."""
    frame_ = b"\x00" * 16
    asked = []

    def start(*args):
        asked.append(args)
        return True

    monkeypatch.setattr(sys.modules["jacdac_port_stm32wb"], "start", start)
    line.log.clear()
    assert port.send(frame_, background) is not False
    assert asked == [(100, line.uart, frame_, 16)]
    assert [k for k in kinds(line) if "irq" not in k] == []


def test_a_frame_leaves_a_silent_line_mock(port, line, clock):
    before = clock.us
    assert port.send(b"\x00" * 16) is not False
    assert kinds(line)[:3] == ["disable_irq", "start", "sendbreak"]
    assert ("write", b"\x00" * 16) in line.log
    assert clock.us - before >= 100 + 45


@pytest.mark.parametrize("background", [False, True])
def test_a_forced_frame_does_not_look_mock(port, line, background):
    line.later(0)
    assert port.send(b"\x00" * 16, background, True) is not False
    assert "start" not in kinds(line)
    assert ("write", b"\x00" * 16) in line.log


def test_a_window_of_0_never_refuses_mock(port, line):
    sys.modules["jacdac_port_stm32wb"].QUIET_US = 0
    line.later(0)
    assert port.send(b"\x00" * 16) is not False
    assert "start" not in kinds(line)


def test_without_native_code_nothing_is_refused_mock(clock):
    """The simulator of the editor has no GPIO register to read, nor a clock for 100 us."""
    load_jacdac(native=False, clock=clock)
    try:
        line = FakeLine(clock)
        line.later(0)
        assert line.stm32_port().send(b"\x00" * 16) is not False
        assert ("write", b"\x00" * 16) in line.log
    finally:
        cleanup_jacdac()


def test_busy_only_counts_the_bytes_waiting_mock(port, line, clock):
    line.later(46, REPORT)
    before = clock.us
    assert port.busy() is False
    line.inject(REPORT)
    assert port.busy() is True
    assert clock.us == before and line.log == []


# -- the bus over it


@pytest.fixture
def bus(jd, line):
    return jd.Bus(line.stm32_port())


def never_silent(line, clock, monkeypatch):
    """The line is seen low at each look; gives the clock time of the looks."""
    looks = []

    def start(us, *_):
        looks.append(clock.us)
        return False

    monkeypatch.setattr(sys.modules["jacdac_port_stm32wb"], "start", start)
    return looks


def test_a_frame_waits_for_the_frame_a_module_starts_mock(bus, line, clock):
    line.plug(FakeJacdacDevice(KEY, [0x17DC9A1C], {0x101: b"\x2a\x00"}), announce=False)
    line.inject(b"", break_byte=True)  # the start pulse of the module, then its gap
    line.later(60, REPORT)
    line.later(60 + 10 * len(REPORT), b"\x00")  # its final break
    start = clock.us
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    assert kinds(line).count("start") > 1  # refused, then asked again
    assert kinds(line).count("write") == 1
    # Not over the frame, and after 100 us of silence behind it. No 1 ms more:
    # only the frames of the board are kept 1 ms apart (issue #924).
    sent_at = clock.us - start
    assert 60 + 10 * len(REPORT) + 100 <= sent_at < 60 + 10 * len(REPORT) + 1000


def test_a_refused_frame_is_tried_again_100_us_later_mock(bus, line, clock, monkeypatch):
    looks = never_silent(line, clock, monkeypatch)
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    assert [b - a for a, b in itertools.pairwise(looks)] == [100] * 9


def test_a_line_that_is_never_silent_does_not_hold_a_frame_mock(bus, line, clock, monkeypatch):
    looks = never_silent(line, clock, monkeypatch)
    start = clock.us
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    assert len(looks) == 10  # then sent without a look
    assert kinds(line).count("write") == 1
    assert clock.us - start < 3000
    assert bus._ended == clock.us  # the end of the frame really sent
    assert bus._busy is False


def test_a_handler_sends_through_the_look_on_a_quiet_line_mock(bus, line, clock):
    clock.advance(2000)
    bus._busy = True  # as inside a handler
    line.later(30)
    line.log.clear()
    bus._write(b"\x00" * 16)
    assert kinds(line).count("start") == 2  # refused once: the line was low
    assert kinds(line).count("write") == 1
