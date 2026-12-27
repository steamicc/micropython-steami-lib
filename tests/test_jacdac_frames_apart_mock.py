"""Mock tests of the time kept between two frames (issue #917).

Real modules restart when a frame starts less than 1 ms after the end of another one
(bench of 2026-12-27: a slider and a rotary button of the kit A, with 60 to 300 us).
"""

import sys

import pytest

from tests.fake_machine.jacdac_line import FakeClock, FakeLine, cleanup_jacdac, load_jacdac

SLIDER = bytes.fromhex("73f271bb3926c9db")
RING = "2bb90c00943aa9036cc36b98080000003f070200f0d40916"  # an announce heard on the bench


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
def sent(bus, clock):
    """The clock time at the start and at the end of each frame the port sends."""
    times = []
    send = bus._port.send

    def timed(frame, background=False):
        start = clock.us
        send(frame, background)
        times.append((start, clock.us))

    bus._port.send = timed
    return times


def test_two_frames_in_a_row_are_1_ms_apart_mock(bus, sent):
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    bus.send(SLIDER, 1, 0x2001, b"\x21")
    assert sent[1][0] - sent[0][1] >= 1000


def test_a_frame_does_not_wait_after_a_frame_received_mock(bus, line, clock, sent):
    """As in Arduino: only the frames of the board are kept 1 ms apart (issue #924)."""
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    bus.poll()  # the echo of the frame
    clock.advance(1000)
    line.inject(bytes.fromhex(RING))
    line.log.clear()
    before = clock.us  # the announce is read by the poll that comes before the frame
    bus.send(SLIDER, 1, 0x2001, b"\x21")
    # Only the look at the line (100 us of silence) is left before the frame.
    assert sent[1][0] == before + 100
    assert not [entry for entry in line.log if entry[0] == "sleep_us"]


def test_a_background_frame_waits_too_mock(bus, sent):
    """The client announce may be due right after a foreground frame."""
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    bus._write(b"\x00" * 16, True)
    assert sent[1][0] - sent[0][1] >= 1000


def test_no_wait_once_the_line_was_quiet_for_1_ms_mock(bus, line, clock, sent):
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    bus.poll()  # the echo of the frame
    clock.advance(1000)
    line.log.clear()
    before = clock.us
    bus.send(SLIDER, 1, 0x2001, b"\x21")
    assert sent[1][0] - before == 100  # the look at the line
    assert not [entry for entry in line.log if entry[0] == "sleep_us"]


def test_only_the_time_missing_is_waited_mock(bus, line, clock, sent):
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    bus.poll()  # the echo of the frame
    clock.advance(600)
    bus.send(SLIDER, 1, 0x2001, b"\x21")
    assert 1000 <= sent[1][0] - sent[0][1] <= 1100  # with the last look at the line


def test_a_wrapped_tick_counter_does_not_hang_the_frame_mock(jd, bus, clock, sent, monkeypatch):
    """ticks_diff() of two times far apart may give anything: never a long wait."""
    monkeypatch.setattr(jd, "ticks_diff", lambda a, b: -(2**29))
    before = clock.us
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    assert sent[0][0] - before <= 1000


class _Times(list):
    """The times a frame was heard; `wanted`: how many frames at most."""

    wanted = None


@pytest.fixture
def heard_while_waiting(jd, line, clock, monkeypatch):
    """A module starts a frame 300 us into each wait of 500 us or more; gives the times."""
    times = _Times()
    times.wanted = [1]

    def sleep_us(us):
        if us < 500 or len(times) >= times.wanted[0]:
            clock.sleep_us(us)
            return
        clock.sleep_us(300)
        line.inject(bytes.fromhex(RING))
        times.append(clock.us)
        clock.sleep_us(us - 300)

    monkeypatch.setattr(jd, "sleep_us", sleep_us)
    return times


def test_a_frame_heard_during_the_wait_is_read_before_sending_mock(
    bus, line, sent, heard_while_waiting
):
    """The line was free before the wait, not after it: the start break of the board would
    fall on the frame of the module."""
    unread = []
    send = bus._port.send

    def looked(frame, background=False):
        unread.append(line.uart.any())
        send(frame, background)

    bus._port.send = looked
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    bus.send(SLIDER, 1, 0x2001, b"\x21")
    assert len(heard_while_waiting) == 1
    assert unread == [0, 0]
    assert sent[1][0] - sent[0][1] >= 1000  # from the frame of the board, not from the one heard


def test_a_line_that_never_rests_does_not_hold_a_frame_for_long_mock(
    bus, sent, heard_while_waiting
):
    heard_while_waiting.wanted[0] = 1000  # a frame in every wait
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    bus.send(SLIDER, 1, 0x2001, b"\x21")
    assert len(sent) == 2
    assert sent[1][0] - sent[0][1] <= 11000


def test_a_frame_from_a_handler_asks_silence_after_the_frame_it_cannot_read_mock(
    bus, line, clock, sent
):
    """A handler runs inside poll(): a frame arrived meanwhile stays in the UART, and its
    end is not known. A frame sent then leaves once the line was seen silent for 100 us.
    Before the look at the line, it left 1 ms after that one was seen (10 looks at bytes
    nobody could read), then without any look. Prototype: to be measured on the bench
    (issues #917 and #924)."""
    bus.poll()
    clock.advance(5000)
    bus._busy = True  # as inside a handler
    line.inject(bytes.fromhex(RING))
    seen = clock.us
    bus._write(b"\x00" * 16)
    assert 100 <= sent[0][0] - seen < 1000


def test_with_a_window_of_0_a_handler_waits_1_ms_as_before_mock(bus, line, clock, sent):
    sys.modules["jacdac_port_stm32wb"].QUIET_US = 0
    bus.poll()
    clock.advance(5000)
    bus._busy = True
    line.inject(bytes.fromhex(RING))
    seen = clock.us
    bus._write(b"\x00" * 16)
    assert sent[0][0] - seen >= 1000


def test_the_background_stays_out_from_the_first_look_at_the_line_mock(bus):
    """The background callback sends the client announce when the bus is not busy. Run
    between the last look at the line and the frame, it would put its frame right before
    that one: the bus is busy from the first look on."""
    marked = []
    busy = bus._port.busy

    def looked():
        marked.append(bus._busy)
        return busy()

    bus._port.busy = looked
    bus.send(SLIDER, 1, 0x2001, b"\x20")
    bus.send(SLIDER, 1, 0x2001, b"\x21")
    assert marked and all(marked)
    assert not bus._busy
