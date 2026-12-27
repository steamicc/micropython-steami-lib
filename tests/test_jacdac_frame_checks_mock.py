"""Mock tests of the checks on a received frame (issue #936).

The rule is the one of jacdac-ts (frameToPackets, Packet.serviceIndex) and of jacdac-c
(jd_shift_frame, the vNext test of jd_physical.c, jd_client_handle_packet).
"""

import struct

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    crc16,
    load_jacdac,
)

BUTTON = 0x1473A263
LIGHT_LEVEL = 0x17DC9A1C
KEYCAP = "5bed83affb0c5dae"
LIGHT = "e031165675cb77ef"
VNEXT = 0x80
CLASS = 0x04
STALE = b"\xee" * 32  # what an earlier frame leaves in the buffer of the bus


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


def packet(index, command, payload=b"", size=None, pad=True):
    """One packet; `size` is the size it declares, when it is not the one of `payload`."""
    n = len(payload)
    head = bytes([n if size is None else size, index]) + struct.pack("<H", command)
    return head + payload + bytes(-n % 4 if pad else 0)


def frame(device_id, flags, *packets):
    """A frame with a right CRC around these packets, whatever they declare."""
    data = b"".join(packets)
    body = bytes([len(data), flags]) + device_id + data
    return struct.pack("<H", crc16(body)) + body


def _plugged(bus, line, device):
    line.plug(device)
    bus.poll()
    return next(d for d in bus.devices() if d.id == device.id)


def _keycap(bus, line):
    """A button plugged and heard; a frame full of 0xEE went through the bus before."""
    fake = FakeJacdacDevice(KEYCAP, [BUTTON])
    _plugged(bus, line, fake)
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append((code, payload)))
    line.inject(frame(bytes(8), 0x01, packet(1, 0x0080, STALE)))
    bus.poll()
    return fake, seen


def _writes(line):
    return [entry[1] for entry in line.log if entry[0] == "write"]


class Answering(FakeJacdacDevice):
    """A module that sends the frames made by `answer(received frame)` to any command."""

    answer = None

    def handle(self, data):
        if not data[3] & 0x01 or data[4:12] != self.id:
            return []
        return [frame for frame in self.answer(data) if frame]


# -- a packet longer than its frame


def test_packet_longer_than_its_frame_is_dropped_mock(jd, bus, line):
    fake, seen = _keycap(bus, line)
    long = frame(fake.id, 0x00, packet(1, 0x8101, b"\x01\x02\x03\x04", size=12))
    assert list(jd.iter_packets(long, 0, len(long))) == []
    line.inject(long)
    bus.poll()
    assert seen == []


def test_packet_longer_than_its_frame_ends_the_frame_mock(jd, bus, line):
    fake, seen = _keycap(bus, line)
    data = frame(
        fake.id,
        0x00,
        packet(1, 0x8101, b"\x11\x22"),
        packet(1, 0x8202, b"\x01\x02\x03\x04", size=13),
        packet(1, 0x8303, b"\x33"),  # in what the packet before it declares, but for a byte
    )
    line.inject(data)
    bus.poll()
    assert seen == [(0x01, b"\x11\x22")]  # the packet before it, and no byte of another frame
    assert [p[3] for p in jd.iter_packets(data, 0, len(data))] == [0x8101]


def test_packet_one_byte_longer_than_its_frame_is_dropped_mock(jd, bus, line):
    fake, seen = _keycap(bus, line)
    line.inject(frame(fake.id, 0x00, packet(1, 0x8101, b"\x01\x02\x03\x04", size=5)))
    bus.poll()
    assert seen == []


def test_last_packet_without_padding_is_delivered_mock(jd, bus, line):
    # The size compared is the one of the payload, not the padded one (jacdac-ts).
    fake, seen = _keycap(bus, line)
    line.inject(frame(fake.id, 0x00, packet(1, 0x8101, b"\x01\x02\x03\x04\x05", pad=False)))
    bus.poll()
    assert seen == [(0x01, b"\x01\x02\x03\x04\x05")]


def test_packet_cut_in_its_header_is_dropped_mock(jd, bus, line):
    fake, seen = _keycap(bus, line)
    cut = packet(1, 0x8202)[:2]  # two bytes after a whole packet: no room for a header
    # Counter 0x60: the 0xEEEE left after the frame would be a newer event (counter 0x6E).
    line.inject(frame(fake.id, 0x00, packet(1, 0xE001, b"\x11\x22\x33\x44"), cut))
    bus.poll()
    assert seen == [(0x01, b"\x11\x22\x33\x44")]


def test_get_is_not_answered_by_a_packet_longer_than_its_frame_mock(bus, line):
    fake = Answering(LIGHT, [LIGHT_LEVEL])
    fake.answer = lambda data: [
        frame(fake.id, 0x00, packet(1, 0x1101, b"\x00\x80\x00\x00", size=8))
    ]
    light = _plugged(bus, line, fake)
    line.inject(frame(bytes(8), 0x01, packet(1, 0x0080, STALE)))
    bus.poll()
    assert bus.get(light, 1, 0x101) is None


# -- the flags of a frame


def _flagged(bus, line, jd, flag):
    """What frames carrying `flag` change: nothing may be in the result."""
    changed = []
    # An announce: no device made.
    new = FakeJacdacDevice("943aa9036cc36b98", [0x1609D4F0])
    line.inject(frame(new.id, flag, packet(0, 0x0000, new.announce_payload())))
    bus.poll()
    changed += [("device", d.id.hex()) for d in bus.devices()]
    # An event of a module heard: no handler called, no counter kept.
    fake, seen = _keycap(bus, line)
    line.inject(frame(fake.id, flag, packet(1, 0x8101, b"\x07")))
    bus.poll()
    changed += [("event", code) for code, _ in seen]
    line.emit(fake, 1, 0x01, repeats=1)  # the real one, same counter: still new
    bus.poll()
    if seen != [(0x01, b"")]:
        changed.append(("counter", seen))
    # The reply to a get, and the ack of a set: neither taken.
    sensor = Answering(LIGHT, [LIGHT_LEVEL])
    sensor.answer = lambda data: [
        frame(sensor.id, flag, packet(1, 0x1101, b"\x00\x80")) if data[15] == 0x11 else None,
        frame(sensor.id, flag, packet(0x3F, data[0] | data[1] << 8)),
    ]
    light = _plugged(bus, line, sensor)
    sent = len(_writes(line))
    if bus.get(light, 1, 0x101) is not None:
        changed.append(("reply",))
    light.mute = False
    if bus.set(light, 1, 0x01, b"\x01") is not False:
        changed.append(("ack",))
    # Nothing sent but the three tries of the get and of the set.
    if len(_writes(line)) - sent != 6:
        changed.append(("sent", _writes(line)[sent:]))
    return changed


def test_frame_with_the_vnext_flag_changes_nothing_mock(jd, bus, line):
    assert _flagged(bus, line, jd, VNEXT) == []


def test_report_with_the_service_class_flag_changes_nothing_mock(jd, bus, line):
    assert _flagged(bus, line, jd, CLASS) == []


def test_frames_without_these_flags_do_change_something_mock(jd, bus, line):
    # The same frames with the flags a module sets (none), and with the loopback flag,
    # which says nothing of the layout: the test above is not green for another reason.
    for flag in (0x00, 0x40):
        changed = _flagged(bus, line, jd, flag)
        assert [c[0] for c in changed] == ["device", "event", "counter", "reply", "ack", "sent"]
        for device in line.devices[:]:
            line.unplug(device)
        bus._devices.clear()
        bus._handlers.clear()
        bus._counters.clear()
        bus._kept.clear()


# -- the high bits of the service index


@pytest.mark.parametrize("high", [0x40, 0x80, 0xC0])
def test_event_with_a_high_bit_in_its_service_index_is_heard_mock(bus, line, high):
    fake, seen = _keycap(bus, line)
    line.inject(frame(fake.id, 0x00, packet(high | 1, 0x8101, b"\x07")))
    bus.poll()
    assert seen == [(0x01, b"\x07")]


@pytest.mark.parametrize("high", [0x40, 0x80, 0xC0])
def test_reply_with_a_high_bit_in_its_service_index_is_taken_mock(bus, line, high):
    fake = Answering(LIGHT, [LIGHT_LEVEL])
    fake.answer = lambda data: [frame(fake.id, 0x00, packet(high | 1, 0x1101, b"\x00\x80"))]
    light = _plugged(bus, line, fake)
    assert bus.get(light, 1, 0x101) == b"\x00\x80"


@pytest.mark.parametrize("high", [0x40, 0x80, 0xC0])
def test_ack_with_a_high_bit_in_its_service_index_is_taken_mock(bus, line, high):
    fake = Answering(LIGHT, [LIGHT_LEVEL])
    fake.answer = lambda data: [
        frame(fake.id, 0x00, packet((high | 0x3F) & 0xFF, data[0] | data[1] << 8))
    ]
    light = _plugged(bus, line, fake)
    assert bus.set(light, 1, 0x01, b"\x01") is True
    assert len(_writes(line)) == 1


@pytest.mark.parametrize("high", [0x40, 0x80, 0xC0])
def test_announce_with_a_high_bit_in_its_service_index_is_read_mock(bus, line, high):
    fake = FakeJacdacDevice(KEYCAP, [BUTTON])
    line.inject(frame(fake.id, 0x00, packet(high, 0x0000, fake.announce_payload())))
    bus.poll()
    assert [(d.id.hex(), d.services) for d in bus.devices()] == [(KEYCAP, (BUTTON,))]


def test_acks_and_the_control_service_keep_their_index_mock(bus, line):
    # 0x3F and 0 are not changed by the mask; 0x3E (pipes) is no ack.
    fake = Answering(LIGHT, [LIGHT_LEVEL])
    fake.answer = lambda data: [frame(fake.id, 0x00, packet(0x3E, data[0] | data[1] << 8))]
    light = _plugged(bus, line, fake)
    assert light.services == (LIGHT_LEVEL,)
    assert bus.set(light, 1, 0x01, b"\x01") is False
    fake.answer = lambda data: [frame(fake.id, 0x00, packet(0x3F, data[0] | data[1] << 8))]
    light.mute = False
    assert bus.set(light, 1, 0x01, b"\x01") is True
