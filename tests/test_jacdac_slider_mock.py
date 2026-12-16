"""Mock tests of the Slider module."""

import math

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

POTENTIOMETER = 0x1F274746


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.uart, line.tx, line.tx_complete)
    yield module
    cleanup_jacdac()


@pytest.mark.parametrize(
    ("raw", "percent"),
    [(b"\x00\x00", 0.0), (b"\xff\xff", 100.0), (b"\x00\x80", 50.0), (b"\x00\xff", 99.61)],
)
def test_position_percent_mock(jd, line, raw, percent):
    line.plug(FakeJacdacDevice("c0a4dacde50f2392", [POTENTIOMETER], {0x101: raw}))
    assert jd.Slider().position() == pytest.approx(percent, abs=0.01)


def test_missing_slider_mock(jd, capsys):
    assert math.isnan(jd.Slider().position())
    assert capsys.readouterr().out == "[STeaMi] Slider: not on the Jacdac bus (J01)\n"
