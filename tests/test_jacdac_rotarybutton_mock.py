"""Mock tests of the Rotary Button module."""

import math
import struct

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

BUTTON = 0x1473A263
ROTARY = 0x10FA29C9
DOWN, UP = 0x01, 0x02


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def line(clock):
    return FakeLine(clock)


@pytest.fixture
def jd(clock, line):
    module = load_jacdac(clock=clock)
    module._bus = module.Bus(line.uart, line.tx, line.tx_complete)
    yield module
    cleanup_jacdac()


def _rotary(id_hex="f09666b4eb3f157c", position=0):
    registers = {(1, 0x101): struct.pack("<i", position), (2, 0x101): b"\x00\x00"}
    return FakeJacdacDevice(id_hex, [ROTARY, BUTTON], registers)


def test_position_is_signed_clicks_mock(jd, line):
    fake = _rotary(position=22)
    line.plug(fake)
    knob = jd.RotaryButton()
    assert knob.position() == 22
    fake.registers[(1, 0x101)] = struct.pack("<i", -3)
    line.clock.advance(50_000)  # past the reply kept by get
    assert knob.position() == -3


def test_rotary_press_counted_mock(jd, line):
    fake = _rotary()
    line.plug(fake)
    knob = jd.RotaryButton()
    knob.is_connected()
    line.emit(fake, 2, DOWN)
    line.emit(fake, 2, UP, b"\x2c\x01\x00\x00")
    assert knob.was_pressed() is True
    assert knob.was_released() is True
    assert knob.get_presses() == 1
    assert knob.is_pressed() is False


def test_missing_rotary_mock(jd, capsys):
    knob = jd.RotaryButton()
    assert math.isnan(knob.position())
    assert knob.was_pressed() is False
    assert knob.get_presses() == 0
    assert capsys.readouterr().out == "[STeaMi] Rotary button: not on the Jacdac bus (J01)\n"


def test_keycap_and_rotary_side_by_side_mock(jd, line):
    line.plug(FakeJacdacDevice("0a00000000000001", [BUTTON], {0x101: b"\x00\x00"}))
    line.plug(_rotary("0b00000000000002", position=5))
    assert jd.KeycapButton().device_id() == "0a00000000000001"
    knob = jd.RotaryButton()
    assert knob.device_id() == "0b00000000000002"
    assert knob.position() == 5
