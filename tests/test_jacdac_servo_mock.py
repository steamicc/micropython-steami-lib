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
    module._bus = module.Bus(line.stm32_port())
    yield module
    cleanup_jacdac()


def _servo(outputs=2, id_hex="a2b2c3d4e5f60718", **kwargs):
    return FakeJacdacDevice(id_hex, [SERVO] * outputs, **kwargs)


def _restart(line, fake):
    fake.restarts = 5  # a real restart each time: the counter climbs, then falls
    line.announce_all()
    fake.writes.clear()
    fake.restarts = 1
    line.announce_all()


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
    for output in (0, 4):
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
    out = capsys.readouterr().out
    assert out.startswith("[STeaMi] Servo: not on the Jacdac bus")
    assert out.count("(J01)\n") == 1


def test_hint_without_the_power_module_mock(jd, line, capsys):
    line.devices.clear()
    line.uart.rx.clear()
    line.plug(_servo())
    jd._bus = jd.Bus(line.stm32_port())
    line.announce_all()
    jd.Servo().set_angle(90)
    assert "(J05)" in capsys.readouterr().out


ANGLE_30 = (1, 0x02, b"\x00\x00\x1e\x00")
ANGLE_90 = (1, 0x02, b"\x00\x00\x5a\x00")
ON = (1, 0x01, b"\x01")


def test_restart_sets_the_angle_again_mock(jd, line):
    # Issue #940: a servo module that restarts lets its arm go; back at the next call.
    fake = _servo(restarts=5)
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    _restart(line, fake)
    assert servo.is_connected()
    assert fake.writes == [ANGLE_30, ON]  # the angle first: the arm goes straight to it
    servo.is_connected()
    assert fake.writes == [ANGLE_30, ON]  # once per restart


def test_restart_sets_the_angle_of_each_output_mock(jd, line):
    fake = _servo(restarts=5)
    line.plug(fake)
    first, second = jd.Servo(output=1), jd.Servo(output=2)
    first.set_angle(30)
    second.set_angle(90)
    _restart(line, fake)
    second.is_connected()
    assert fake.writes == [(2, 0x02, b"\x00\x00\x5a\x00"), (2, 0x01, b"\x01")]
    first.is_connected()
    assert fake.writes[2:] == [ANGLE_30, ON]


def test_restart_before_a_first_angle_writes_nothing_mock(jd, line):
    fake = _servo(restarts=5)
    line.plug(fake)
    servo = jd.Servo()
    servo.is_connected()
    _restart(line, fake)
    servo.is_connected()
    assert fake.writes == []


def test_a_new_angle_after_a_restart_is_written_alone_mock(jd, line):
    fake = _servo(restarts=5)
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    _restart(line, fake)
    servo.set_angle(90)  # the arm does not start towards the old angle
    assert fake.writes == [(1, 0x02, b"\x00\x00\x5a\x00"), ON]


def test_unacked_angle_is_set_again_mock(jd, line):
    fake = _servo(restarts=5)
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    _restart(line, fake)
    fake.acks = False
    servo.is_connected()
    assert ON not in fake.writes  # not enabled on an angle that may not be there
    fake.acks = True
    fake.writes.clear()
    servo.is_connected()
    assert fake.writes == [ANGLE_30, ON]


def test_unacked_new_angle_after_a_restart_is_set_again_mock(jd, line):
    fake = _servo(restarts=5)
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    _restart(line, fake)
    fake.acks = False
    servo.set_angle(90)  # the module just restarted does not acknowledge it
    assert ON not in fake.writes  # no power on an angle that did not arrive
    fake.acks = True
    fake.writes.clear()
    servo.is_connected()
    assert fake.writes == [ANGLE_90, ON]  # not left configured with its output off
    servo.is_connected()
    assert fake.writes == [ANGLE_90, ON]


def test_a_new_angle_asked_without_the_module_forgets_the_old_one_mock(jd, line):
    fake = _servo()
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    line.unplug(fake)
    line.clock.advance(2_001_000)
    servo.set_angle(90)  # lost: no module
    fake.writes.clear()
    line.plug(fake)
    assert servo.is_connected()
    assert fake.writes == []  # the arm does not go to an angle already replaced


def test_release_forgets_the_angle_mock(jd, line):
    fake = _servo(restarts=5)
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    servo.release()
    _restart(line, fake)
    servo.is_connected()  # the same object, bound again
    jd.Servo().is_connected()  # and a new one
    assert fake.writes == []


def test_angle_is_not_set_on_a_replacement_module_mock(jd, line):
    a, b = _servo(), _servo(id_hex="b2b2c3d4e5f60718")
    line.plug(a)
    servo = jd.Servo()
    servo.set_angle(30)
    line.unplug(a)
    line.clock.advance(2_001_000)
    servo.is_connected()
    line.plug(b)
    assert servo.is_connected()
    assert servo.device_id() == "b2b2c3d4e5f60718"
    assert b.writes == []
    line.unplug(b)
    line.clock.advance(2_001_000)
    servo.is_connected()
    line.plug(a)
    a.writes.clear()
    assert servo.is_connected()
    assert a.writes == []  # it went elsewhere in between: nothing is kept


def test_angle_is_set_again_on_the_same_module_plugged_back_mock(jd, line):
    fake = _servo()
    line.plug(fake)
    servo = jd.Servo()
    servo.set_angle(30)
    line.unplug(fake)
    line.clock.advance(2_001_000)
    assert not servo.is_connected()
    fake.writes.clear()
    line.plug(fake)
    assert servo.is_connected()
    assert fake.writes == [ANGLE_30, ON]
