"""Mock tests of the checks on a received frame (issue #936).

The rule is the one of jacdac-ts (frameToPackets, Packet.serviceIndex) and of jacdac-c
(jd_shift_frame, the vNext test of jd_physical.c, jd_client_handle_packet).

The same cases are tested in arduino-steami-lib (tests/native/test_jacdac_bus and
test_jacdac_frames). A comment names the Arduino twin of a test when its name is not
the same without "_mock" and a leading article.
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
STRANGER = bytes.fromhex("943aa9036cc36b98")  # a device the bus never heard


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


def _keycap(bus, line, stale=STALE):
    """A button plugged and heard; a frame full of 0xEE went through the bus before."""
    fake = FakeJacdacDevice(KEYCAP, [BUTTON])
    _plugged(bus, line, fake)
    seen = []
    bus.subscribe(fake.id, 1, lambda code, payload: seen.append((code, payload)))
    line.inject(frame(bytes(8), 0x01, packet(1, 0x0080, stale)))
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


# Arduino twin, for the parser: test_next_packet_drops_a_packet_longer_than_its_frame.
def test_packet_longer_than_its_frame_is_dropped_mock(jd, bus, line):
    fake, seen = _keycap(bus, line)
    long = frame(fake.id, 0x00, packet(1, 0x8101, b"\x01\x02\x03\x04", size=12))
    assert list(jd.iter_packets(long, 0, len(long))) == []
    line.inject(long)
    bus.poll()
    assert seen == []


def test_announce_longer_than_its_frame_makes_no_device_mock(bus, line):
    fake, _ = _keycap(bus, line)
    new = FakeJacdacDevice(STRANGER.hex(), [0x1609D4F0])
    # 12 bytes said, 8 there: the second service class would be bytes of the earlier frame.
    line.inject(frame(new.id, 0x00, packet(0, 0x0000, new.announce_payload(), size=12)))
    bus.poll()
    assert [d.id for d in bus.devices()] == [fake.id]


def test_frame_after_a_packet_longer_than_its_frame_is_heard_mock(bus, line):
    fake, seen = _keycap(bus, line)
    # Both in one read: what the packet declares goes into the frame after it.
    line.inject(frame(fake.id, 0x00, packet(1, 0x8502, b"\x01\x02\x03\x04", size=40)))
    line.emit(fake, 1, 0x01, repeats=1)
    bus.poll()
    assert seen == [(0x01, b"")]


# Arduino twins: test_packets_before_one_longer_than_the_frame_are_delivered and
# test_next_packet_stops_at_a_packet_longer_than_its_frame.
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


# Arduino twin, for the parser: test_next_packet_reads_a_packet_that_ends_with_its_frame
# (its second half).
def test_packet_one_byte_longer_than_its_frame_is_dropped_mock(jd, bus, line):
    fake, seen = _keycap(bus, line)
    line.inject(frame(fake.id, 0x00, packet(1, 0x8101, b"\x01\x02\x03\x04", size=5)))
    bus.poll()
    assert seen == []


# Arduino twin, for the parser: test_next_packet_reads_a_packet_that_ends_with_its_frame
# (its first half).
def test_last_packet_without_padding_is_delivered_mock(jd, bus, line):
    # The size compared is the one of the payload, not the padded one (jacdac-ts).
    fake, seen = _keycap(bus, line)
    line.inject(frame(fake.id, 0x00, packet(1, 0x8101, b"\x01\x02\x03\x04\x05", pad=False)))
    bus.poll()
    assert seen == [(0x01, b"\x01\x02\x03\x04\x05")]


# Arduino twin, for the parser: test_next_packet_drops_a_packet_cut_in_its_header.
@pytest.mark.parametrize("left", [1, 2, 3])
def test_packet_cut_in_its_header_is_dropped_mock(jd, bus, line, left):
    # The earlier frame leaves the header of an event of the service 1 where the cut
    # header is read: service index 0x01 after one byte, then 0xEE for the command.
    fake, seen = _keycap(bus, line, STALE[:5] + b"\x01" + STALE[6:])
    cut = packet(1, 0x8202)[:left]  # 1 to 3 bytes after a whole packet: no room for a header
    # Counter 0x60: the 0xEEEE left after the frame would be a newer event (counter 0x6E).
    data = frame(fake.id, 0x00, packet(1, 0xE001, b"\x11\x22\x33\x44"), cut)
    line.inject(data)
    bus.poll()
    assert seen == [(0x01, b"\x11\x22\x33\x44")]
    assert [p[3] for p in jd.iter_packets(data, 0, len(data))] == [0xE001]


# Arduino twin, for the parser: test_next_packet_reads_every_packet_of_a_frame.
@pytest.mark.parametrize("count", [2, 3])
def test_every_packet_of_a_frame_is_delivered_mock(jd, bus, line, count):
    # Two or three whole packets, the last one without its padding: all of them, in
    # their order, each with its own bytes.
    fake, seen = _keycap(bus, line)
    packets = [
        packet(1, 0x8101, b"\x11"),
        packet(1, 0x8202, b"\x21\x22\x23\x24\x25\x26"),
        packet(1, 0x8303, b"\x31\x32\x33", pad=False),
    ]
    heard = [(0x01, b"\x11"), (0x02, b"\x21\x22\x23\x24\x25\x26"), (0x03, b"\x31\x32\x33")]
    if count == 2:
        del packets[1], heard[1]
    data = frame(fake.id, 0x00, *packets)
    line.inject(data)
    bus.poll()
    assert seen == heard
    assert [(p[3] & 0xFF, p[4]) for p in jd.iter_packets(data, 0, len(data))] == heard


def test_zero_bytes_after_the_last_packet_change_nothing_mock(bus, line):
    # Eight zero bytes read as two empty packets of the control service, command 0:
    # an announce with no service, which makes and changes no device.
    fake, seen = _keycap(bus, line)
    before = [(d.id, d.services, d.restarts, d.raw) for d in bus.devices()]
    line.inject(frame(fake.id, 0x00, packet(1, 0x8101, b"\x07"), bytes(8)))
    bus.poll()
    assert seen == [(0x01, b"\x07")]
    assert [(d.id, d.services, d.restarts, d.raw) for d in bus.devices()] == before
    line.inject(frame(STRANGER, 0x00, packet(1, 0x8101, b"\x07"), bytes(8)))
    bus.poll()
    assert seen == [(0x01, b"\x07")]
    assert [(d.id, d.services, d.restarts, d.raw) for d in bus.devices()] == before


# Arduino twin: test_get_is_not_satisfied_by_a_reply_longer_than_its_frame.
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
    """What frames carrying `flag` change (nothing may be in that list), and the modules."""
    changed = []
    # An announce: no device made.
    new = FakeJacdacDevice(STRANGER.hex(), [0x1609D4F0])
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
    sensor = Answering(LIGHT, [LIGHT_LEVEL], {0x101: b"\x00\x80"})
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
    return changed, (new, fake, seen, sensor, light)


def _still_works(bus, line, clock, modules):
    """After such frames the bus knows the same devices and hears the real frames."""
    new, fake, seen, sensor, light = modules
    sensor.answer = lambda data: FakeJacdacDevice.handle(sensor, data)  # as any module
    clock.advance(600_000)  # the next announce of the sensor: no longer mute
    bus.poll()
    assert [d.id for d in bus.devices()] == [fake.id, sensor.id]
    assert light in bus.devices()  # the same object: not made again
    sent = len(_writes(line))
    assert bus.get(light, 1, 0x101) == b"\x00\x80"
    assert len(_writes(line)) - sent == 1
    line.emit(fake, 1, 0x02, repeats=1)
    bus.poll()
    assert seen[-1] == (0x02, b"")
    line.plug(new)
    bus.poll()
    assert len(bus.devices()) == 3


# Arduino twin: test_a_frame_with_the_reserved_flag_changes_nothing.
def test_frame_with_the_vnext_flag_changes_nothing_mock(jd, bus, line, clock):
    changed, modules = _flagged(bus, line, jd, VNEXT)
    assert changed == []
    _still_works(bus, line, clock, modules)


# Arduino twin: test_a_report_with_the_class_flag_changes_nothing.
def test_report_with_the_service_class_flag_changes_nothing_mock(jd, bus, line, clock):
    changed, modules = _flagged(bus, line, jd, CLASS)
    assert changed == []
    _still_works(bus, line, clock, modules)


# 0x05 is what the board itself broadcasts, 0x81 a command in the other layout.
@pytest.mark.parametrize("flag", [CLASS | 0x01, VNEXT | 0x01])
def test_frames_with_these_flags_and_the_command_flag_change_nothing_mock(
    jd, bus, line, clock, flag
):
    changed, modules = _flagged(bus, line, jd, flag)
    assert changed == []
    _still_works(bus, line, clock, modules)


# Arduino twin: test_a_frame_with_the_reserved_flag_is_skipped_whole.
def test_frame_with_the_vnext_flag_is_skipped_whole_mock(bus, line):
    # Its bytes are not looked at: a whole announce of another device inside it is no frame.
    fake = FakeJacdacDevice(KEYCAP, [BUTTON])
    line.inject(frame(STRANGER, VNEXT, fake.announce()))
    bus.poll()
    assert bus.devices() == []
    line.inject(fake.announce())  # the same bytes as a frame: a device
    bus.poll()
    assert [d.id for d in bus.devices()] == [fake.id]


def test_frames_without_these_flags_do_change_something_mock(jd, bus, line):
    # The same frames with the flags a module sets (none), and with each of the flags
    # that say nothing of the layout (0x02 asks for an ack, 0x40 is the loopback): the
    # tests above are not green for another reason, and only 0x80 and 0x04 drop a report.
    for flag in (0x00, 0x02, 0x08, 0x10, 0x20, 0x40):
        changed, _ = _flagged(bus, line, jd, flag)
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
