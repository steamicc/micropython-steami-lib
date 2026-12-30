"""Mock tests of the Relay module."""

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

RELAY = 0x183FE656
POWER = 0x1FA4C95A


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.stm32_port())
    yield module
    cleanup_jacdac()


def _relay():
    return FakeJacdacDevice("d1b2c3d4e5f60718", [RELAY], {0x001: b"\x00"})


def _power():
    return FakeJacdacDevice("e1b2c3d4e5f60718", [POWER])


def test_on_and_off_mock(jd, line):
    fake = _relay()
    line.plug(fake)
    relay = jd.Relay()
    assert relay.is_on() is False
    relay.on()
    assert fake.writes == [(1, 0x001, b"\x01")]
    assert relay.is_on() is True
    relay.off()
    assert fake.writes[-1] == (1, 0x001, b"\x00")
    assert relay.is_on() is False


def test_state_is_read_from_the_module_mock(jd, line):
    fake = _relay()
    line.plug(fake)
    relay = jd.Relay()
    relay.on()
    fake.registers[(1, 0x001)] = b"\x00"  # restarted: the contact is released
    line.clock.advance(50_000)  # past the reply kept by get
    assert relay.is_on() is False


def test_missing_relay_mock(jd, capsys):
    relay = jd.Relay()
    relay.on()
    relay.off()
    assert relay.is_on() is False
    out = capsys.readouterr().out
    assert out.startswith("[STeaMi] Relay: not on the Jacdac bus")
    assert out.count("(J01)\n") == 1


def test_silent_relay_is_not_on_mock(jd, line):
    fake = _relay()
    line.plug(fake)
    relay = jd.Relay()
    relay.on()
    fake.silent = True
    line.clock.advance(50_000)
    assert relay.is_on() is False


def test_hint_without_the_power_module_mock(jd, line, capsys):
    line.plug(_relay())
    relay = jd.Relay()
    relay.on()
    relay.off()
    assert capsys.readouterr().out == "[STeaMi] Relay: plug in the Jacdac Power module (J05)\n"


def test_no_hint_with_the_power_module_mock(jd, line, capsys):
    line.plug(_relay())
    line.plug(_power())
    jd.Relay().on()
    assert capsys.readouterr().out == ""


def test_no_hint_for_a_module_the_connector_can_feed_mock(jd, line, capsys):
    line.plug(FakeJacdacDevice("e031165675cb77ef", [0x17DC9A1C], {0x101: b"\x00\x80"}))
    jd.LightSensor().light_level()
    assert capsys.readouterr().out == ""


def test_restart_never_closes_the_contact_again_mock(jd, line):
    # Issue #940: the ring and the servo get their state back, never the relay.
    # It would switch a pump or a lamp on by itself, long after the program asked.
    fake = FakeJacdacDevice("d1b2c3d4e5f60718", [RELAY], {0x001: b"\x00"}, restarts=5)
    line.plug(fake)
    line.plug(_power())
    relay = jd.Relay()
    relay.on()
    fake.writes.clear()
    fake.restarts = 1
    fake.registers[(1, 0x001)] = b"\x00"  # restarted: the contact is released
    line.announce_all()
    line.clock.advance(50_000)  # past the reply kept by get
    assert relay.is_on() is False
    assert relay.is_connected()
    assert fake.writes == []
