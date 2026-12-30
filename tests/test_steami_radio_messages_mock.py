"""Mock tests of the kit's messages in steami.Radio: send, receive, groups.

The frame codec is tested apart (test_steami_radio_msg_mock.py). Here Radio
runs over the fake clock and FakeBLE of tests/radio_rig.py: a message sent
mutes the scan and advertises each frame for 200 ms, 3 rounds; the messages
heard go to a queue of 8, read by receive().
"""

import runpy
import sys
import time
import types

import pytest

from tests import radio_rig
from tests.fake_machine.bluetooth import frame
from tests.test_steami_screen_golden_mock import record

rig = radio_rig.rig  # the fixture
ROOT = radio_rig.ROOT

OTHER = bytes((0xC0, 0x01, 0x02, 0x03, 0x04, 0x05))
THIRD = bytes((0xC0, 0x01, 0x02, 0x03, 0x04, 0x06))
SENDER = 0x1234  # "1234"
SENDER2 = 0xABCD  # "ABCD"
OWN = 0x37DE  # the last two bytes of the address of FakeBLE


def ad(data):
    """The AD structure of manufacturer data: the whole frame of a message."""
    return bytes((len(data) + 1, 0xFF)) + data


def frames_of(group, sender, msgid, kind, body):
    from steami import radio_msg

    return [ad(d) for d in radio_msg.encode(group, sender, msgid, kind, body)]


def hear_message(rig, sender, msgid, kind, body, group=0, addr=OTHER):
    """Put every frame of a message on the air, in order."""
    for f in frames_of(group, sender, msgid, kind, body):
        assert rig.ble.hear(addr, -50, f)


def listening(rig):
    radio = rig.Radio()
    radio.listen()
    assert rig.ble.scanning is not None
    return radio


def advertise_log(rig):
    """Wrap gap_advertise: a list of (ms, interval_us, data) of each call."""
    log = []
    real = rig.ble.gap_advertise

    def spy(interval_us, adv_data=None, **kw):
        log.append((rig.now, interval_us, None if adv_data is None else bytes(adv_data)))
        return real(interval_us, adv_data, **kw)

    rig.ble.gap_advertise = spy
    return log


# --------------------------------------------------
# Send
# --------------------------------------------------


def test_mock_send_mutes_listening(rig):
    radio = listening(rig)
    log = advertise_log(rig)
    scanned = []
    rig.on_ms = lambda: scanned.append(rig.ble.scanning is not None)
    start = rig.now
    radio.send("hello")
    rig.on_ms = None
    assert not any(scanned)  # never listening during the send
    expected = frames_of(0, OWN, 0, 0, b"hello")
    assert len(expected) == 1
    rounds = [e for e in log if e[2] is not None]
    assert [e[2] for e in rounds] == expected * 3
    assert all(e[1] == 30000 for e in rounds)
    # Each frame is held 200 ms: 3 rounds, then the advertisement stops.
    first = rounds[0][0]
    assert first - start <= 10  # the scan is stopped first
    assert [e[0] - first for e in rounds] == [0, 200, 400]
    assert log[-1] == (first + 600, None, None)
    assert rig.ble.advertising is None
    assert rig.ble.scanning is not None  # listening is back
    assert radio.sending() is False
    assert rig.ble.refused == []


def test_mock_send_several_frames_in_order_and_rounds(rig):
    radio = rig.Radio()
    log = advertise_log(rig)
    body = ("a" * 30).encode()
    start = rig.now
    radio.send("a" * 30)
    expected = frames_of(0, OWN, 0, 0, body)
    assert len(expected) == 2
    sent = [e[2] for e in log if e[2] is not None]
    assert sent == expected * 3
    assert 300 + 6 * 200 <= rig.now - start <= 300 + 6 * 200 + 20  # first listening, then send
    assert rig.ble.advertising is None
    assert rig.ble.scanning is not None  # listening started by itself, still on


def test_mock_send_resumes_state_advertising_and_listening(rig):
    radio = rig.Radio()
    radio.advertise("STeaMi-S", 7)
    radio.listen()
    radio.send("hi")
    # The state frame is back (or listening, per the alternation): no stuck phase.
    rig.advance(1000)
    assert rig.ble.refused == []
    phases = []
    for _ in range(40):
        rig.advance(50)
        advertising = rig.ble.advertising
        if advertising is not None:
            assert b"STeaMi-S" in advertising[1]  # the state frame, not the message
        phase = "A" if advertising is not None else "L" if rig.ble.scanning is not None else ""
        if phase and phases[-1:] != [phase]:
            phases.append(phase)
    # 2 s of turns of 300 ms: both alternate, several times.
    assert len(phases) >= 4


@pytest.mark.parametrize("drop", [0, 1], ids=["armed", "dropped"])
def test_mock_send_during_the_advertising_turn(rig, drop):
    radio = rig.Radio()
    radio.advertise("STeaMi-S", 7)
    radio.listen()
    while rig.ble.advertising is None or not rig.armed():
        rig.advance(1)
    rig.drop = drop  # the callback that ends this turn may be lost
    if drop:
        rig.advance(300)
        assert rig.ble.advertising is not None
        assert not rig.armed()
    assert radio.send("hi") is True
    seen = set()
    for _ in range(40):
        rig.advance(50)
        seen.add("A" if rig.ble.advertising is not None else "L")
    assert seen == {"A", "L"}
    assert rig.ble.refused == []


def refusing(rig, monkeypatch, refused):
    """The stack refuses the frames of messages for which refused(data) is true."""
    real = rig.ble.gap_advertise

    def gap_advertise(interval_us, adv_data=None, **kw):
        if adv_data is not None and refused(bytes(adv_data)):
            raise OSError(-524)
        return real(interval_us, adv_data, **kw)

    monkeypatch.setattr(rig.ble, "gap_advertise", gap_advertise)


def test_mock_send_tells_whether_the_message_went_out(rig, monkeypatch):
    radio = listening(rig)
    assert radio.send("hi") is True
    assert radio.send_value("ping", 3) is True
    refusing(rig, monkeypatch, lambda data: True)
    assert radio.send("hi") is False
    assert radio.send_value("ping", 3) is False


def test_mock_send_one_frame_refused_every_time_is_a_failure(rig, monkeypatch):
    radio = listening(rig)
    refusing(rig, monkeypatch, lambda data: data[7] >> 4 == 1)  # index 1 of the message
    assert radio.send("x" * 60) is False


def test_mock_send_a_frame_refused_once_is_repeated(rig):
    radio = listening(rig)
    rig.ble.fail_next = OSError(-524)
    assert radio.send("hi") is True


def test_mock_send_gives_back_the_hold_it_found(rig):
    radio = listening(rig)
    radio._hold = True  # scan() runs
    radio.send("hi")
    assert radio._hold is True


def test_mock_send_value_kinds(rig):
    radio = rig.Radio()
    log = advertise_log(rig)
    radio.send_value("n", 42)
    radio.send_value("f", 1.5)
    radio.send_value("t", "ok")
    sent = [e[2] for e in log if e[2] is not None]
    expected = (
        frames_of(0, OWN, 0, 1, b"n\x0042")
        + frames_of(0, OWN, 1, 2, b"f\x001.5")
        + frames_of(0, OWN, 2, 3, b"t\x00ok")
    )
    assert sent == [f for f in expected for _ in range(3)]


def test_mock_msgid_increments_and_wraps(rig, monkeypatch):
    monkeypatch.setattr(rig.steami.radio, "getrandbits", lambda bits: 255)
    radio = rig.Radio()
    log = advertise_log(rig)
    radio.send("a")
    radio.send("b")
    ids = [e[2][6] for e in log if e[2] is not None]  # [0] length, [1] 0xFF, then data
    assert ids[0] == 255 and ids[3] == 0


def test_mock_msgid_random_start(rig, monkeypatch):
    values = iter((3, 200))
    # 8 bits: the first message id; other widths: the jitter of the scan
    monkeypatch.setattr(
        rig.steami.radio, "getrandbits", lambda bits: next(values) if bits == 8 else 0
    )
    first = rig.Radio()
    second = rig.Radio()
    log = advertise_log(rig)
    first.send("a")
    first.end()  # one Radio at a time owns the scan
    second.send("b")
    ids = [e[2][6] for e in log if e[2] is not None]
    assert ids[0] == 3
    assert ids[3] == 200


def test_mock_send_too_long(rig):
    radio = rig.Radio()
    log = advertise_log(rig)
    with pytest.raises(ValueError, match="message of 129 bytes, 128 at most: shorten it"):
        radio.send("a" * 129)
    with pytest.raises(ValueError, match="message of 130 bytes, 128 at most"):
        radio.send("é" * 65)  # 2 bytes each
    with pytest.raises(ValueError, match="128 at most"):
        radio.send_value("n", "x" * 128)  # the name, a NUL and the value
    assert log == []
    assert rig.ble.calls == []
    radio.send("a" * 128)  # the limit is fine
    assert any(e[2] is not None for e in log)


def test_mock_send_value_rejects_bad_name(rig):
    radio = rig.Radio()
    with pytest.raises(ValueError):
        radio.send_value("a\x00b", 1)
    assert rig.ble.calls == []


def test_mock_send_without_the_radio_does_nothing(rig):
    rig.ble.fail_active = OSError("BLE timeout")
    radio = rig.Radio()
    radio.send("hello")
    radio.send_value("a", 1)
    assert radio.receive() is None
    assert radio.sending() is False
    assert rig.ble.calls == []


def test_mock_send_starts_listening_by_itself(rig):
    radio = rig.Radio()
    radio.send("x")
    rig.advance(1000)
    assert rig.ble.scanning is not None


def test_mock_listen_false_is_honoured_by_send(rig):
    radio = rig.Radio()
    radio.listen()
    radio.listen(False)
    rig.advance(1000)
    radio.send("x")
    radio.send_value("n", 1)
    radio.set_group(3)
    assert radio.receive() is None
    rig.advance(1000)
    assert rig.ble.scanning is None
    radio.listen()  # asked again: it listens
    rig.advance(100)
    assert rig.ble.scanning is not None


def test_mock_set_group_starts_listening(rig):
    radio = rig.Radio()
    radio.set_group(2)
    rig.advance(100)
    assert rig.ble.scanning is not None


def test_mock_receive_without_listen_hears_messages(rig):
    radio = rig.Radio()
    assert radio.receive() is None  # starts listening
    rig.advance(100)
    hear_message(rig, SENDER, 1, 0, b"hi")
    assert radio.receive() == (0, None, "hi", "1234")


def test_mock_send_without_listen_waits_for_quiet_air(rig):
    radio = rig.Radio()
    radio.set_group(0)  # listening starts here
    rig.advance(1000)
    t = rig.now
    hear_at(rig, [t, t + 200, t + 400], frames_of(0, SENDER, 1, 0, b"x")[0])
    rig.advance(100)
    first = first_frame_time(rig, radio)
    rig.on_ms = None
    assert first >= t + 400 + 300


def test_mock_first_message_listens_for_the_quiet_time(rig):
    radio = rig.Radio()  # never listened before
    start = rig.now
    first = first_frame_time(rig, radio)
    assert 300 <= first - start <= 330


def test_mock_set_group_then_send_listens_for_the_quiet_time(rig):
    radio = rig.Radio()
    start = rig.now
    radio.set_group(1)
    first = first_frame_time(rig, radio)
    assert 300 <= first - start <= 330


def test_mock_receive_then_send_listens_for_the_quiet_time(rig):
    radio = rig.Radio()
    start = rig.now
    assert radio.receive() is None
    first = first_frame_time(rig, radio)
    assert 300 <= first - start <= 330


def test_mock_explicit_listen_then_send_does_not_wait(rig):
    radio = rig.Radio()
    radio.listen()
    start = rig.now
    assert first_frame_time(rig, radio) - start <= 10


def test_mock_first_message_hears_a_board_during_that_time(rig):
    radio = rig.Radio()
    start = rig.now
    hear_at(rig, [start + 250], frames_of(0, SENDER, 1, 0, b"x")[0])
    first = first_frame_time(rig, radio)
    rig.on_ms = None
    assert first >= start + 250 + 300


def test_mock_message_while_already_listening_and_quiet_is_immediate(rig):
    radio = listening(rig)
    rig.advance(1000)
    start = rig.now
    assert first_frame_time(rig, radio) - start <= 10


def test_mock_send_value_bool_is_an_int(rig):
    radio = rig.Radio()
    log = advertise_log(rig)
    radio.send_value("ok", True)
    radio.send_value("ko", False)
    sent = [e[2] for e in log if e[2] is not None]
    expected = frames_of(0, OWN, 0, 1, b"ok\x001") + frames_of(0, OWN, 1, 1, b"ko\x000")
    assert sent == [f for f in expected for _ in range(3)]


@pytest.mark.parametrize(
    "name, value",
    [
        (5, 1),
        (None, 1),
        (b"n", 1),
        ("n", None),
        ("n", [1]),
        ("n", b"x"),
        ("n", float("nan")),
        ("n", float("inf")),
        ("n", -float("inf")),
    ],
)
def test_mock_send_value_rejects_bad_input(rig, name, value):
    radio = rig.Radio()
    with pytest.raises(ValueError):
        radio.send_value(name, value)
    assert [c for c in rig.ble.calls if "advertise" in str(c)] == []


def test_mock_send_rejects_a_non_text(rig):
    radio = rig.Radio()
    with pytest.raises(ValueError):
        radio.send(5)
    with pytest.raises(ValueError):
        radio.send(None)


def test_mock_last_msg_is_reset_when_the_air_is_quiet(rig):
    radio = listening(rig)
    rig.advance(1000)
    hear_message(rig, SENDER, 1, 0, b"old")
    assert radio._last_msg is not None
    rig.advance(300)
    radio.send("hi")
    assert radio._last_msg is None


# --------------------------------------------------
# Group
# --------------------------------------------------


def test_mock_set_group_range_and_frames(rig):
    radio = rig.Radio()
    with pytest.raises(ValueError):
        radio.set_group(-1)
    with pytest.raises(ValueError):
        radio.set_group(256)
    log = advertise_log(rig)
    radio.set_group(255)
    radio.send("g")
    assert next(e[2] for e in log if e[2] is not None) == frames_of(255, OWN, 0, 0, b"g")[0]


def test_mock_group_filter(rig):
    radio = listening(rig)
    radio.set_group(4)
    hear_message(rig, SENDER, 1, 0, b"zero", group=0)
    assert radio.receive() is None
    hear_message(rig, SENDER, 2, 0, b"four", group=4)
    assert radio.receive() == (0, None, "four", "1234")
    assert radio.receive() is None


# --------------------------------------------------
# Receive
# --------------------------------------------------


def test_mock_other_groups_do_not_fill_the_reassembler(rig):
    radio = listening(rig)
    first, second = frames_of(0, SENDER, 1, 0, b"y" * 30)
    assert rig.ble.hear(OTHER, -50, first)
    for sender in range(20):  # a whole room of another group, in incomplete messages
        assert rig.ble.hear(THIRD, -50, frames_of(7, sender, 1, 0, b"x" * 30)[0])
    assert radio._last_msg is not None  # its frames still keep the air busy
    assert rig.ble.hear(OTHER, -50, second)
    assert radio.receive() == (0, None, "y" * 30, "1234")


def test_mock_receive_before_anything_is_none(rig):
    radio = rig.Radio()
    assert radio.receive() is None


def test_mock_receive_fifo_order(rig):
    radio = listening(rig)
    hear_message(rig, SENDER, 1, 0, b"first")
    hear_message(rig, SENDER2, 1, 1, b"n\x0042", addr=THIRD)
    hear_message(rig, SENDER, 2, 3, b"t\x00" + "ç".encode())
    assert radio.receive() == (0, None, "first", "1234")
    assert radio.receive() == (1, "n", 42, "ABCD")
    assert radio.receive() == (3, "t", "ç", "1234")
    assert radio.receive() is None


def test_mock_receive_value_kinds(rig):
    radio = listening(rig)
    hear_message(rig, SENDER, 1, 2, b"pi\x003.5")
    hear_message(rig, SENDER, 2, 1, b"n\x00-7")
    assert radio.receive() == (2, "pi", 3.5, "1234")
    assert radio.receive() == (1, "n", -7, "1234")


def test_mock_sender_is_hex_with_leading_zeros(rig):
    radio = listening(rig)
    hear_message(rig, 0x00AB, 1, 0, b"x")
    assert radio.receive()[3] == "00AB"


def test_mock_queue_overflow(rig):
    radio = listening(rig)
    for i in range(9):
        hear_message(rig, SENDER, i, 0, bytes((0x41 + i,)))
    got = [radio.receive()[2] for _ in range(8)]
    assert got == ["B", "C", "D", "E", "F", "G", "H", "I"]  # "A" was lost
    assert radio.receive() is None


def test_mock_interleaved_senders_are_both_reassembled(rig):
    radio = listening(rig)
    one = frames_of(0, SENDER, 5, 0, ("é" * 30).encode())  # 60 bytes: 3 frames
    two = frames_of(0, SENDER2, 5, 0, ("z" * 50).encode())  # 3 frames
    assert len(one) == len(two) == 3
    for a, b in zip(one, two):
        assert rig.ble.hear(OTHER, -50, a)
        assert rig.ble.hear(THIRD, -50, b)
    got = {radio.receive(), radio.receive()}
    assert got == {(0, None, "é" * 30, "1234"), (0, None, "z" * 50, "ABCD")}
    assert radio.receive() is None


def test_mock_frames_out_of_order(rig):
    radio = listening(rig)
    fs = frames_of(0, SENDER, 9, 0, b"x" * 50)
    for f in reversed(fs):
        rig.ble.hear(OTHER, -50, f)
    assert radio.receive() == (0, None, "x" * 50, "1234")


def test_mock_restart_drops_partial_message(rig):
    radio = listening(rig)
    first, last = frames_of(0, SENDER, 1, 0, b"x" * 30)
    assert rig.ble.hear(OTHER, -50, first)
    assert radio.receive() is None

    radio.end()
    assert radio.begin()
    radio.listen()
    assert rig.ble.hear(OTHER, -50, last)
    assert radio.receive() is None

    assert rig.ble.hear(OTHER, -50, first)
    assert radio.receive() == (0, None, "x" * 30, "1234")


def test_mock_restart_forgets_completed_message_ids(rig):
    radio = listening(rig)
    hear_message(rig, SENDER, 1, 0, b"before")
    assert radio.receive() == (0, None, "before", "1234")

    radio.end()
    radio.listen()
    hear_message(rig, SENDER, 1, 0, b"after")
    assert radio.receive() == (0, None, "after", "1234")


def test_mock_repeated_rounds_give_one_message(rig):
    radio = listening(rig)
    for _ in range(3):
        hear_message(rig, SENDER, 1, 0, b"once")
    assert radio.receive() == (0, None, "once", "1234")
    assert radio.receive() is None


def test_mock_reboot_same_msgid(rig):
    radio = listening(rig)
    hear_message(rig, SENDER, 7, 0, b"before")
    assert radio.receive() == (0, None, "before", "1234")
    rig.advance(2000)
    hear_message(rig, SENDER, 7, 0, b"after")
    assert radio.receive() is None  # 2 s later: a repeat
    rig.advance(9000)
    hear_message(rig, SENDER, 7, 0, b"after")
    assert radio.receive() == (0, None, "after", "1234")  # 11 s later


def test_mock_malformed_body_is_dropped(rig):
    radio = listening(rig)
    hear_message(rig, SENDER, 1, 0, b"\xff\xfe")  # not UTF-8
    hear_message(rig, SENDER, 2, 1, b"no separator")
    hear_message(rig, SENDER, 3, 1, b"n\x00abc")  # not an integer
    hear_message(rig, SENDER, 4, 0, b"fine")
    assert radio.receive() == (0, None, "fine", "1234")
    assert radio.receive() is None


def test_mock_garbage_frames_do_not_raise(rig):
    radio = listening(rig)
    for data in (b"\x03\x00\x34\x12\x01\x00\x00", b"\x03\x00\x34\x12\x01\x21\x09ab"):
        rig.ble.hear(OTHER, -50, ad(data))
    assert radio.receive() is None


def test_mock_own_frames_are_ignored(rig):
    radio = listening(rig)
    for f in frames_of(0, SENDER, 1, 0, b"echo"):
        rig.ble.hear(rig.ble.mac, -20, f)
    assert radio.receive() is None


# --------------------------------------------------
# Messages and state frames side by side
# --------------------------------------------------


def test_mock_state_and_messages_coexist(rig):
    radio = listening(rig)
    rig.ble.hear(OTHER, -60, frame("KA", b"\x02hey"))
    hear_message(rig, SENDER, 1, 0, b"msg")
    assert radio.value("KA") == "hey"
    assert radio.receive() == (0, None, "msg", "1234")
    assert radio.receive() is None
    # A message frame is not a device: neither listed nor "received".
    assert radio.devices() == ["KA"]
    assert radio.received("KA") is True
    assert radio.received("KA") is False


def test_mock_state_values_that_start_with_the_marker_stay_values(rig):
    radio = listening(rig)
    rig.ble.hear(OTHER, -60, frame("A", b"\x03"))  # int8 3
    rig.ble.hear(THIRD, -60, frame("B", b"\x03\x01"))  # int16 259
    assert radio.value("A") == 3
    assert radio.value("B") == 259
    assert radio.receive() is None


def test_mock_message_frame_alone_adds_no_device(rig):
    radio = listening(rig)
    hear_message(rig, SENDER, 1, 0, b"msg")
    assert radio.devices() == []
    assert radio._table == {}


def test_mock_scan_still_works_and_ignores_messages(rig):
    radio = rig.Radio()
    rig.on_ms = lambda: (
        rig.ble.hear(OTHER, -60, frame("STeaMi-S", b"\x01\x02")) if rig.now == 10 else None
    )
    assert radio.scan(100) == 1
    rig.on_ms = None


# --------------------------------------------------
# Activity icons
# --------------------------------------------------


class FakeScreen(object):
    """A screen that records its drawing calls, as (method, args, kwargs)."""

    width = 240
    height = 240

    def __init__(self):
        self.calls = []

    def _rec(name):
        def call(self, *args, **kw):
            self.calls.append((name, args, kw))

        return call

    line = _rec("line")
    circle = _rec("circle")
    rect = _rec("rect")
    arc = _rec("arc")
    show = _rec("show")
    clear = _rec("clear")
    text = _rec("text")
    pixel = _rec("pixel")
    triangle = _rec("triangle")
    del _rec

    def drawn(self):
        return [c for c in self.calls if c[0] != "show"]


BAND = 24  # height // 10


def in_band(call):
    """True when a drawing call stays inside the band, at the top of the screen."""
    name, a, _kw = call
    if name == "line":
        return all(0 <= y < BAND for y in (a[1], a[3])) and all(0 <= x < 240 for x in (a[0], a[2]))
    if name in ("circle", "arc"):
        x, y, r = a[0], a[1], a[2]
        return y - r >= 0 and y + r < BAND and x - r >= 0 and x + r < 240
    if name == "rect":
        return a[1] >= 0 and a[1] + a[3] <= BAND and a[0] >= 0 and a[0] + a[2] <= 240
    return False


def is_clear(call):
    name, a, kw = call
    return name == "rect" and a == (0, 0, 240, BAND) and kw == {"color": (0, 0, 0), "fill": True}


def test_mock_activity_off_by_default(rig):
    radio = listening(rig)
    screen = FakeScreen()
    radio.send("hi")
    hear_message(rig, SENDER, 1, 0, b"hello")
    rig.advance(1000)
    assert radio.receive() is not None
    assert screen.calls == []


def test_mock_activity_send_and_receive(rig):
    radio = listening(rig)
    screen = FakeScreen()
    radio.show_activity(screen)
    assert screen.calls == []  # nothing drawn yet

    # Sending: the icon at the start, the band cleared at the end, show() after each.
    seen = []
    rig.on_ms = lambda: seen.append(len(screen.calls))
    radio.send("hi")
    rig.on_ms = None
    drawn = screen.drawn()
    assert drawn and all(in_band(c) or is_clear(c) for c in drawn)
    assert is_clear(drawn[-1])
    assert screen.calls[-1][0] == "show"
    assert not any(is_clear(c) for c in drawn[:-1])
    first_show = next(i for i, c in enumerate(screen.calls) if c[0] == "show")
    assert first_show > 0
    assert seen[0] > 0  # drawn before the first millisecond ran
    assert sum(1 for c in screen.calls if c[0] == "show") == 2
    assert any(not is_clear(c) for c in drawn)

    # Receiving: drawn by the first call after the message, cleared by the first one 500 ms later.
    screen.calls.clear()
    hear_message(rig, SENDER, 5, 0, b"hello")
    rig.advance(1)
    radio.devices()
    drawn = screen.drawn()
    assert drawn and all(in_band(c) for c in drawn)
    assert screen.calls[-1][0] == "show"
    assert len(radio._queue) == 1
    screen.calls.clear()
    rig.advance(498)
    radio.devices()
    assert screen.calls == []
    rig.advance(5)
    radio.devices()
    drawn = screen.drawn()
    assert len(drawn) == 1 and is_clear(drawn[0])
    assert screen.calls[-1][0] == "show"
    rig.advance(2000)
    radio.devices()
    assert len(screen.drawn()) == 1  # nothing more

    # The icons differ in a stated way: waves to the right (sweep from 45 deg)
    # for sending, to the left (from 225 deg) with a filled dot for receiving.
    sent = FakeScreen()
    radio.show_activity(sent)
    radio.send("x")
    got = FakeScreen()
    radio.show_activity(got)
    hear_message(rig, SENDER, 6, 0, b"yo")
    radio.devices()
    out_arcs = [c for c in sent.calls if c[0] == "arc"]
    in_arcs = [c for c in got.calls if c[0] == "arc"]
    assert len(out_arcs) == len(in_arcs) == 3
    assert {c[1][3] for c in out_arcs} == {45}
    assert {c[1][3] for c in in_arcs} == {225}
    assert not [c for c in sent.calls if c[0] == "circle"]
    dots = [c for c in got.calls if c[0] == "circle"]
    assert len(dots) == 1 and dots[0][2]["fill"] is True


def test_mock_activity_off_forgets_the_screen(rig):
    radio = listening(rig)
    screen = FakeScreen()
    radio.show_activity(screen)
    radio.show_activity(screen, False)
    radio.send("hi")
    hear_message(rig, SENDER, 5, 0, b"hello")
    rig.advance(1000)
    assert screen.calls == []


def test_mock_activity_not_drawn_from_the_irq(rig):
    radio = listening(rig)
    screen = FakeScreen()
    radio.show_activity(screen)
    hear_message(rig, SENDER, 5, 0, b"hello")
    assert screen.calls == []


def test_mock_activity_only_drawn_by_the_calls_of_the_program(rig):
    # A timer callback could run in the middle of the program's own drawing.
    radio = listening(rig)
    screen = FakeScreen()
    radio.show_activity(screen)
    hear_message(rig, SENDER, 5, 0, b"hello")
    rig.advance(2000)
    assert screen.calls == []
    assert radio.receive() == (0, None, "hello", "1234")
    assert screen.drawn() and not is_clear(screen.drawn()[-1])
    screen.calls.clear()
    rig.advance(2000)
    assert screen.calls == []  # the icon also goes at a call
    assert radio.receive() is None
    assert [is_clear(c) for c in screen.drawn()] == [True]


def test_mock_activity_a_send_replaces_a_pending_icon(rig):
    radio = listening(rig)
    screen = FakeScreen()
    radio.show_activity(screen)
    hear_message(rig, SENDER, 5, 0, b"hello")
    radio.send("hi")
    screen.calls.clear()
    assert radio.receive() == (0, None, "hello", "1234")
    assert screen.calls == []


class BrokenScreen(FakeScreen):
    """A screen whose bus fails: show() raises."""

    def show(self):
        raise OSError("bus error")


def test_mock_activity_broken_screen_never_breaks_the_radio(rig):
    radio = rig.Radio()
    radio.advertise("STeaMi-S", 7)
    radio.listen()
    radio.show_activity(BrokenScreen())
    radio.send("hi")
    assert radio._hold is False and radio._sending is False
    assert radio.sending() is False
    rig.advance(1000)
    assert rig.ble.refused == []
    assert rig.ble.advertising is not None or rig.ble.scanning is not None
    # A message still enters the queue, and the timers survive the failing draw.
    for _ in range(40):
        rig.advance(50)
        if rig.ble.scanning is not None:
            break
    assert rig.ble.scanning is not None
    hear_message(rig, SENDER, 9, 0, b"hello")
    assert radio.receive() == (0, None, "hello", "1234")
    rig.advance(600)
    assert radio.receive() is None


def test_mock_activity_screen_without_methods(rig):
    radio = listening(rig)
    radio.show_activity(object())  # no width, no show(): drawing is best effort
    radio.send("hi")
    assert radio._hold is False and radio._sending is False
    hear_message(rig, SENDER, 5, 0, b"hello")
    rig.advance(600)
    assert radio.receive() is not None


def _shown_icon(rig, radio, screen):
    radio.show_activity(screen)
    hear_message(rig, SENDER, 5, 0, b"hello")
    radio.devices()  # drawn, not yet cleared
    assert screen.drawn() and not is_clear(screen.drawn()[-1])
    screen.calls.clear()


def test_mock_activity_off_clears_a_shown_icon(rig):
    radio = listening(rig)
    screen = FakeScreen()
    _shown_icon(rig, radio, screen)
    radio.show_activity(screen, False)
    assert [is_clear(c) for c in screen.drawn()] == [True]
    rig.advance(1000)
    radio.devices()
    assert len(screen.drawn()) == 1  # nothing more to clear


def test_mock_activity_other_screen_clears_the_old_one(rig):
    radio = listening(rig)
    old, new = FakeScreen(), FakeScreen()
    _shown_icon(rig, radio, old)
    radio.show_activity(new)
    assert [is_clear(c) for c in old.drawn()] == [True]
    assert new.calls == []
    rig.advance(1000)
    radio.devices()
    assert new.calls == [] and len(old.drawn()) == 1


def test_mock_activity_end_clears_a_shown_icon(rig):
    radio = listening(rig)
    screen = FakeScreen()
    _shown_icon(rig, radio, screen)
    radio.end()
    assert [is_clear(c) for c in screen.drawn()] == [True]
    rig.advance(1000)
    assert len(screen.drawn()) == 1


def _icon_128(radio, out):
    """Pixels of the icon on the 128 px screen, drawn by the real steami_screen."""

    def script(screen):
        radio._screen = screen
        radio._icon(out)

    try:
        calls = record(script)
    finally:
        radio._screen = None
    lit = set()
    for name, *args in calls:
        if name == "pixel":
            lit.add((args[0], args[1]))
        elif name == "fill_rect":
            x, y, w, h = args[:4]
            lit |= {(x + i, y + j) for i in range(w) for j in range(h)}
        else:
            assert name == "show"
    return lit


def test_mock_activity_icon_is_readable_on_a_128_px_screen(rig):
    # Issue #733: the three waves touched each other, a blot without a direction.
    radio = listening(rig)
    sent, got = _icon_128(radio, True), _icon_128(radio, False)
    for lit in (sent, got):
        assert min(y for _, y in lit) >= 0 and max(y for _, y in lit) < 128 // 10
        assert abs(sum(x for x, _ in lit) / len(lit) - 64) <= 4
    # Across the middle: waves of one pixel, two dark pixels or more between them.
    middle = sorted(x for x, y in sent if y == 6)
    assert len(middle) == 2 and middle[1] - middle[0] >= 3
    # The one received: the same waves turned to the left, and a dot on their right.
    waves = {(128 - x, y) for x, y in sent}
    assert waves < got
    dot = got - waves
    assert dot and min(x for x, _ in dot) > max(x for x, y in waves if y == 6) + 1


def test_mock_activity_no_clear_when_no_icon_shown(rig):
    radio = listening(rig)
    screen = FakeScreen()
    radio.show_activity(screen)
    radio.show_activity(screen, False)
    radio.end()
    assert screen.calls == []


def test_mock_activity_failing_screen_on_the_rx_clear_path(rig):
    # The icon is drawn, then the bus fails: the clear must not reach the program.
    radio = listening(rig)
    screen = FakeScreen()
    _shown_icon(rig, radio, screen)
    failed = []

    def show():
        failed.append(rig.now)
        raise OSError("bus error")

    screen.show = show
    rig.advance(600)
    assert radio.receive() is not None
    assert [is_clear(c) for c in screen.drawn()] == [True] and len(failed) == 1
    assert radio.receive() is None
    assert len(failed) == 1  # not tried again


@pytest.mark.parametrize(
    ("message", "value", "unit"),
    [
        # On one line, "temperature -123.5" was cut to a value that looks right.
        ((2, "temperature", -123.5, "ABCD"), "-123.5", "temperature"),
        ((1, "a name longer than the line", 7, "ABCD"), "7", "a name longe..."),
        ((0, None, "123456789012345", "ABCD"), "123456789012345", None),
        ((0, None, "temperature: -123.5", "ABCD"), "temperature:...", None),
    ],
)
def test_mock_example_shows_the_last_message_on_the_screen(monkeypatch, message, value, unit):
    screen = FakeScreen()
    screen.begin = screen.title = screen.subtitle = lambda *a: None
    screen.value = lambda *a, **kw: screen.calls.append(("value", a, kw))
    inbox = [(1, "ping", 1, "1234"), message]

    def yes(*args):
        return True

    def nothing(*args):
        return None

    radio = types.SimpleNamespace(
        begin=yes,
        listen=yes,
        set_group=nothing,
        show_activity=nothing,
        end=nothing,
        name=lambda: "STeaMi-0001",
        receive=lambda: inbox.pop(0) if inbox else None,
    )
    buttons = types.SimpleNamespace(begin=yes, was_pressed=lambda name: False)

    loops = []

    def sleep_ms(ms):
        loops.append(ms)
        if len(loops) == 3:
            raise KeyboardInterrupt

    fake = types.ModuleType("steami")
    fake.Radio, fake.Buttons, fake.Screen = lambda: radio, lambda: buttons, lambda: screen
    monkeypatch.setitem(sys.modules, "steami", fake)
    monkeypatch.setattr(time, "sleep_ms", sleep_ms, raising=False)
    runpy.run_path(str(ROOT / "lib" / "steami" / "examples" / "radio_messages.py"))

    # Only the last of the messages drained together is drawn, once.
    values = [c for c in screen.calls if c[0] == "value"]
    assert [(c[1][:2], c[2]["label"]) for c in values] == [((value, unit), "From ABCD")]
    # Neither a clear() after the first screen nor the rectangle wipes the radio icon.
    assert [c[0] for c in screen.calls].count("clear") == 1
    assert [c[0] for c in screen.calls[-3:]] == ["rect", "value", "show"]
    _, y, _, h = screen.calls[-3][1][:4]
    assert y >= screen.height // 10
    assert y + h <= screen.height


# --------------------------------------------------
# Listen before talking
# --------------------------------------------------


def first_frame_time(rig, radio, text="hi"):
    log = advertise_log(rig)
    radio.send(text)
    return next(e for e in log if e[2] is not None)[0]


def hear_at(rig, times, frame_bytes, addr=OTHER):
    """Hear one frame at each given instant (ms) of the fake clock."""
    pending = list(times)

    def tick():
        if pending and rig.now >= pending[0]:
            pending.pop(0)
            rig.ble.hear(addr, -50, frame_bytes)

    rig.on_ms = tick


def test_mock_send_waits_while_other_board_sends(rig):
    radio = listening(rig)
    rig.advance(1000)
    t = rig.now
    # Another board (and a group that is not ours) is heard at t, t+200, t+400.
    hear_at(rig, [t, t + 200, t + 400], frames_of(7, SENDER, 1, 0, b"x")[0])
    rig.advance(100)
    first = first_frame_time(rig, radio)
    rig.on_ms = None
    assert first >= t + 400 + 300
    assert first <= t + 400 + 300 + 20


def test_mock_send_immediate_when_quiet(rig):
    radio = listening(rig)
    rig.advance(1000)
    hear_message(rig, SENDER, 1, 0, b"old")
    rig.advance(300)
    start = rig.now
    assert first_frame_time(rig, radio) - start <= 10


def test_mock_send_wait_capped(rig):
    radio = listening(rig)
    rig.advance(1000)
    t = rig.now
    hear_at(rig, list(range(t, t + 6000, 100)), frames_of(0, SENDER, 1, 0, b"other")[0])
    rig.advance(50)
    start = rig.now
    first = first_frame_time(rig, radio)
    rig.on_ms = None
    assert start + 3000 <= first <= start + 3020


def test_mock_state_frames_do_not_block(rig):
    radio = listening(rig)
    rig.advance(1000)
    t = rig.now
    hear_at(rig, list(range(t, t + 2000, 50)), frame("KA", b"\x02hey"))
    first = first_frame_time(rig, radio)
    rig.on_ms = None
    assert first - t <= 10


def test_mock_reply_right_after_receive(rig):
    # The client sends 3 rounds; the server answers as soon as it has the
    # message. The answer waits for the client to finish, then arrives.
    radio = listening(rig)  # this is the server
    client = frames_of(0, SENDER, 5, 0, b"REQ")
    times = [rig.now + 10 + 200 * i for i in range(3)]  # the 3 rounds of the client
    hear_at(rig, times, client[0])
    message = None
    while message is None and rig.now < times[0] + 2000:
        message = radio.receive()
        rig.advance(10)
    assert message is not None and message[2] == "REQ"
    log = advertise_log(rig)
    radio.send("RSP")  # at once, no delay chosen by the program
    rig.on_ms = None
    first = next(e for e in log if e[2] is not None)[0]
    assert first >= times[-1] + 300  # the client had finished sending


# --------------------------------------------------
# Sniff mode (raw kit frames)
# --------------------------------------------------


def test_mock_sniff_hears_all_groups_without_dedup(rig):
    from steami import radio_msg

    radio = rig.Radio()
    radio.set_group(5)
    assert radio.receive_frame() is None
    radio.sniff(True)
    assert rig.ble.scanning is not None

    raw0 = radio_msg.encode(0, SENDER, 1, 0, b"hi")[0]
    raw7 = radio_msg.encode(7, SENDER2, 2, 0, b"yo")[0]
    raw255 = radio_msg.encode(255, SENDER, 3, 0, b"")[0]

    assert rig.ble.hear(OTHER, -55, ad(raw0))
    assert rig.ble.hear(OTHER, -58, ad(raw0))  # duplicate: kept as-is
    assert rig.ble.hear(THIRD, -62, ad(raw7))
    assert rig.ble.hear(OTHER, -70, ad(raw255))

    assert radio.receive_frame() == (raw0, -55)
    assert radio.receive_frame() == (raw0, -58)
    assert radio.receive_frame() == (raw7, -62)
    assert radio.receive_frame() == (raw255, -70)
    assert radio.receive_frame() is None
    assert radio.receive() is None


def test_mock_sniff_ignores_non_kit_and_own_frames(rig):
    from steami import radio_msg

    radio = rig.Radio()
    radio.sniff(True)

    # State frames (even starting with 0x03), other manufacturers, no data, own address.
    assert rig.ble.hear(OTHER, -50, frame("STeaMi-A", b"\x03"))
    assert rig.ble.hear(OTHER, -50, frame("STeaMi-A", b"\x03\x00"))
    assert rig.ble.hear(OTHER, -50, frame("STeaMi-A", b"\x02hello"))
    assert rig.ble.hear(OTHER, -50, ad(b"\x04\x00\x01\x02\x03\x04\x05\x06"))
    assert rig.ble.hear(OTHER, -50, frame("Phone"))
    raw = radio_msg.encode(0, SENDER, 1, 0, b"ok")[0]
    assert rig.ble.hear(rig.ble.mac, -40, ad(raw))  # own MAC ignored
    assert radio.receive_frame() is None
    assert radio.devices() == []

    # Valid kit frame passes through.
    assert rig.ble.hear(OTHER, -48, ad(raw))
    assert radio.receive_frame() == (raw, -48)


def test_mock_sniff_stops_advertising_and_blocks_emission(rig):
    radio = rig.Radio()
    radio.advertise("STeaMi-S", 42)
    assert rig.ble.advertising is not None

    radio.sniff(True)
    assert rig.ble.advertising is None
    assert rig.ble.scanning is not None

    log = advertise_log(rig)
    radio.advertise("STeaMi-S", 99)
    radio.send("secret")
    radio.send_value("x", 1)
    rig.advance(2000)
    assert log == []
    assert rig.ble.advertising is None
    assert rig.ble.scanning is not None


def test_mock_sniff_false_returns_to_normal_mode(rig):
    from steami import radio_msg

    radio = rig.Radio()
    radio.advertise("STeaMi-S", 7)
    radio.listen()
    radio.sniff(True)
    assert rig.ble.advertising is None
    assert rig.ble.scanning is not None

    radio.sniff(False)
    rig.advance(1000)
    # Normal alternation and message reception resume.
    assert rig.ble.advertising is not None or rig.ble.scanning is not None
    # Wait for a listening phase and verify normal receive() works again.
    for _ in range(40):
        if rig.ble.scanning is not None:
            break
        rig.advance(25)
    assert rig.ble.scanning is not None
    raw = radio_msg.encode(0, SENDER, 9, 0, b"back")[0]
    assert rig.ble.hear(OTHER, -50, ad(raw))
    assert radio.receive_frame() is None
    assert radio.receive() == (0, None, "back", "1234")


def test_mock_sniff_false_stops_when_idle_before(rig):
    radio = rig.Radio()
    radio.sniff(True)
    assert rig.ble.scanning is not None
    radio.sniff(False)
    rig.advance(600)
    assert rig.ble.scanning is None
    assert rig.ble.advertising is None


def test_mock_sniff_queue_overflow_drops_oldest(rig):
    from steami import radio_msg

    radio = rig.Radio()
    radio.sniff(True)
    frames = [radio_msg.encode(0, SENDER, i, 0, b"x")[0] for i in range(20)]
    for i, raw in enumerate(frames):
        assert rig.ble.hear(OTHER, -50 - i, ad(raw))
    got = []
    while True:
        item = radio.receive_frame()
        if item is None:
            break
        got.append(item)
    assert got == [(frames[i], -50 - i) for i in range(4, 20)]


def test_mock_sniff_idempotent_and_end_clears(rig):
    from steami import radio_msg

    radio = rig.Radio()
    radio.sniff(True)
    raw = radio_msg.encode(0, SENDER, 1, 0, b"a")[0]
    assert rig.ble.hear(OTHER, -50, ad(raw))
    radio.sniff(True)  # idempotent: keeps queued frame
    assert radio.receive_frame() == (raw, -50)

    assert rig.ble.hear(OTHER, -50, ad(raw))
    radio.end()
    assert radio.receive_frame() is None


def test_mock_sniff_without_radio(rig):
    rig.ble.fail_active = OSError("no BLE")
    radio = rig.Radio()
    radio.sniff(True)
    assert radio.receive_frame() is None


# --------------------------------------------------
# Advertising while the others send messages
# --------------------------------------------------


def on_air(rig, frames, start, addr=OTHER, rounds=3):
    """Another board sends frames from start: 200 ms each, one advertisement every 40 ms."""

    def tick():
        at = rig.now - start
        if at >= 0 and at % 40 == 0 and at < rounds * len(frames) * 200:
            rig.ble.hear(addr, -50, frames[at // 200 % len(frames)])

    rig.on_ms = tick
    return start + rounds * len(frames) * 200


def alternating(rig):
    """A radio that advertises and listens in turn, at the start of a listening turn."""
    radio = rig.Radio()
    radio.advertise("STeaMi-S", 7)
    radio.listen()
    while rig.ble.scanning is None:
        rig.advance(1)
    return radio


def test_mock_listens_to_the_end_of_a_message(rig):
    # The turns of 300 ms would miss a part of the frames: the board stops
    # advertising from the first frame heard, until the air is quiet.
    alternating(rig)
    end = on_air(rig, frames_of(0, SENDER, 1, 0, b"0" * 60), rig.now + 250)
    rig.advance(260)
    while rig.now < end:
        assert rig.ble.advertising is None
        rig.advance(1)
    rig.advance(700)
    assert rig.ble.refused == []
    seen = set()
    for _ in range(20):
        rig.advance(50)
        seen.add("A" if rig.ble.advertising is not None else "L")
    assert seen == {"A", "L"}  # both turns are back


def test_mock_reply_of_an_advertising_board_waits_for_the_end(rig):
    radio = alternating(rig)
    frames = frames_of(0, SENDER, 1, 0, b"0" * 60)
    end = on_air(rig, frames, rig.now + 10)
    while radio.receive() is None:
        rig.advance(10)
        assert rig.now < end - 1000  # the other board still repeats its frames
    rig.advance(100)
    log = advertise_log(rig)
    assert radio.send("back")
    first = next(at for at, _, data in log if data in frames_of(0, OWN, 0, 0, b"back"))
    assert end - 40 + 300 <= first <= end + 350


def test_mock_advertises_even_when_the_others_never_stop(rig):
    alternating(rig)
    on_air(rig, frames_of(0, SENDER, 1, 0, b"x"), rig.now, rounds=100)
    longest = quiet = 0
    for _ in range(12000):
        rig.advance(1)
        quiet = 0 if rig.ble.advertising is not None else quiet + 1
        longest = max(longest, quiet)
    assert 3000 <= longest <= 4000


def test_mock_a_message_keeps_its_board_in_the_list(rig):
    radio = listening(rig)
    rig.ble.hear(OTHER, -60, frame("KA", b"\x07"))
    assert radio.received("KA")
    rig.advance(2500)
    hear_message(rig, SENDER, 1, 0, b"hi")
    rig.advance(2500)
    assert radio.devices() == ["KA"]
    assert radio.value("KA") == 7
    assert radio.rssi("KA") == -50
    assert not radio.received("KA")  # no new value came
    rig.advance(600)
    assert radio.devices() == []


def test_mock_sending_does_not_age_the_others(rig):
    # The board hears nothing while it sends: this time does not count.
    radio = listening(rig)
    rig.ble.hear(OTHER, -60, frame("KA", b"\x07"))
    radio.send("0" * 120)  # 6 frames, 3 rounds: 3.6 s
    assert radio.devices() == ["KA"]
    rig.advance(3100)
    assert radio.devices() == []
