"""The contract of a Jacdac port, checked on every port that runs on the PC.

Specification: docs/superpowers/specs/2026-12-26-jacdac-port-design.md. A port is
added to PORTS with the function that makes its module and its line.
"""

import importlib
import sys
import types

import pytest

from tests.fake_machine import jacdac_port, micropython_stub
from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    crc16,
    frame,
    load_jacdac,
)

LIGHT = 0x17DC9A1C
KEY = "0102030405060708"
FRAME_MAX = 252  # 12 bytes of header, 240 of packets


def _fake(**options):
    line = FakeLine(FakeClock())
    return line, jacdac_port, jacdac_port.Port(line, **options)


def _stm32wb(native=True):
    """The STeaMi's port: start() opens the UART and the pins, here those of the line."""
    clock = FakeClock()
    load_jacdac(native=native, clock=clock)
    line = FakeLine(clock)
    module = sys.modules["jacdac_port_stm32wb"]
    pin = module.Pin

    def open_uart(number, baud, rxbuf, timeout):
        assert (number, baud, rxbuf, timeout) == (1, 1000000, 4096, 0)
        return line.uart

    class OpenPin(pin):
        def __new__(cls, name, mode, pull, alt):
            assert (pull, alt) == (pin.PULL_UP, pin.AF7_USART1)
            assert (
                mode
                == {
                    "JACDAC_DATA_TX": pin.ALT_OPEN_DRAIN,
                    "JACDAC_DATA_RX": pin.ALT,
                }[name]
            )
            return line.tx if name == "JACDAC_DATA_TX" else object()

    class Timer:
        """A soft timer on the clock of the line."""

        PERIODIC = 1

        def __init__(self, number, mode, period, callback):
            assert (number, mode) == (-1, self.PERIODIC)
            self.period, self.callback = period, callback
            self.next = clock.ticks_ms() + period
            timers.append(self)

    timers = []
    waiting = []  # what schedule() holds; a scheduled function never runs inside another
    running = []

    def schedule(function, arg):
        if len(waiting) >= 4:
            raise RuntimeError("schedule queue full")
        waiting.append((function, arg))

    line_tick = line.tick

    def tick():
        line_tick()
        for timer in timers:
            if clock.ticks_ms() >= timer.next:
                timer.next += timer.period
                timer.callback(timer)
        if waiting and not running:
            function, arg = waiting.pop(0)
            running.append(function)
            try:
                function(arg)
            finally:
                running.pop()

    line.tick = tick
    module.UART, module.Timer, module.Pin = open_uart, Timer, OpenPin
    sys.modules["micropython"].schedule = schedule
    return line, module, module.Port()


def _microbit():
    """The micro:bit V2: `_jacdac`, the C module of its firmware, is the fake port here."""
    line = FakeLine(FakeClock())
    driver = jacdac_port.Port(line)

    def run_every(callback, ms):
        """As on the board: an error in the callback is printed, then it never runs again."""
        alive = [True]

        def call():
            if alive:
                try:
                    callback()
                except Exception:
                    alive.clear()

        driver.background(call, ms)
        return call

    c_module = types.ModuleType("_jacdac")
    c_module.start, c_module.device_id = driver.start, driver.device_id
    c_module.poll, c_module.crc16 = driver.poll, jacdac_port.crc16
    c_module.send = driver.send
    microbit = types.ModuleType("microbit")
    microbit.run_every = run_every
    sys.print_exception = lambda error: None  # only in MicroPython
    sys.modules["_jacdac"], sys.modules["microbit"] = c_module, microbit
    load_jacdac()  # puts lib/jacdac in the path
    module = importlib.import_module("jacdac_port_microbit")
    return line, module, module.Port()


PORTS = {
    "fake": _fake,
    "fake, no background": lambda: _fake(has_background=False),
    "microbit": _microbit,
    "stm32wb": _stm32wb,
    "stm32wb, no native code": lambda: _stm32wb(native=False),
}


@pytest.fixture(params=PORTS)
def rig(request):
    line, module, port = PORTS[request.param]()
    port.start()
    yield line, module, port
    cleanup_jacdac()
    for name in ("_jacdac", "microbit", "jacdac_port_microbit"):
        sys.modules.pop(name, None)
    vars(sys).pop("print_exception", None)
    vars(micropython_stub).pop("schedule", None)


def received(port):
    """Every frame waiting, as the library reads them."""
    buf = bytearray(FRAME_MAX)
    out = []
    while n := port.poll(buf):
        out.append(bytes(buf[:n]))
    return out


def report(value, payload=b"\x2a\x00"):
    return frame(bytes.fromhex(KEY), 0x00, 1, 0x1100 | value, payload)


def answers(line, port):
    """What came back, the time for a queued frame to leave."""
    line.clock.sleep_ms(10)
    return received(port)


def get_frame():
    return frame(bytes.fromhex(KEY), 0x01, 1, 0x1101)


def test_poll_returns_0_and_leaves_the_buffer_when_nothing_came(rig):
    _, _, port = rig
    buf = bytearray(b"\xa5" * FRAME_MAX)
    assert port.poll(buf) == 0
    assert buf == b"\xa5" * FRAME_MAX


def test_poll_gives_the_frames_one_by_one_in_order(rig):
    line, _, port = rig
    line.inject(report(1))
    line.inject(report(2))
    assert received(port) == [report(1), report(2)]
    assert received(port) == []


def test_poll_writes_nothing_after_the_frame(rig):
    line, _, port = rig
    line.inject(report(1))
    buf = bytearray(b"\xa5" * FRAME_MAX)
    n = port.poll(buf)
    assert buf[:n] == report(1)
    assert buf[n:] == b"\xa5" * (FRAME_MAX - n)


def test_a_frame_that_comes_between_two_polls_waits_for_the_next_reading(rig):
    line, _, port = rig
    buf = bytearray(FRAME_MAX)
    line.inject(report(1))
    assert port.poll(buf) == len(report(1))
    line.inject(report(2))
    assert port.poll(buf) == 0  # a busy line does not hold the program
    assert received(port) == [report(2)]


def test_a_reading_left_before_its_end_loses_nothing(rig):
    line, _, port = rig
    buf = bytearray(FRAME_MAX)
    line.inject(report(1))
    line.inject(report(2))
    assert port.poll(buf) == len(report(1))  # then the library stops: an error in a handler
    line.inject(report(3))
    assert received(port) + received(port) == [report(2), report(3)]


def test_poll_drops_a_frame_with_a_wrong_crc(rig):
    line, _, port = rig
    bad = bytearray(report(1))
    bad[-1] ^= 0xFF
    line.inject(bytes(bad))
    line.inject(report(2))
    assert received(port) == [report(2)]


def test_poll_drops_a_cut_frame(rig):
    line, _, port = rig
    line.inject(report(1)[:-3])
    line.inject(report(2))
    assert received(port) == [report(2)]


def test_poll_gives_the_longest_frame(rig):
    line, _, port = rig
    longest = frame(bytes.fromhex(KEY), 0x00, 1, 0x1101, bytes(range(236)))
    assert len(longest) == FRAME_MAX
    line.inject(longest)
    assert received(port) == [longest]


def test_poll_drops_a_frame_longer_than_the_buffer(rig):
    line, _, port = rig
    too_long = frame(bytes.fromhex(KEY), 0x00, 1, 0x1101, bytes(240))
    assert len(too_long) > FRAME_MAX
    line.inject(too_long)
    line.inject(report(2))
    assert received(port) == [report(2)]


def test_the_answer_to_a_sent_frame_is_received(rig):
    line, _, port = rig
    line.plug(FakeJacdacDevice(KEY, [LIGHT], {0x101: b"\x2a\x00"}), announce=False)
    port.send(get_frame())
    # Among others: the announce of the module, and the frame sent if the port hears it.
    assert answers(line, port).count(report(1)) == 1


def test_a_sent_buffer_can_be_changed_at_once(rig):
    line, _, port = rig
    line.plug(FakeJacdacDevice(KEY, [LIGHT], {0x101: b"\x2a\x00"}), announce=False)
    data = bytearray(get_frame())
    port.send(data)
    data[:] = bytes(len(data))
    assert answers(line, port).count(report(1)) == 1


def test_a_background_frame_is_sent_too(rig):
    line, _, port = rig
    line.plug(FakeJacdacDevice(KEY, [LIGHT], {0x101: b"\x2a\x00"}), announce=False)
    port.send(get_frame(), background=True)
    assert answers(line, port).count(report(1)) == 1


def test_the_line_is_not_busy_once_everything_is_read(rig):
    line, _, port = rig
    line.inject(report(1))
    received(port)
    assert port.busy() is False


def test_a_cut_frame_does_not_keep_the_line_busy(rig):
    line, _, port = rig
    line.inject(report(1)[:-3])
    received(port)
    assert port.busy() is False


@pytest.mark.parametrize("background", [False, True])
def test_send_on_a_silent_line_does_not_tell_false(rig, background):
    _, _, port = rig
    assert port.send(get_frame(), background) is not False


def test_a_forced_frame_is_sent(rig):
    line, _, port = rig
    line.plug(FakeJacdacDevice(KEY, [LIGHT], {0x101: b"\x2a\x00"}), announce=False)
    assert port.send(get_frame(), False, True) is not False
    assert answers(line, port).count(report(1)) == 1


def test_send_takes_nothing_from_poll(rig):
    line, _, port = rig
    line.inject(report(1))
    port.send(get_frame())
    assert received(port).count(report(1)) == 1


def test_the_background_callback_runs_about_every_period(rig):
    line, _, port = rig
    calls = []
    told = port.background(lambda: calls.append(line.clock.ticks_ms()), 50)
    line.clock.sleep_ms(1000)
    assert told is True or told is False
    if told:
        assert 18 <= len(calls) <= 21
    else:
        assert calls == []


def test_the_background_callback_is_not_entered_twice(rig):
    line, _, port = rig
    depth = 0
    deepest = 0

    def callback():
        nonlocal depth, deepest
        depth += 1
        deepest = max(deepest, depth)
        line.clock.sleep_ms(200)
        depth -= 1

    told = port.background(callback, 50)
    line.clock.sleep_ms(500)
    assert deepest == (1 if told else 0)


def test_an_error_in_the_background_callback_does_not_stop_it(rig):
    """Without it, no more announce: the modules act as if no board were there."""
    line, _, port = rig
    if "fake" in type(port).__module__:
        pytest.skip("the fake port lets the errors of a test out")
    calls = []

    def callback():
        calls.append(line.clock.ticks_ms())
        if len(calls) == 1:
            raise ValueError("in the handler of a pupil")

    port.background(callback, 50)
    try:
        line.clock.sleep_ms(300)
    except ValueError:  # the firmware of the STeaMi prints it and goes on
        line.clock.sleep_ms(300)
    assert len(calls) >= 4


def test_device_id_is_8_bytes_and_does_not_change(rig):
    _, _, port = rig
    assert isinstance(port.device_id(), bytes)
    assert len(port.device_id()) == 8
    assert port.device_id() == port.device_id()


def test_crc16_covers_the_given_range_only(rig):
    _, module, _ = rig
    data = b"\xff" + b"123456789" + b"\xff"
    assert module.crc16(data, 1, 10) == 0x29B1  # check value of CRC-16/CCITT-FALSE
    assert module.crc16(bytearray(report(1)), 2, len(report(1))) == crc16(report(1)[2:])


# -- what only the fake port has: the means of a test


def test_the_fake_port_records_what_is_sent():
    _, _, port = _fake()
    port.send(b"one")
    port.send(b"two", background=True)
    assert port.sent == [(b"one", False), (b"two", True)]


def test_the_fake_port_is_busy_when_told():
    _, _, port = _fake()
    port.receiving = True
    assert port.busy() is True


def test_start_twice_is_an_error_of_the_test():
    _, _, port = _fake()
    port.start()
    with pytest.raises(AssertionError):
        port.start()
