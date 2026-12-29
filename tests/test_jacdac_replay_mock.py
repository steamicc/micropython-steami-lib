"""Mock tests of what the bus writes again by itself to a module that restarted (issue #940).

The background task of the library runs on the clock of the fake line, as the
timer of the board does: also inside the calls of the program.
"""

import itertools
import sys

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    SleepingSensor,
    cleanup_jacdac,
    load_jacdac,
)
from tests.fake_machine.jacdac_port import Port

LED = 0x1609D4F0
LED_STRIP = 0x126F00E0
SERVO = 0x12FC9103
POWER = 0x1FA4C95A
ACCELEROMETER = 0x1F140409
TEMPERATURE = 0x1421BAC7
HUMIDITY = 0x16C810B8
BOARD = b"\x31\x32\x33\x34\x35\x36\x37\x38"
BLUE = bytes([0, 0, 255] * 8)
RED = bytes([255, 0, 0] * 8)
DEFAULT_BRIGHTNESS = (1, 0x01, bytes([26]))
CAP_60 = (1, 0x07, b"\x3c\x00")
CAP_30 = (1, 0x07, b"\x1e\x00")
CAP_20 = (1, 0x07, b"\x14\x00")
ANGLE_30 = (1, 0x02, b"\x00\x00\x1e\x00")
ANGLE_90 = (1, 0x02, b"\x00\x00\x5a\x00")
ON = (1, 0x01, b"\x01")
RING = "943aa9036cc36b98"
TICK = 50_000


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def port(line):
    return Port(line)


@pytest.fixture
def jd(line, port):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(port)
    module._start_background(module._bus)
    line.plug(FakeJacdacDevice("e1b2c3d4e5f60718", [POWER]))  # no J05 hint
    yield module
    cleanup_jacdac()


def _ring(id_hex=RING, count=8, **kwargs):
    kwargs.setdefault("restarts", 5)
    return FakeJacdacDevice(id_hex, [LED], {0x182: bytes((count, 0))}, **kwargs)


def _servo(id_hex="a2b2c3d4e5f60718", **kwargs):
    kwargs.setdefault("restarts", 5)
    return FakeJacdacDevice(id_hex, [SERVO] * 2, **kwargs)


def _restart(line, fake):
    """The counter of the announces climbs, then falls: what a restart looks like."""
    fake.restarts = 5
    line.announce_all()
    line.clock.advance(TICK)
    fake.writes.clear()
    fake.commands.clear()
    fake.restarts = 1
    line.announce_all()


def _pixels(fake):
    return [payload for index, reg, payload in fake.writes if (index, reg) == (1, 0x02)]


def _replayed(port):
    """The frames sent in the background, but the announces of the board."""
    return [frame for frame, background in port.sent if background and frame[4:12] != BOARD]


def _timed(line, port):
    """The time of each frame the port sends from now on: [(ms, frame, background)]."""
    times = []
    send = port.send

    def timed(frame, background=False):
        times.append((line.clock.ticks_ms(), bytes(frame), background))
        send(frame, background)

    port.send = timed
    return times


# -- the ring


def test_ring_gets_its_image_back_without_any_call_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.set_brightness(50)
    ring.fill((0, 0, 255))
    _restart(line, fake)
    line.clock.advance(8 * TICK)  # the program sleeps, or is over
    assert fake.writes == [  # the cap before the pixels: never lit without it
        (1, 0x01, bytes([128])),
        CAP_60,
        (1, 0x02, BLUE),
    ]
    line.clock.advance(5_000_000)
    assert len(_pixels(fake)) == 1  # once per restart


def test_replayed_frames_ask_for_no_acknowledgement_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    jd.RgbRing().fill((0, 0, 255))
    _restart(line, fake)
    del port.sent[:]
    line.clock.advance(8 * TICK)
    frames = _replayed(port)
    assert len(frames) == 3
    assert {frame[3] for frame in frames} == {0x01}  # a command, without the ack flag
    assert {frame[4:12].hex() for frame in frames} == {RING}


def test_one_frame_per_tick_and_never_with_an_announce_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    line.clock.advance(30_000)
    del port.sent[:]
    times = _timed(line, port)
    begin = line.clock.us
    for turn in range(1, 12):  # 50 ms later in the period of the announces each time
        _restart(line, fake)
        line.clock.advance(2_400_000)
        ring.fill((0, 0, 255))  # a write of the program: the replays go on
        line.clock.advance(begin + turn * 2_550_000 - line.clock.us)
    background = [ms for ms, frame, flag in times if flag]
    assert len(_replayed(port)) == 33
    assert all(b - a >= 50 for a, b in itertools.pairwise(background))
    announces = [ms for ms, frame, flag in times if frame[4:12] == BOARD]
    assert all(b - a <= 600 for a, b in itertools.pairwise(announces))  # not held up


def test_nothing_is_replayed_while_an_answer_is_awaited_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    jd.RgbRing().fill((0, 0, 255))
    bus = jd.get_bus()
    mute = FakeJacdacDevice("0102030405060708", [0x1F274746], {0x101: b"\x01\x02"})
    line.plug(mute)
    bus.poll()
    device = bus._devices[mute.id]
    _restart(line, fake)
    del port.sent[:]
    ticks = []  # (an answer is awaited, frames sent by the tick)
    callback = port._callback

    def watched():
        waiting = bool(bus._wanted or bus._ack)
        before = len(port.sent)
        callback()
        ticks.append((waiting, len(port.sent) - before))

    port._callback = watched
    mute.silent = True
    for _ in range(4):  # 0.7 s with a question or a write pending
        device.mute = False
        assert bus.get(device, 1, 0x101) is None
        device.mute = False
        assert bus.set(device, 1, 0x101, b"\x00\x00") is False
    assert len([1 for waiting, sent in ticks if waiting]) >= 10
    assert {sent for waiting, sent in ticks if waiting} == {0}
    assert fake.writes == []
    line.clock.advance(10 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]  # late, not lost


def test_nothing_is_replayed_inside_another_frame_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    jd.RgbRing().fill((0, 0, 255))
    bus = jd.get_bus()
    _restart(line, fake)
    line.clock.advance(1000)  # the restart is read, nothing sent yet
    assert bus._plays  # something waits
    del port.sent[:]
    send = port.send
    nested = []

    def interrupted(frame, background=False):
        port.send = send
        port._next = 0  # the timer fires in the middle of the frame
        line.clock.advance(1000)
        nested.extend(port.sent)
        send(frame, background)

    port.send = interrupted
    bus.send(fake.id, 1, 0x80)
    assert nested == []
    line.clock.advance(10 * TICK)
    assert len(_replayed(port)) == 3


def test_ring_shows_what_was_shown_not_the_buffer_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    ring.set_pixel(0, (255, 0, 0))  # not sent: show() was not called
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert _pixels(fake) == [BLUE]


def test_ring_without_an_image_gets_its_settings_only_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    jd.RgbRing().num_pixels()
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60]


def test_the_cap_replayed_is_the_current_share_mock(jd, line, port):
    a, b = _ring("aa00000000000001"), _ring("bb00000000000002")
    line.plug(a)
    first = jd.RgbRing(0)
    first.fill((0, 0, 255))
    assert a.writes[-2:] == [CAP_60, (1, 0x02, BLUE)]
    line.plug(b)
    jd.RgbRing(1).fill((255, 0, 0))  # a second ring: 30 mA each
    assert CAP_30 in a.writes
    _restart(line, a)
    line.clock.advance(8 * TICK)
    assert a.writes == [DEFAULT_BRIGHTNESS, CAP_30, (1, 0x02, BLUE)]  # not the 60 mA of before


def test_ring_plugged_back_gets_its_image_back_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    jd.RgbRing().fill((0, 0, 255))
    line.unplug(fake)
    line.clock.advance(3_000_000)
    assert RING not in [d.id.hex() for d in jd.get_bus().devices()]
    fake.writes.clear()
    line.plug(fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]


def test_ring_plugged_back_after_the_budget_was_shared_again_mock(jd, line, port):
    # Its part went to the other ring meanwhile: the cap kept for it would be too high.
    a, b = _ring("aa00000000000001"), _ring("bb00000000000002")
    line.plug(a)
    line.plug(b)
    first, second = jd.RgbRing(0), jd.RgbRing(1)
    first.fill((0, 0, 255))
    second.fill((255, 0, 0))
    line.unplug(b)
    line.clock.advance(3_000_000)
    first.fill((0, 0, 255))  # alone: 60 mA for it
    assert a.writes[-2] == CAP_60
    b.writes.clear()
    line.plug(b)
    line.clock.advance(5_000_000)
    assert b.writes == []  # nothing by itself
    second.num_pixels()  # the next call shares the budget, then shows the image
    assert b.writes == [DEFAULT_BRIGHTNESS, CAP_30, (1, 0x02, RED)]
    assert a.writes[-1] == CAP_30


def test_a_second_restart_that_announces_the_same_counter_is_seen_mock(jd, line, port):
    # Issue #879: the module restarts again before its second announce. It announces 1
    # twice: the counter does not fall, but it climbs at every announce of a module that runs.
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    line.clock.advance(400_000)
    assert len(_pixels(fake)) == 1
    fake.restarts = 1
    fake.writes.clear()
    line.announce_all()
    line.clock.advance(2_500_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]


def test_a_second_restart_within_2_s_is_replayed_2_s_later_mock(jd, line, port):
    # A plug that bounces: the ring must not stay dark. Not at once either: a
    # restart caused by the image itself (an overload) would come back as fast.
    fake = _ring()
    line.plug(fake)
    jd.RgbRing().fill((0, 0, 255))
    line.clock.advance(30_000)
    times = _timed(line, port)
    _restart(line, fake)
    line.clock.advance(6 * TICK)
    assert len(_pixels(fake)) == 1
    _restart(line, fake)  # 0.35 s after the first one
    line.clock.advance(1_400_000)
    assert fake.writes == []  # held until 2 s after the last replay
    line.clock.advance(1_000_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]
    pixels = [ms for ms, frame, flag in times if flag and frame[14:16] == b"\x02\x20"]
    assert len(pixels) == 2
    assert pixels[1] - pixels[0] >= 2000


def test_a_restart_in_the_middle_of_a_replay_makes_a_whole_one_later_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    jd.RgbRing().fill((0, 0, 255))
    line.clock.advance(30_000)
    _restart(line, fake)
    for _ in range(40):  # until the first frame of the replay
        line.clock.advance(5000)
        if fake.writes:
            break
    assert fake.writes == [DEFAULT_BRIGHTNESS]
    _restart(line, fake)
    line.clock.advance(1_500_000)
    assert fake.writes == []  # no pixels on a ring that lost its cap, and no new replay yet
    line.clock.advance(1_000_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]


def test_a_time_out_of_the_range_of_the_ticks_does_not_hold_the_replay_mock(jd, line, port):
    # ticks_diff() is wrong past 6 days: a ring left alone that long would wait as many.
    fake = _ring()
    line.plug(fake)
    jd.RgbRing().fill((0, 0, 255))
    [play] = jd.get_bus()._plays.values()
    play[2] = line.clock.ticks_ms() + (1 << 29)  # the time the wait counts from, as after a wrap
    play[3] = 2000
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert _pixels(fake) == [BLUE]


def test_a_new_image_after_the_restart_wins_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    ring.fill((255, 0, 0))  # before the background wrote anything
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]
    line.clock.advance(5_000_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]  # nothing after it


def test_a_new_image_during_a_held_replay_wins_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    line.clock.advance(6 * TICK)
    _restart(line, fake)  # held: less than 2 s after the last replay
    line.clock.advance(4 * TICK)
    ring.fill((255, 0, 0))
    line.clock.advance(5_000_000)
    assert _pixels(fake) == [RED]


def test_a_new_image_asked_without_the_ring_forgets_the_old_one_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    line.unplug(fake)
    line.clock.advance(3_000_000)
    ring.fill((255, 0, 0))  # lost: no module
    fake.writes.clear()
    line.plug(fake)
    line.clock.advance(5_000_000)
    assert _pixels(fake) == []  # nothing stale comes back
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60]


def test_a_released_ring_gets_nothing_back_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    ring.release()
    assert jd.get_bus()._plays == {}  # nothing stays kept
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert fake.writes == []  # no image, and no setting either


def test_a_ring_released_after_its_restart_gets_nothing_back_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    port._next = line.clock.ticks_ms() + 1000  # the timer far: released before the replay
    _restart(line, fake)
    jd.get_bus().poll()
    ring.release()
    line.clock.advance(5_000_000)
    assert fake.writes == []
    assert _replayed(port) == []


def test_a_released_ring_keeps_nothing_when_the_budget_is_shared_again_mock(jd, line, port):
    # Its cap still follows the other rings, written by their calls: it may be lit.
    a, b = _ring("aa00000000000001"), _ring("bb00000000000002")
    line.plug(a)
    first = jd.RgbRing(0)
    first.fill((0, 0, 255))
    first.release()
    line.plug(b)
    a.writes.clear()
    jd.RgbRing(1).fill((255, 0, 0))
    assert a.writes == [CAP_30]
    assert (a.id, 1) not in jd.get_bus()._plays
    _restart(line, a)
    line.clock.advance(5_000_000)
    assert a.writes == []


def test_a_ring_its_object_left_gets_nothing_back_mock(jd, line, port):
    a, b = _ring("aa00000000000001"), _ring("bb00000000000002", count=12)
    line.plug(a)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    line.unplug(a)
    line.clock.advance(3_000_000)
    line.plug(b)
    assert ring.num_pixels() == 12  # the object goes to the other ring
    a.writes.clear()
    b.writes.clear()
    line.plug(a)
    line.clock.advance(5_000_000)
    assert a.writes == []  # no object would ever switch it off
    assert _pixels(b) == []  # and an image of 8 LEDs never goes to 12
    assert jd.get_bus()._plays.keys() == {(b.id, 1)}  # nothing kept for the ring left


def test_the_next_call_still_writes_everything_again_mock(jd, line, port):
    # The background frames are not acknowledged: the call after a restart cannot
    # tell that they arrived, and writes as before. Twice the same image: no harm.
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert ring.num_pixels() == 8
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)] * 2
    line.clock.advance(5_000_000)
    ring.num_pixels()
    assert len(fake.writes) == 6  # and nothing more, from the call or the background


def test_what_a_call_wrote_with_an_answer_is_not_replayed_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    assert ring.num_pixels() == 8  # at once: the call writes all, acknowledged
    line.clock.advance(5_000_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]
    assert _replayed(port) == []


class _Deaf(FakeJacdacDevice):
    """A ring that takes the writes of one register without the acknowledgement asked."""

    deaf = 0  # the register, 0 for none
    lost = 0  # the register whose writes do not even arrive

    def handle(self, data):
        if self.lost and data[14] | data[15] << 8 == 0x2000 | self.lost:
            return []
        out = super().handle(data)
        return [] if self.deaf and data[14] | data[15] << 8 == 0x2000 | self.deaf else out


def test_what_a_call_wrote_without_an_answer_is_replayed_mock(jd, line, port):
    fake = _Deaf(RING, [LED], {0x182: b"\x08\x00"}, restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    fake.lost = 0x07
    port._next = line.clock.ticks_ms() + 1000  # the timer far: the call writes first
    assert ring.num_pixels() == 8
    assert fake.writes == [DEFAULT_BRIGHTNESS]  # the cap never arrived: no pixels
    assert _replayed(port) == []
    fake.lost = 0
    fake.writes.clear()
    line.clock.advance(5_000_000)
    # All of it once more, the brightness too: the cap before the image.
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]


def test_four_restarts_in_a_row_without_a_call_make_three_replays_mock(jd, line, port):
    # A module that restarts because of what it gets (an overload) must not do so for
    # ever, also once the program is over: after three replays the bus waits for a call.
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    for _ in range(3):
        _restart(line, fake)
        line.clock.advance(2_500_000)
        assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]
    for _ in range(3):
        _restart(line, fake)
        line.clock.advance(10_000_000)
        assert fake.writes == []
    assert ring.num_pixels() == 8  # a call of the object: all written, acknowledged
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]
    _restart(line, fake)
    line.clock.advance(2_500_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]  # counted again


def test_a_write_of_the_program_starts_the_count_of_the_replays_again_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    for _ in range(2):
        _restart(line, fake)
        line.clock.advance(2_500_000)
        assert _pixels(fake) == [BLUE]
    ring.fill((255, 0, 0))
    for _ in range(3):  # five replays in all, never more than three in a row
        _restart(line, fake)
        line.clock.advance(2_500_000)
        assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]


def test_a_restart_held_does_not_count_as_a_replay_mock(jd, line, port):
    # Three restarts before the 2 s are over make one replay: two more may follow.
    fake = _ring()
    line.plug(fake)
    jd.RgbRing().fill((0, 0, 255))
    _restart(line, fake)
    line.clock.advance(6 * TICK)
    for _ in range(3):
        _restart(line, fake)
        line.clock.advance(6 * TICK)
        assert fake.writes == []
    line.clock.advance(2_500_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]
    _restart(line, fake)
    line.clock.advance(2_500_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]  # the third one
    _restart(line, fake)
    line.clock.advance(10_000_000)
    assert fake.writes == []


def test_the_first_replayed_frame_leaves_50_ms_after_the_restart_was_read_mock(jd, line, port):
    # A module that just announced itself may not take a write yet.
    fake = _ring()
    line.plug(fake)
    jd.RgbRing().fill((0, 0, 255))
    line.clock.advance(60_000)  # the announce of the board is not due for 400 ms
    times = _timed(line, port)
    _restart(line, fake)
    jd.get_bus().poll()  # read here
    read = line.clock.ticks_ms()
    port._next = read + 10  # and the timer fires 10 ms later
    line.clock.advance(300_000)
    replayed = [ms for ms, frame, flag in times if flag and frame[4:12] != BOARD]
    assert len(replayed) == 3
    assert 50 <= replayed[0] - read <= 110


def test_a_replayed_frame_leaves_1_ms_after_a_frame_of_the_board_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    jd.RgbRing().fill((0, 0, 255))
    bus = jd.get_bus()
    port._next = line.clock.ticks_ms() + 10_000  # no timer: the replay is called below
    _restart(line, fake)
    bus.poll()
    line.clock.advance(100_000)
    times = []
    send = port.send

    def timed(frame, background=False):
        start = line.clock.us
        send(frame, background)
        times.append((start, line.clock.us, background))

    port.send = timed
    bus.send(fake.id, 1, 0x80)
    bus._replay(line.clock.ticks_ms())
    assert [background for start, end, background in times] == [False, True]
    assert times[1][0] - times[0][1] >= 1000


def test_no_pixels_are_replayed_without_the_cap_before_them_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    bus = jd.get_bus()
    bus.poll()
    jd.RgbRing  # noqa: B018 (loads the file of the service)
    led = sys.modules["jacdac_rgbring"].LedService(bus, bus._devices[fake.id], 1)
    assert led.set_pixels(BLUE)  # as a driver that would not write the cap first
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert fake.writes == []


def test_brightness_asked_without_the_ring_is_the_one_replayed_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.set_brightness(100)
    ring.fill((0, 0, 255))
    line.unplug(fake)
    line.clock.advance(3_000_000)
    del port.sent[:]
    ring.set_brightness(5)  # kept, not sent: no module
    assert [frame for frame, background in port.sent if frame[4:12].hex() == RING] == []
    fake.writes.clear()
    line.plug(fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [(1, 0x01, bytes([13])), CAP_60, (1, 0x02, BLUE)]


def test_brightness_asked_for_a_ring_whose_part_was_shared_again_waits_mock(jd, line, port):
    a, b = _ring("aa00000000000001"), _ring("bb00000000000002")
    line.plug(a)
    line.plug(b)
    first, second = jd.RgbRing(0), jd.RgbRing(1)
    first.fill((0, 0, 255))
    second.fill((255, 0, 0))
    line.unplug(b)
    line.clock.advance(3_000_000)
    first.fill((0, 0, 255))  # alone: 60 mA for it
    del port.sent[:]
    before = line.clock.us
    second.set_brightness(5)
    assert port.sent == []  # no frame for a ring that is not there
    assert line.clock.us == before  # and no wait for its answer
    assert (b.id, 1) not in jd.get_bus()._plays
    b.writes.clear()
    line.plug(b)
    line.clock.advance(5_000_000)
    assert b.writes == []  # not even the brightness: nothing by itself
    second.num_pixels()
    assert b.writes == [(1, 0x01, bytes([13])), CAP_30, (1, 0x02, RED)]


def test_an_image_shown_without_the_ring_forgets_the_old_one_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    ring.set_pixel(0, (255, 0, 0))
    line.unplug(fake)
    line.clock.advance(3_000_000)
    ring.show()  # lost: no module
    fake.writes.clear()
    line.plug(fake)
    line.clock.advance(5_000_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60]


def test_a_call_in_the_middle_of_a_replay_writes_all_and_ends_it_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    line.clock.advance(30_000)
    _restart(line, fake)
    for _ in range(60):  # until the first frame of the replay
        line.clock.advance(5000)
        if fake.writes:
            break
    assert fake.writes == [DEFAULT_BRIGHTNESS]
    ring.fill((255, 0, 0))
    line.clock.advance(5_000_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS] * 2 + [CAP_60, (1, 0x02, RED)]


def test_a_ring_plugged_in_its_place_waits_for_a_call_mock(jd, line, port):
    a, b = _ring("aa00000000000001"), _ring("bb00000000000002")
    line.plug(a)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    line.unplug(a)
    line.clock.advance(3_000_000)
    line.plug(b)
    line.clock.advance(5_000_000)
    assert b.writes == []  # another module: nothing by itself
    assert ring.num_pixels() == 8
    assert b.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]  # step 1, same size


def test_a_ring_gone_before_its_replay_gets_nothing_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    bus = jd.get_bus()
    port._next = line.clock.ticks_ms() + 10_000  # the timer far
    _restart(line, fake)
    bus.poll()
    line.unplug(fake)
    line.clock.advance(2_500_000)
    bus.poll()
    assert fake.id not in bus._devices
    del port.sent[:]
    port._next = 0
    line.clock.advance(1_000_000)
    assert _replayed(port) == []  # no frame for a module that is not there
    assert bus._plays == {}  # and what was kept for it is dropped
    ring.set_brightness(5)  # without it: nothing to add to
    assert bus._plays == {}
    line.plug(fake)
    line.clock.advance(5_000_000)
    assert fake.writes == []
    assert ring.num_pixels() == 8  # the next call writes all
    assert fake.writes == [(1, 0x01, bytes([13])), CAP_60, (1, 0x02, BLUE)]


def test_nothing_is_replayed_to_another_service_at_the_same_index_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    jd.RgbRing().fill((0, 0, 255))
    fake.services = (SERVO,)  # as a module flashed again: same identifier
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert fake.writes == []  # a brightness would be a power-on of the servo
    assert _replayed(port) == []
    assert jd.get_bus()._plays == {}


def test_a_replayed_frame_lost_is_repaired_by_the_next_call_mock(jd, line, port):
    # Nothing tells the background that a frame was lost: the pixels follow a cap that
    # did not arrive. The next call of the object writes all, acknowledged.
    fake = _Deaf(RING, [LED], {0x182: b"\x08\x00"}, restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    fake.lost = 0x07
    line.clock.advance(8 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, (1, 0x02, BLUE)]
    fake.lost = 0
    fake.writes.clear()
    assert ring.num_pixels() == 8
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]


def test_a_restarted_ring_gets_the_new_cap_when_the_budget_is_shared_again_mock(jd, line, port):
    # Its object made no call since the restart: the sharing still writes to it, or the
    # three rings together would take more than the budget.
    a, b, c = _ring("aa00000000000001"), _ring("bb00000000000002"), _ring("cc00000000000003")
    line.plug(a)
    line.plug(b)
    jd.RgbRing(0).fill((0, 0, 255))
    jd.RgbRing(1).fill((255, 0, 0))
    _restart(line, a)
    line.clock.advance(8 * TICK)
    assert a.writes == [DEFAULT_BRIGHTNESS, CAP_30, (1, 0x02, BLUE)]
    line.plug(c)
    jd.RgbRing(2).fill((0, 255, 0))
    assert a.writes[3:] == [CAP_20]
    assert b.writes[-1] == CAP_20
    assert c.writes[-2] == CAP_20
    line.clock.advance(5_000_000)
    assert a.writes[3:] == [CAP_20]  # acknowledged: nothing more in the background


def test_the_sharing_writes_no_cap_to_another_service_at_the_same_index_mock(jd, line, port):
    a, b = _ring("aa00000000000001"), _ring("bb00000000000002")
    line.plug(a)
    jd.RgbRing(0).fill((0, 0, 255))
    a.services = (SERVO,)  # as a module flashed again: same identifier
    _restart(line, a)
    line.plug(b)
    del port.sent[:]
    jd.RgbRing(1).fill((255, 0, 0))
    assert a.writes == []
    assert [frame for frame, background in port.sent if frame[4:12] == a.id] == []


def _chosen_ring(jd, fake):
    """A ring object bound as choose() binds: to that module, and to no other one ever."""
    ring = jd.RgbRing(-1)
    ring._bound_once = True
    jd.get_bus()._holders[jd.RgbRing, -1] = fake.id
    return ring


def test_brightness_asked_of_a_released_ring_is_not_written_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = _chosen_ring(jd, fake)
    ring.fill((0, 0, 255))
    assert fake.writes[-1] == (1, 0x02, BLUE)
    ring.release()
    fake.writes.clear()
    del port.sent[:]
    ring.set_brightness(5)  # no module any more: the one it had gets nothing
    assert fake.writes == []
    assert port.sent == []
    assert ring.is_connected() is False


def test_an_image_not_acknowledged_is_written_again_50_ms_later_mock(jd, line, port):
    # No restart here: a frame lost three times. The program may never call again.
    fake = _Deaf(RING, [LED], {0x182: b"\x08\x00"}, restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    line.clock.advance(60_000)  # the announce of the board is not due for 400 ms
    fake.writes.clear()
    fake.lost = 0x02
    times = _timed(line, port)
    ring.fill((255, 0, 0))
    failed = line.clock.ticks_ms()
    assert fake.writes == []
    assert [flag for ms, frame, flag in times] == [False] * 3  # the three tries of the call
    fake.lost = 0
    line.clock.advance(8 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]  # all, in order
    again = [ms for ms, frame, flag in times if flag and frame[4:12] != BOARD]
    assert 50 <= again[0] - failed <= 100
    line.clock.advance(5_000_000)
    assert len(fake.writes) == 3  # once: a frame lost again waits for a call


def test_an_image_not_acknowledged_in_the_middle_of_a_replay_stays_due_mock(jd, line, port):
    fake = _Deaf(RING, [LED], {0x182: b"\x08\x00"}, restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    line.clock.advance(30_000)
    _restart(line, fake)
    for _ in range(60):  # until the replay sent the brightness and the cap
        line.clock.advance(5000)
        if len(fake.writes) == 2:
            break
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60]
    fake.lost = 0x02
    fake.writes.clear()
    ring.fill((255, 0, 0))  # the call writes all, but the image does not arrive
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60]
    fake.lost = 0
    fake.writes.clear()
    line.clock.advance(6 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]  # not left dark
    line.clock.advance(5_000_000)
    assert len(fake.writes) == 3


def test_an_image_not_acknowledged_does_not_wait_for_the_end_of_the_2_s_mock(jd, line, port):
    # The 2 s are for a module that restarts on what the background sends by itself.
    # Here the program asks, and its image must not come 2 s late.
    fake = _Deaf(RING, [LED], {0x182: b"\x08\x00"}, restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]  # replayed: 2 s begin
    fake.lost = 0x02
    ring.fill((255, 0, 0))
    fake.lost = 0
    fake.writes.clear()
    line.clock.advance(5 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]


def test_an_acknowledged_write_does_not_shorten_the_2_s_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    ring.set_brightness(50)  # acknowledged, 0.4 s after the replay
    _restart(line, fake)
    line.clock.advance(1_000_000)
    assert fake.writes == []  # still held
    line.clock.advance(1_500_000)
    assert fake.writes == [(1, 0x01, bytes([128])), CAP_60, (1, 0x02, BLUE)]


def test_images_not_acknowledged_are_written_again_three_times_in_a_row_mock(jd, line, port):
    fake = _Deaf(RING, [LED], {0x182: b"\x08\x00"}, restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert len(fake.writes) == 3  # a replay: the first of the three
    fake.lost = 0x02
    fake.deaf = 0x01  # and no call configures it again with an answer
    for turn in range(4):
        del port.sent[:]
        ring.show()
        line.clock.advance(8 * TICK)
        assert len(_replayed(port)) == (3 if turn < 2 else 0)


def test_a_write_again_before_the_restart_is_read_does_not_hold_the_replay_mock(jd, line, port):
    # A ring that restarted is deaf before it announces itself: what the call wrote and
    # the background wrote again are lost. Its announce must not wait 2 s for that.
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    line.clock.advance(60_000)
    fake.silent = True  # restarting
    fake.writes.clear()
    del port.sent[:]
    ring.fill((255, 0, 0))
    line.clock.advance(4 * TICK)
    assert len(_replayed(port)) == 3  # written again 50 ms later, to a deaf ring
    assert fake.writes == []
    fake.silent = False
    fake.restarts = 1
    times = _timed(line, port)
    line.announce_all()
    jd.get_bus().poll()
    read = line.clock.ticks_ms()
    line.clock.advance(6 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]
    replayed = [ms for ms, frame, flag in times if flag and frame[4:12] != BOARD]
    assert 50 <= replayed[0] - read <= 150
    # It counts as one of the three in a row all the same: one more, then none.
    _restart(line, fake)
    line.clock.advance(2_500_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]
    _restart(line, fake)
    line.clock.advance(10_000_000)
    assert fake.writes == []


def test_calls_not_acknowledged_do_not_start_the_count_of_the_replays_again_mock(jd, line, port):
    # A ring that restarts on what it gets and acknowledges nothing: the calls of the
    # program must not let the background write to it without end.
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    fake.acks = False
    del port.sent[:]
    for _ in range(5):
        _restart(line, fake)
        ring.fill((0, 0, 255))
        line.clock.advance(2_500_000)
    assert len(_replayed(port)) == 9  # three times the three frames, then no more
    fake.acks = True
    ring.fill((0, 0, 255))  # acknowledged: counted from there again
    _restart(line, fake)
    line.clock.advance(2_500_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]


def test_a_ring_object_displaced_does_not_show_its_old_image_again_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    first, second = jd.RgbRing(), jd.RgbRing()
    first.fill((0, 0, 255))
    second.fill((255, 0, 0))
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]
    fake.writes.clear()
    assert first.num_pixels() == 8  # its call writes the settings, not the blue of before
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60]
    line.clock.advance(5_000_000)
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]  # still the last asked
    fake.writes.clear()
    assert second.num_pixels() == 8  # the object that asked last writes its own
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]


def test_a_displaced_ring_object_that_dims_leaves_the_image_shown_last_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    first, second = jd.RgbRing(), jd.RgbRing()
    first.fill((255, 0, 0))
    second.fill((0, 0, 255))
    first.set_brightness(50)
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [(1, 0x01, bytes([128])), CAP_60, (1, 0x02, BLUE)]  # not dark


def test_a_ring_that_never_acknowledges_its_image_is_written_three_times_mock(jd, line, port):
    # It acknowledges the brightness and the cap of each call: that is not the whole
    # list. Whatever the number of calls, the background writes three times in a row.
    fake = _Deaf(RING, [LED], {0x182: b"\x08\x00"}, restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    fake.lost = 0x02
    del port.sent[:]
    for _ in range(20):
        ring.fill((255, 0, 0))
        line.clock.advance(300_000)
    assert len(_replayed(port)) == 9  # three times the three frames, then no more
    fake.lost = 0
    fake.writes.clear()
    ring.fill((255, 0, 0))  # settings and image acknowledged: counted from there again
    fake.lost = 0x02
    del port.sent[:]
    ring.fill((0, 0, 255))
    line.clock.advance(300_000)
    assert len(_replayed(port)) == 3


def test_settings_acknowledged_before_a_lost_image_do_not_start_the_count_mock(jd, line, port):
    # Each call after a restart has its brightness and its cap acknowledged, while the
    # image asked before is forgotten: not the whole list either.
    fake = _Deaf(RING, [LED], {0x182: b"\x08\x00"}, restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    fake.lost = 0x02
    del port.sent[:]
    for _ in range(5):
        _restart(line, fake)
        line.clock.advance(2_500_000)
        ring.fill((255, 0, 0))
        line.clock.advance(300_000)
    images = [frame for frame in _replayed(port) if frame[14:16] == b"\x02\x20"]
    assert len(images) == 3


def test_a_setting_acknowledged_after_a_lost_image_does_not_start_the_count_mock(jd, line, port):
    # The image the background wrote again was not acknowledged by anyone: a brightness
    # acknowledged after it is still not the whole list.
    fake = _Deaf(RING, [LED], {0x182: b"\x08\x00"}, restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    fake.lost = 0x02
    del port.sent[:]
    for _ in range(8):
        ring.show()
        line.clock.advance(300_000)
        ring.set_brightness(50)
        line.clock.advance(300_000)
    images = [frame for frame in _replayed(port) if frame[14:16] == b"\x02\x20"]
    assert len(images) == 3  # the three in a row, however often the program calls


def test_the_brightness_of_a_ring_is_the_one_asked_last_by_either_object_mock(jd, line, port):
    fake = _ring()
    line.plug(fake)
    first, second = jd.RgbRing(), jd.RgbRing()
    first.fill((255, 0, 0))
    second.fill((0, 0, 255))
    first.set_brightness(50)
    dimmed = (1, 0x01, bytes([128]))
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [dimmed, CAP_60, (1, 0x02, BLUE)]
    fake.writes.clear()
    assert second.num_pixels() == 8  # its call does not write its own older brightness
    assert fake.writes == [dimmed, CAP_60, (1, 0x02, BLUE)]
    line.clock.advance(5_000_000)
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [dimmed, CAP_60, (1, 0x02, BLUE)]  # and the next replay keeps it
    fake.writes.clear()
    second.set_brightness(10)  # asked by the other one now: the brightness of the ring
    assert fake.writes == [dimmed, CAP_60, (1, 0x02, BLUE), DEFAULT_BRIGHTNESS]
    fake.writes.clear()
    assert first.num_pixels() == 8  # not its own 50 of before
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60]


@pytest.mark.parametrize("percent, last", [(None, 204), (50, 128)])
def test_the_first_call_of_a_late_second_object_does_not_take_the_ring_over_mock(
    jd, line, port, percent, last
):
    # Only an object that shows an image displaces the image of the other one.
    fake = _ring()
    line.plug(fake)
    first = jd.RgbRing()
    first.set_brightness(80)
    first.fill((255, 0, 0))
    asked = (1, 0x01, bytes([204]))
    fake.writes.clear()
    second = jd.RgbRing()  # made late: it never wrote to the ring
    if percent is None:
        assert second.num_pixels() == 8
        assert fake.writes == [asked, CAP_60]  # the brightness asked last, not its own 26
    else:
        second.set_brightness(percent)
        assert fake.writes == [asked, CAP_60, (1, 0x01, bytes([last]))]
    asked = (1, 0x01, bytes([last]))
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [asked, CAP_60, (1, 0x02, RED)]  # the image of the first one
    fake.writes.clear()
    assert first.num_pixels() == 8  # still the one that writes its image
    assert fake.writes == [asked, CAP_60, (1, 0x02, RED)]
    fake.writes.clear()
    assert second.num_pixels() == 8
    assert fake.writes == [asked, CAP_60]
    second.fill((0, 0, 255))  # an image shown: the ring is its from now on
    line.clock.advance(5_000_000)
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [asked, CAP_60, (1, 0x02, BLUE)]
    fake.writes.clear()
    assert first.num_pixels() == 8
    assert fake.writes == [asked, CAP_60]


def test_the_first_call_of_a_late_second_object_does_not_take_the_strip_over_mock(jd, line, port):
    registers = {0x81: b"\x03\x00", 0x01: b"\x0f", 0x07: b"\xc8\x00"}
    fake = FakeJacdacDevice("b2b2c3d4e5f60718", [LED_STRIP], registers, restarts=5)
    line.plug(fake)
    first = jd.RgbStrip()
    first.set_brightness(80)
    first.fill((1, 2, 3))
    asked = (1, 0x01, bytes([204]))
    fake.writes.clear()
    fake.commands.clear()
    assert jd.RgbStrip().num_pixels() == 3
    assert fake.writes == [asked, CAP_60]
    assert fake.commands == []
    _restart(line, fake)
    line.clock.advance(10 * TICK)
    assert fake.writes == [asked, CAP_60]
    assert fake.commands == [(1, 0x81, _program([1, 2, 3] * 3))]
    fake.writes.clear()
    fake.commands.clear()
    assert first.num_pixels() == 3
    assert fake.writes == [asked, CAP_60]
    assert fake.commands == [(1, 0x81, _program([1, 2, 3] * 3))]


def test_a_write_again_does_not_shorten_the_2_s_of_the_next_restart_mock(jd, line, port):
    # The image written again leaves 50 ms later, but the 2 s after the frames replayed
    # for a restart still hold the replay of the next one.
    fake = _Deaf(RING, [LED], {0x182: b"\x08\x00"}, restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    line.clock.advance(30_000)
    times = _timed(line, port)
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]
    last = [ms for ms, frame, flag in times if flag and frame[4:12] != BOARD][-1]
    fake.lost = 0x02
    ring.fill((255, 0, 0))
    fake.lost = 0
    fake.writes.clear()
    line.clock.advance(4 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]  # written again
    del times[:]
    _restart(line, fake)  # about 0.7 s after the replay of the first restart
    line.clock.advance(1_000_000)
    assert fake.writes == []  # held
    line.clock.advance(1_500_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]
    again = [ms for ms, frame, flag in times if flag and frame[4:12] != BOARD]
    assert again[0] - last >= 2000


def test_a_write_not_acknowledged_leaves_a_held_replay_at_its_time_mock(jd, line, port):
    fake = _Deaf(RING, [LED], {0x182: b"\x08\x00"}, restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    line.clock.advance(30_000)
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]
    _restart(line, fake)  # held for 2 s
    fake.silent = True  # and deaf meanwhile
    ring.fill((255, 0, 0))
    fake.silent = False
    del port.sent[:]
    line.clock.advance(1_000_000)
    assert _replayed(port) == []  # not brought forward by the call
    line.clock.advance(1_500_000)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, RED)]


def test_the_wait_of_a_replay_passes_the_wrap_of_the_ticks_mock(line):
    # ticks_ms() wraps every 12 days on the board, and ticks_diff() takes small
    # integers only: a time computed past the wrap gave anything.
    period = 1 << 30
    half = period // 2

    def diff(a, b):
        assert -period <= a < period and -period <= b < period, "not a tick"
        return (a - b + half) % period - half

    clock = line.clock
    clock.us = (period - 1200) * 1000  # 1.2 s before the wrap, of the milliseconds
    jd = load_jacdac(clock=clock)
    try:
        jd.ticks_ms = lambda: clock.us // 1000 % period
        jd.ticks_us = lambda: clock.us % period
        jd.ticks_diff = diff
        port = Port(line)
        jd._bus = jd.Bus(port)
        jd._start_background(jd._bus)
        fake = _ring()
        line.plug(fake)
        jd.RgbRing().fill((0, 0, 255))
        _restart(line, fake)
        line.clock.advance(6 * TICK)
        assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]
        _restart(line, fake)  # held for 2 s, which end after the wrap
        line.clock.advance(1_400_000)
        assert clock.us // 1000 > period
        assert fake.writes == []
        line.clock.advance(1_000_000)
        assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]
    finally:
        cleanup_jacdac()


def test_no_replay_without_a_background_task_mock(line):
    jd = load_jacdac(clock=line.clock)
    try:
        port = Port(line, has_background=False)
        jd._bus = jd.Bus(port)
        jd._start_background(jd._bus)
        fake = _ring()
        line.plug(fake)
        ring = jd.RgbRing()
        ring.fill((0, 0, 255))
        _restart(line, fake)
        line.clock.advance(5_000_000)
        assert fake.writes == []
        assert ring.num_pixels() == 8  # the next call does it, as before
        assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60, (1, 0x02, BLUE)]
    finally:
        cleanup_jacdac()


# -- the strip


def _program(colors):
    return b"\xd0\xc0" + bytes((len(colors) // 3,)) + bytes(colors) + b"\xd5\x00"


class _Watched(list):
    """A list of commands that notes the writes already there at each one."""

    def __init__(self, seen, writes):
        super().__init__()
        self._seen = seen
        self._writes = writes

    def append(self, item):
        self._seen.append(list(self._writes))
        super().append(item)


def test_strip_runs_its_image_again_without_any_call_mock(jd, line, port):
    registers = {0x81: b"\x0f\x00", 0x01: b"\x0f", 0x07: b"\xc8\x00"}
    fake = FakeJacdacDevice("b2b2c3d4e5f60718", [LED_STRIP], registers, restarts=5)
    line.plug(fake)
    strip = jd.RgbStrip(length=3)
    strip.fill((1, 2, 3))
    strip.set_pixel(0, (9, 9, 9))  # not shown
    _restart(line, fake)
    fake.registers[(1, 0x81)] = b"\x0f\x00"  # as if the length did not last
    seen = []
    fake.commands = _Watched(seen, fake.writes)
    line.clock.advance(10 * TICK)
    assert fake.commands == [(1, 0x81, _program([1, 2, 3] * 3))]
    assert seen[0] == [(1, 0x81, b"\x03\x00"), DEFAULT_BRIGHTNESS, CAP_60]  # all before it
    assert {frame[3] for frame in _replayed(port)} == {0x01}
    line.clock.advance(5_000_000)
    assert len(fake.commands) == 1


def test_a_whole_strip_fits_in_one_replayed_frame_mock(jd, line, port):
    registers = {0x81: b"\x4b\x00", 0x01: b"\x0f", 0x07: b"\xc8\x00"}
    fake = FakeJacdacDevice("b2b2c3d4e5f60718", [LED_STRIP], registers, restarts=5)
    line.plug(fake)
    jd.RgbStrip().fill((1, 2, 3))
    _restart(line, fake)
    line.clock.advance(10 * TICK)
    assert fake.commands == [(1, 0x81, _program([1, 2, 3] * 75))]
    assert max(len(frame) for frame in _replayed(port)) <= 252


def _strip(length, **kwargs):
    registers = {0x81: bytes((length, 0)), 0x01: b"\x0f", 0x07: b"\xc8\x00"}
    return FakeJacdacDevice("b2b2c3d4e5f60718", [LED_STRIP], registers, restarts=5, **kwargs)


def test_strip_length_is_replayed_only_when_a_call_had_to_write_it_mock(jd, line, port):
    fake = _strip(3)
    line.plug(fake)
    jd.RgbStrip(length=3).fill((1, 2, 3))  # the module had this length already
    _restart(line, fake)
    line.clock.advance(10 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60]
    assert fake.commands == [(1, 0x81, _program([1, 2, 3] * 3))]


def test_strip_without_a_length_gets_none_back_mock(jd, line, port):
    fake = _strip(15)
    line.plug(fake)
    jd.RgbStrip().fill((1, 2, 3))
    _restart(line, fake)
    line.clock.advance(10 * TICK)
    assert fake.writes == [DEFAULT_BRIGHTNESS, CAP_60]
    assert fake.commands == [(1, 0x81, _program([1, 2, 3] * 15))]


def test_strip_before_a_first_image_gets_its_settings_only_mock(jd, line, port):
    fake = _strip(15)
    line.plug(fake)
    assert jd.RgbStrip(length=3).num_pixels() == 3
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert fake.writes == [(1, 0x81, b"\x03\x00"), DEFAULT_BRIGHTNESS, CAP_60]
    assert fake.commands == []


def test_a_new_strip_image_after_the_restart_wins_mock(jd, line, port):
    fake = _strip(3)
    line.plug(fake)
    strip = jd.RgbStrip()
    strip.fill((1, 2, 3))
    _restart(line, fake)
    strip.fill((4, 5, 6))  # before the background wrote anything
    line.clock.advance(5_000_000)
    assert fake.commands == [(1, 0x81, _program([4, 5, 6] * 3))]
    assert _replayed(port) == []


def test_strip_brightness_asked_without_it_is_the_one_replayed_mock(jd, line, port):
    fake = _strip(3)
    line.plug(fake)
    strip = jd.RgbStrip()
    strip.fill((1, 2, 3))
    line.unplug(fake)
    line.clock.advance(3_000_000)
    strip.set_brightness(100)
    fake.writes.clear()
    fake.commands.clear()
    line.plug(fake)
    line.clock.advance(10 * TICK)
    assert fake.writes == [(1, 0x01, b"\xff"), CAP_60]
    assert fake.commands == [(1, 0x81, _program([1, 2, 3] * 3))]


# -- the servo


def test_servo_gets_its_angle_back_without_any_call_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    jd.Servo().set_angle(30)
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [ANGLE_30, ON]  # the angle first: the arm goes straight to it
    assert {frame[3] for frame in _replayed(port)} == {0x01}
    line.clock.advance(5_000_000)
    assert fake.writes == [ANGLE_30, ON]  # once per restart


def test_each_output_of_the_servo_module_gets_its_angle_back_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    jd.Servo(output=1).set_angle(30)
    jd.Servo(output=2).set_angle(90)
    _restart(line, fake)
    line.clock.advance(10 * TICK)
    assert sorted(fake.writes) == [
        (1, 0x01, b"\x01"),
        ANGLE_30,
        (2, 0x01, b"\x01"),
        (2, 0x02, b"\x00\x00\x5a\x00"),
    ]
    for index in (1, 2):  # the angle before the power, on each output
        mine = [reg for i, reg, payload in fake.writes if i == index]
        assert mine == [0x02, 0x01]


def test_servo_before_a_first_angle_gets_nothing_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    jd.Servo().is_connected()
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert fake.writes == []


def test_a_new_angle_after_the_restart_wins_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    _restart(line, fake)
    servo.set_angle(90)
    line.clock.advance(5_000_000)
    assert fake.writes == [(1, 0x02, b"\x00\x00\x5a\x00"), ON]  # the old angle never follows


def test_same_servo_module_plugged_back_gets_its_angle_back_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    jd.Servo().set_angle(30)
    line.unplug(fake)
    line.clock.advance(3_000_000)
    fake.writes.clear()
    line.plug(fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [ANGLE_30, ON]


def test_a_servo_module_plugged_in_its_place_never_moves_mock(jd, line, port):
    a, b = _servo(), _servo(id_hex="b2b2c3d4e5f60718")
    line.plug(a)
    servo = jd.Servo()
    servo.set_angle(30)
    line.unplug(a)
    line.clock.advance(3_000_000)
    line.plug(b)
    line.clock.advance(5_000_000)
    assert b.writes == []  # no call: the object did not even take it
    assert servo.is_connected()
    line.clock.advance(5_000_000)
    assert b.writes == []
    a.writes.clear()
    line.plug(a)  # the first one comes back, free now: the object is on the other one
    line.clock.advance(5_000_000)
    assert a.writes == []


def test_a_new_angle_asked_without_the_servo_forgets_the_old_one_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    line.unplug(fake)
    line.clock.advance(3_000_000)
    servo.set_angle(90)  # lost: no module
    fake.writes.clear()
    line.plug(fake)
    line.clock.advance(5_000_000)
    assert fake.writes == []  # the arm does not go to an angle already replaced


def test_a_released_servo_gets_no_angle_back_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    servo.release()
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert fake.writes == []


def test_releasing_one_output_leaves_the_angle_of_the_other_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    first, second = jd.Servo(output=1), jd.Servo(output=2)
    first.set_angle(30)
    second.set_angle(90)
    second.release()
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert fake.writes == [ANGLE_30, ON]


def test_servo_gets_its_power_back_after_a_second_angle_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(10)
    servo.set_angle(30)  # the power is not written again: it is on
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [ANGLE_30, ON]  # an angle alone would leave the arm limp


def test_no_power_is_replayed_without_the_angle_before_it_mock(jd, line, port):
    # As when the timer fires inside set_angle(), the old angle forgotten already.
    fake = _servo()
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    _restart(line, fake)
    servo._lose()
    line.clock.advance(5_000_000)
    assert fake.writes == []


def test_two_objects_on_one_output_make_one_replay_of_the_last_angle_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    first, second = jd.Servo(), jd.Servo()
    first.set_angle(10)
    second.set_angle(90)
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert fake.writes == [ANGLE_90, ON]  # kept by service, not by object


def test_a_released_servo_keeps_nothing_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    servo.release()
    assert jd.get_bus()._plays == {}


def _deaf_servo():
    return _Deaf("a2b2c3d4e5f60718", [SERVO] * 2, restarts=5)


def test_an_angle_not_acknowledged_is_never_set_in_the_background_mock(jd, line, port):
    # Not as an image: an output switched on by itself, on an angle that maybe never
    # arrived, moves an arm. The servo stays off until the next call.
    fake = _deaf_servo()
    line.plug(fake)
    servo = jd.Servo()
    fake.lost = 0x02
    servo.set_angle(30)
    fake.lost = 0
    line.clock.advance(5_000_000)
    assert fake.writes == []
    assert _replayed(port) == []
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert fake.writes == []  # nor after a restart: this module never took that angle
    assert _replayed(port) == []
    servo.set_angle(30)  # the next call tries again
    assert fake.writes == [ANGLE_30, ON]


def test_a_new_angle_not_acknowledged_is_not_replayed_with_the_power_mock(jd, line, port):
    fake = _deaf_servo()
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    assert fake.writes == [ANGLE_30, ON]
    fake.lost = 0x02
    servo.set_angle(90)
    fake.lost = 0
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert fake.writes == []  # no power on an angle the module never acknowledged
    assert servo.is_connected()  # the next call sets it, acknowledged
    assert fake.writes == [ANGLE_90, ON]
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [ANGLE_90, ON]  # and then it goes back by itself


def test_a_power_not_acknowledged_is_not_replayed_mock(jd, line, port):
    fake = _deaf_servo()
    line.plug(fake)
    servo = jd.Servo()
    fake.lost = 0x01
    servo.set_angle(30)
    assert fake.writes == [ANGLE_30]
    fake.lost = 0
    line.clock.advance(5_000_000)
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert ON not in fake.writes
    servo.set_angle(30)
    assert fake.writes[-2:] == [ANGLE_30, ON]


def test_a_servo_object_displaced_does_not_set_its_old_angle_again_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    first, second = jd.Servo(), jd.Servo()
    first.set_angle(30)
    second.set_angle(90)
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [ANGLE_90, ON]
    fake.writes.clear()
    assert first.is_connected()  # its call must not move the arm back to 30
    assert fake.writes == []
    line.clock.advance(5_000_000)
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [ANGLE_90, ON]  # still the last angle asked
    fake.writes.clear()
    first.set_angle(30)  # asked again: its own from now on
    assert fake.writes == [ANGLE_30, ON]
    line.clock.advance(5_000_000)
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [ANGLE_30, ON]
    fake.writes.clear()
    assert second.is_connected()  # and the other one is the displaced one now
    assert fake.writes == []


def test_an_angle_not_acknowledged_drops_the_angle_of_the_other_object_mock(jd, line, port):
    # One state per output: the module may have taken the 90 it did not acknowledge,
    # so the 30 of the first object must not come back after a restart.
    fake = _deaf_servo()
    line.plug(fake)
    first, second = jd.Servo(), jd.Servo()
    first.set_angle(30)
    assert fake.writes == [ANGLE_30, ON]
    fake.deaf = 0x02
    second.set_angle(90)
    fake.deaf = 0
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert fake.writes == []
    assert _replayed(port) == []
    second.set_angle(90)  # acknowledged: kept from there on
    assert fake.writes == [ANGLE_90, ON]
    line.clock.advance(5_000_000)
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [ANGLE_90, ON]


def _angle_asked_without_the_module(jd, line, fake, other, bound):
    """30 acknowledged, module unplugged, 90 asked by `other`, module plugged back."""
    first = jd.Servo()
    first.set_angle(30)
    assert fake.writes == [ANGLE_30, ON]
    if bound:
        assert other.is_connected()
    line.unplug(fake)
    line.clock.advance(3_000_000)
    other.set_angle(90)  # lost: no module
    fake.writes.clear()
    line.plug(fake)
    line.clock.advance(5_000_000)
    return first


@pytest.mark.parametrize("bound", [True, False])
def test_an_angle_asked_without_the_module_by_another_object_drops_the_old_one_mock(
    jd, line, port, bound
):
    # Last writer wins, also for an object that never took the module: the holder of
    # its number and the object that asked last tell which output it means.
    fake = _servo()
    line.plug(fake)
    second = jd.Servo()
    first = _angle_asked_without_the_module(jd, line, fake, second, bound)
    assert fake.writes == []  # the arm does not go back to the 30 already replaced
    assert _replayed(port) == []
    assert first.is_connected()  # and the first object does not set its own again
    assert fake.writes == []
    second.set_angle(90)  # acknowledged: kept from there on
    assert fake.writes == [ANGLE_90, ON]
    line.clock.advance(5_000_000)
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [ANGLE_90, ON]


def test_an_angle_asked_without_a_module_that_also_held_a_ring_object_mock(jd, line, port):
    # A module with a LED service and servo outputs: the ring object that asked last on
    # it has no output, and is left alone.
    fake = FakeJacdacDevice("a3b2c3d4e5f60718", [LED, SERVO], {0x182: bytes((8, 0))})
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((1, 0, 0))
    ring.release()
    servo = jd.Servo()
    servo.set_angle(30)
    line.unplug(fake)
    line.clock.advance(3_000_000)
    servo.set_angle(90)  # lost: no module, and no error


def test_an_angle_asked_without_the_module_for_the_other_output_drops_nothing_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    _angle_asked_without_the_module(jd, line, fake, jd.Servo(output=2), False)
    assert fake.writes == [ANGLE_30, ON]


def test_an_angle_asked_without_the_module_for_another_number_drops_nothing_mock(jd, line, port):
    # Servo(1) never took a module: it cannot tell which one it means.
    fake = _servo()
    line.plug(fake)
    first = _angle_asked_without_the_module(jd, line, fake, jd.Servo(1), False)
    assert fake.writes == [ANGLE_30, ON]
    line.clock.advance(5_000_000)
    _restart(line, fake)
    assert first.is_connected()  # before the background: the first object kept its angle
    assert fake.writes == [ANGLE_30, ON]


def test_an_angle_asked_without_the_module_leaves_the_one_of_another_module_mock(jd, line, port):
    # The object that asked last on the module gone drives another module now: the
    # angle it asked there is not the one replaced.
    a, b = _servo(), _servo(id_hex="b2b2c3d4e5f60718")
    line.plug(b)
    moved = jd.Servo()
    moved.set_angle(30)  # on b
    line.unplug(b)
    line.clock.advance(3_000_000)
    line.plug(a)
    moved.set_angle(90)  # its module is gone: it takes a
    assert a.writes == [ANGLE_90, ON]
    line.plug(b)
    assert jd.Servo(1).is_connected()  # b again, held by another number
    line.unplug(b)
    line.clock.advance(3_000_000)
    jd.Servo(1).set_angle(45)  # lost: no module
    _restart(line, a)
    line.clock.advance(8 * TICK)
    assert a.writes == [ANGLE_90, ON]


def test_an_object_of_the_other_output_displaces_nothing_mock(jd, line, port):
    fake = _servo()
    line.plug(fake)
    first, second = jd.Servo(output=1), jd.Servo(output=2)
    first.set_angle(30)
    second.set_angle(90)
    _restart(line, fake)
    assert first.is_connected()  # before the background: the call writes, acknowledged
    assert fake.writes == [ANGLE_30, ON]


# -- the sensors of the kit B


def test_a_sleeping_sensor_is_woken_without_any_call_mock(jd, line, port):
    # Asleep, it tells no gesture: those made before the next call were lost.
    fake = SleepingSensor(
        line.clock, "c1b2c3d4e5f60718", [ACCELEROMETER], {0x101: bytes(12)}, stale=bytes(12)
    )
    fake.restarts = 5
    line.plug(fake)
    sensor = jd.Accelerometer()
    assert sensor.was_gesture("shake") is False
    fake._woken.clear()  # a restart puts it back to sleep
    _restart(line, fake)
    line.clock.advance(8 * TICK)
    assert fake.writes == [(1, 0x001, b"\x01")]
    line.clock.advance(1_000_000)
    assert fake.awake()
    line.emit(fake, 1, 0x8B)  # shake
    line.clock.advance(2 * TICK)
    assert sensor.was_gesture("shake") is True


def test_a_released_sensor_is_not_woken_again_mock(jd, line, port):
    fake = SleepingSensor(
        line.clock, "c1b2c3d4e5f60718", [ACCELEROMETER], {0x101: bytes(12)}, stale=bytes(12)
    )
    fake.restarts = 5
    line.plug(fake)
    sensor = jd.Accelerometer()
    assert sensor.was_gesture("shake") is False
    sensor.release()
    assert jd.get_bus()._plays == {}
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert fake.writes == []


def test_each_service_of_a_sensor_is_woken_once_mock(jd, line, port):
    fake = SleepingSensor(
        line.clock,
        "a1b2c3d4e5f60718",
        [TEMPERATURE, HUMIDITY],
        {(1, 0x101): b"\x00\x5a\x00\x00", (2, 0x101): b"\x00\xb6\x00\x00"},
    )
    fake.restarts = 5
    line.plug(fake)
    assert jd.EnvSensor().temperature() == pytest.approx(22.5)
    _restart(line, fake)
    line.clock.advance(5_000_000)
    assert sorted(fake.writes) == [(1, 0x001, b"\x01"), (2, 0x001, b"\x01")]


class _DeafSensor(_Deaf, SleepingSensor):
    pass


def test_a_wake_up_not_acknowledged_is_written_again_mock(jd, line, port):
    fake = _DeafSensor(
        line.clock, "c1b2c3d4e5f60718", [ACCELEROMETER], {0x101: bytes(12)}, stale=bytes(12)
    )
    fake.restarts = 5
    line.plug(fake)
    sensor = jd.Accelerometer()
    fake.lost = 0x01
    assert sensor.was_gesture("shake") is False
    assert fake.writes == []
    fake.lost = 0
    line.clock.advance(4 * TICK)
    assert fake.writes == [(1, 0x001, b"\x01")]  # no restart, and no other call
    line.clock.advance(5_000_000)
    assert fake.writes == [(1, 0x001, b"\x01")]


# -- what is never written again


def test_relay_is_never_closed_again_in_the_background_mock(jd, line, port):
    fake = FakeJacdacDevice("d1b2c3d4e5f60718", [0x183FE656], {0x001: b"\x00"}, restarts=5)
    line.plug(fake)
    relay = jd.Relay()
    relay.on()
    assert fake.writes == [(1, 0x01, b"\x01")]
    _restart(line, fake)
    line.clock.advance(10_000_000)
    line.unplug(fake)
    line.clock.advance(3_000_000)
    line.plug(fake)
    line.clock.advance(10_000_000)
    assert fake.writes == []
    assert _replayed(port) == []
    assert jd.get_bus()._plays == {}  # nothing of a relay is even kept


def test_haptic_never_vibrates_again_in_the_background_mock(jd, line, port):
    fake = FakeJacdacDevice("f1b2c3d4e5f60718", [0x183FC4A2], restarts=5)
    line.plug(fake)
    jd.Haptic().vibrate(400)
    assert len(fake.commands) == 1
    _restart(line, fake)
    line.clock.advance(10_000_000)
    assert fake.commands == []
    assert fake.writes == []
    assert _replayed(port) == []
    assert jd.get_bus()._plays == {}


def test_only_the_led_and_servo_services_and_the_sensors_keep_writes_mock(jd):
    """A new driver keeps nothing unless it says so: a relay must never join by accident."""
    for name in ("Relay", "Haptic", "RgbRing", "RgbStrip", "Servo", "PowerModule"):
        getattr(jd, name)  # loaded
    kept = {
        name: tuple(cls._AGAIN)
        for module in list(sys.modules.values())
        if getattr(module, "__name__", "").startswith("jacdac")
        for name, cls in vars(module).items()
        if isinstance(cls, type) and issubclass(cls, jd.Service) and cls._AGAIN
    }
    assert kept == {
        "LedService": (0x2001, 0x2007, None, 0x2002),
        "LedStripService": (0x2081, 0x2001, 0x2007, None, 0x0081),
        "ServoService": (None, 0x2002, 0x2001),
    }
