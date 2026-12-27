"""Mock tests of the Haptic Output module."""

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

VIBRATION_MOTOR = 0x183FC4A2


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.stm32_port())
    yield module
    cleanup_jacdac()


NAN = float("nan")


def _haptic():
    return FakeJacdacDevice("f1b2c3d4e5f60718", [VIBRATION_MOTOR])


@pytest.mark.parametrize(
    ("ms", "percent", "payload"),
    [
        (400, 100, b"\x32\xff"),
        (400, 50, b"\x32\x80"),
        (3, 100, b"\x01\xff"),  # shorter than a unit of 8 ms: one unit
        (2040, 100, b"\xff\xff"),
        (3000, 100, b"\xff\xff\x78\xff"),  # 255 + 120 units
        (60_000, 100, b"\xff\xff" * 4 + b"\xe6\xff"),  # capped at 10 s: 1250 units
        (400, 150, b"\x32\xff"),
        (0, 100, b""),  # an empty payload stops the motor
        (-5, 100, b""),
        (400, 0, b""),
    ],
)
def test_vibrate_mock(jd, line, ms, percent, payload):
    fake = _haptic()
    line.plug(fake)
    jd.Haptic().vibrate(ms, percent)
    assert fake.commands == [(1, 0x80, payload)]


def test_vibrate_at_full_strength_by_default_mock(jd, line):
    fake = _haptic()
    line.plug(fake)
    jd.Haptic().vibrate(400)
    assert fake.commands == [(1, 0x80, b"\x32\xff")]


def test_nan_is_ignored_mock(jd, line):
    fake = _haptic()
    line.plug(fake)
    haptic = jd.Haptic()
    haptic.vibrate(NAN)
    haptic.vibrate(400, NAN)
    assert fake.commands == []


def test_missing_haptic_mock(jd, capsys):
    jd.Haptic().vibrate(400)
    assert capsys.readouterr().out == "[STeaMi] Haptic: not on the Jacdac bus (J01)\n"


def test_restart_never_vibrates_again_mock(jd, line):
    # Issue #940: a vibration cut by a restart is not played again.
    fake = FakeJacdacDevice("f1b2c3d4e5f60718", [VIBRATION_MOTOR], restarts=5)
    line.plug(fake)
    haptic = jd.Haptic()
    haptic.vibrate(400)
    fake.commands.clear()
    fake.restarts = 1
    line.announce_all()
    assert haptic.is_connected()
    assert haptic.device_id() == "f1b2c3d4e5f60718"
    assert fake.commands == []
    assert fake.writes == []
