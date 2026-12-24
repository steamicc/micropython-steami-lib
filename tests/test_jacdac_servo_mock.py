"""Mock tests of the Servo module."""

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

SERVO = 0x12FC9103
POWER = 0x1FA4C95A
NAN = float("nan")


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.uart, line.tx)
    yield module
    cleanup_jacdac()


def _servo(outputs=2, **kwargs):
    return FakeJacdacDevice("a2b2c3d4e5f60718", [SERVO] * outputs, **kwargs)


@pytest.fixture(autouse=True)
def power(line):
    line.plug(FakeJacdacDevice("e1b2c3d4e5f60718", [POWER]))  # no J05 hint


@pytest.mark.parametrize(
    ("degrees", "raw"),
    [
        (90, b"\x00\x00\x5a\x00"),
        (0, b"\x00\x00\x00\x00"),
        (45.5, b"\x00\x80\x2d\x00"),
        (-45, b"\x00\x00\xd3\xff"),
        (1e9, b"\x00\x00\x68\x01"),  # clamped to 360 degrees
    ],
)
def test_set_angle_mock(jd, line, degrees, raw):
    fake = _servo()
    line.plug(fake)
    jd.Servo().set_angle(degrees)
    assert fake.writes == [(1, 0x02, raw), (1, 0x01, b"\x01")]  # angle first, then power


def test_power_is_switched_on_once_mock(jd, line):
    fake = _servo()
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(0)
    servo.set_angle(90)
    assert [w for w in fake.writes if w[1] == 0x01] == [(1, 0x01, b"\x01")]


def test_two_outputs_share_one_module_mock(jd, line, capsys):
    fake = _servo()
    line.plug(fake)
    first, second = jd.Servo(output=1), jd.Servo(output=2)
    first.set_angle(0)
    second.set_angle(90)
    assert fake.writes == [
        (1, 0x02, bytes(4)),
        (1, 0x01, b"\x01"),
        (2, 0x02, b"\x00\x00\x5a\x00"),
        (2, 0x01, b"\x01"),
    ]
    assert capsys.readouterr().out == ""


def test_power_again_after_a_restart_mock(jd, line):
    fake = _servo(restarts=5)
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(0)
    fake.writes.clear()
    fake.restarts = 1
    line.announce_all()
    servo.set_angle(90)
    assert (1, 0x01, b"\x01") in fake.writes


def test_power_asked_again_without_an_ack_mock(jd, line):
    fake = _servo(acks=False)
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(0)
    fake.acks = True
    fake.writes.clear()
    servo.set_angle(90)
    assert (1, 0x01, b"\x01") in fake.writes


def test_unknown_output_mock(jd):
    for output in (0, 3):
        with pytest.raises(ValueError, match="output"):
            jd.Servo(output=output)


def test_module_with_one_output_mock(jd, line, capsys):
    fake = _servo(outputs=1)
    line.plug(fake)
    servo = jd.Servo(output=2)
    servo.set_angle(90)
    servo.set_angle(0)
    assert fake.writes == []
    assert capsys.readouterr().out == "[STeaMi] Servo: no output 2 on this module (J06)\n"


def test_nan_is_ignored_mock(jd, line):
    fake = _servo()
    line.plug(fake)
    jd.Servo().set_angle(NAN)
    assert fake.writes == []


def test_missing_servo_mock(jd, capsys):
    jd.Servo().set_angle(90)
    assert capsys.readouterr().out == "[STeaMi] Servo: not on the Jacdac bus (J01)\n"


def test_hint_without_the_power_module_mock(jd, line, capsys):
    line.devices.clear()
    line.uart.rx.clear()
    line.plug(_servo())
    jd._bus = jd.Bus(line.uart, line.tx)
    line.announce_all()
    jd.Servo().set_angle(90)
    assert "(J05)" in capsys.readouterr().out
