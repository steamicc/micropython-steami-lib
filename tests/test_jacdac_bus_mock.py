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
    return jd.Bus(line.uart, line.tx, line.tx_complete)


def _writes(line):
    return [entry[1] for entry in line.log if entry[0] == "write"]


def test_send_drives_the_line_in_order_mock(jd, bus, line):
    line.complete_after = 2
    bus.send(bytes.fromhex("943aa9036cc36b98"), 1, 0x2001, b"\x20")
    frame = _writes(line)[0]
    assert frame == jd.pack_frame(
        bytes.fromhex("943aa9036cc36b98"), jd.CMD_FLAG, 1, 0x2001, b"\x20"
    )
    assert line.log == [
        ("init", FakeTxPin.ALT, FakeTxPin.PULL_UP, None, FakeTxPin.AF7_USART1),
        ("sendbreak",),
        ("sleep_us", 60),
        ("write", frame),
        ("tc",),
        ("tc",),
        ("tc",),
        ("init", FakeTxPin.OUT, -1, 0, -1),
        ("sleep_us", 12),
        ("value", 1),
        ("init", FakeTxPin.ALT_OPEN_DRAIN, FakeTxPin.PULL_UP, None, FakeTxPin.AF7_USART1),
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
    assert len(bus._rx) <= 4096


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
