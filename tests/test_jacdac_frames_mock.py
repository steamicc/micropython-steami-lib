"""Mock tests of the Jacdac frame codec and of its viper functions."""

import random
import sys

import pytest

from tests.fake_machine.jacdac_line import cleanup_jacdac, load_jacdac

# Two announces captured on the V1c bench (2026-12-15, sniff2.txt).
RING = "2bb90c00943aa9036cc36b98080000003f070200f0d40916"
LIGHT = "11990c00e031165675cb77ef080000001f0300001c9adc17"


def _port():
    """The port of the STeaMi, loaded with the library."""
    return sys.modules["jacdac_port_stm32wb"]


@pytest.fixture
def jd():
    module = load_jacdac()
    yield module
    cleanup_jacdac()


def test_crc_of_bench_announces_mock(jd):
    for hexa in (RING, LIGHT):
        frame = bytes.fromhex(hexa)
        assert _port().crc16(frame, 2, len(frame)) == frame[0] | frame[1] << 8


def test_frame_end_finds_frames_in_noise_mock(jd):
    buf = b"\x00\xff" + bytes.fromhex(RING) + b"\x00" + bytes.fromhex(LIGHT)
    assert _port().frame_end(buf, 2, len(buf)) == 2 + 24
    assert _port().frame_end(buf, 0, len(buf)) == -1
    assert _port().frame_end(buf, 27, len(buf) - 1) == -1  # frame cut by n


def test_frame_end_rejects_a_flipped_byte_mock(jd):
    frame = bytearray.fromhex(RING)
    frame[20] ^= 0x01
    assert _port().frame_end(frame, 0, len(frame)) == -1


def test_iter_packets_decodes_announce_mock(jd):
    frame = bytes.fromhex(RING)
    [(flags, dev, srv, cmd, payload)] = list(jd.iter_packets(frame, 0, len(frame)))
    assert (flags, dev.hex(), srv, cmd) == (0, "943aa9036cc36b98", 0, 0)
    assert payload == bytes.fromhex("3f070200f0d40916")


def test_pack_frame_round_trip_mock(jd):
    ring = bytes.fromhex("943aa9036cc36b98")
    frame = jd.pack_frame(ring, jd.CMD_FLAG, 1, 0x2002, bytes(24))
    assert _port().frame_end(frame, 0, len(frame)) == len(frame) == 12 + 4 + 24
    [(flags, dev, srv, cmd, payload)] = list(jd.iter_packets(frame, 0, len(frame)))
    assert (flags, dev, srv, cmd, payload) == (jd.CMD_FLAG, ring, 1, 0x2002, bytes(24))


def test_pack_frame_pads_the_payload_to_4_bytes_mock(jd):
    frame = jd.pack_frame(bytes(8), jd.CMD_FLAG, 1, 0x2001, b"\x20")
    assert len(frame) == 12 + 4 + 4
    assert frame[2] == 8
    assert next(jd.iter_packets(frame, 0, len(frame)))[4] == b"\x20"


def _samples():
    rng = random.Random(770)
    samples = [bytes.fromhex(RING), bytes.fromhex(LIGHT)]
    samples += [bytes(rng.randrange(256) for _ in range(rng.randrange(81))) for _ in range(200)]
    return samples


def _results(module, samples):
    out = []
    for buf in samples:
        out.append(module.crc16(buf, 0, len(buf)))
        out.append(module.crc16(buf, 2, len(buf)) if len(buf) > 2 else None)
        out.extend(module.frame_end(buf, start, len(buf)) for start in range(min(len(buf), 4)))
    return out


def test_native_and_fallback_agree_mock():
    samples = _samples()
    load_jacdac(native=True)
    native = _port()
    assert native.NATIVE is True
    with_native = _results(native, samples)
    load_jacdac(native=False)
    fallback = _port()
    assert fallback.NATIVE is False
    with_fallback = _results(fallback, samples)
    cleanup_jacdac()
    assert with_native == with_fallback


def test_fallback_prints_j03_once_mock(capsys):
    load_jacdac(native=False)
    try:
        assert _port().NATIVE is False
        out = capsys.readouterr().out
        assert out.count("(J03)") == 1
        assert out.startswith("[STeaMi] Jacdac: ")
    finally:
        cleanup_jacdac()


def test_native_prints_nothing_mock(capsys):
    load_jacdac(native=True)
    try:
        assert _port().NATIVE is True
        assert capsys.readouterr().out == ""
    finally:
        cleanup_jacdac()
