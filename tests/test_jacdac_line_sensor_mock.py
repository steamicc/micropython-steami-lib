"""Mock tests of the Line Sensor of the Climate Action Kit: three reflected light services."""

import math

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    SleepingSensor,
    cleanup_jacdac,
    load_jacdac,
)

ID = "d1b2c3d4e5f60718"
REFLECTED = 0x126C4CB2


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.uart, line.tx)
    yield module
    cleanup_jacdac()


def _registers(*raws):
    return {(i, 0x101): raw for i, raw in enumerate(raws, 1)}


def _device(*raws, services=3, ident=ID, **options):
    return FakeJacdacDevice(ident, [REFLECTED] * services, _registers(*raws), **options)


def test_read_gives_the_three_spots_in_order_mock(jd, line):
    line.plug(_device(b"\x00\x00", b"\x00\x80", b"\xff\xff"))
    assert jd.LineSensor().read() == pytest.approx((0, 50, 100), abs=0.01)


def test_is_bright_from_half_mock(jd, line):
    line.plug(_device(b"\xff\x7f", b"\x00\x80", b"\xff\xff"))  # just below 50 %, just above
    sensor = jd.LineSensor()
    assert [sensor.is_bright(spot) for spot in (1, 2, 3)] == [False, True, True]


@pytest.mark.parametrize("spot", [0, 4, -1])
def test_unknown_spot_mock(jd, line, spot):
    with pytest.raises(ValueError, match="spot must be 1, 2 or 3"):
        jd.LineSensor().is_bright(spot)


def test_missing_module_mock(jd, line, capsys):
    sensor = jd.LineSensor()
    assert all(math.isnan(value) for value in sensor.read())
    assert len(sensor.read()) == 3
    assert not sensor.is_bright(1)
    assert capsys.readouterr().out == "[STeaMi] Line sensor: not on the Jacdac bus (J01)\n"


def test_a_spot_without_answer_is_nan_mock(jd, line):
    line.plug(_device(b"\xff\xff", b"\xff", b"\x00\x00"))
    first, second, third = jd.LineSensor().read()
    assert (first, third) == (100, 0)
    assert math.isnan(second)


def test_a_module_with_one_spot_mock(jd, line):
    line.plug(_device(b"\xff\xff", services=1))
    sensor = jd.LineSensor()
    first, second, third = sensor.read()
    assert first == 100
    assert math.isnan(second)
    assert math.isnan(third)
    assert not sensor.is_bright(3)


def test_the_three_services_are_woken_mock(jd, line):
    fake = SleepingSensor(
        line.clock,
        ID,
        [REFLECTED] * 3,
        _registers(b"\xff\xff", b"\x00\x80", b"\xff\xff"),
        stale=b"\x00\x00",
    )
    line.plug(fake)
    assert jd.LineSensor().read() == pytest.approx((100, 50, 100), abs=0.01)
    assert [w for w in fake.writes if w[1] == 0x001] == [(i, 0x001, b"\x01") for i in (1, 2, 3)]


def test_a_spot_never_ready_costs_one_wait_per_read_mock(jd, line):
    fake = SleepingSensor(
        line.clock, ID, [REFLECTED] * 3, _registers(*[b"\xff\xff"] * 3), stale=b"\x00\x00"
    )
    awake = fake.awake
    fake.awake = lambda index=1: index != 3 and awake(index)
    line.plug(fake)
    sensor = jd.LineSensor()
    before = line.clock.ticks_ms()
    first, second, third = sensor.read()
    assert (first, second) == (100, 100)
    assert math.isnan(third)
    assert line.clock.ticks_ms() - before < 800  # the wait of one wake-up is 500 ms


def test_unplugged_then_plugged_back_mock(jd, line):
    fake = _device(b"\xff\xff", b"\x00\x00", b"\xff\xff")
    line.plug(fake)
    sensor = jd.LineSensor()
    assert sensor.read() == (100, 0, 100)
    line.unplug(fake)
    line.clock.advance(2_500_000)
    assert all(math.isnan(value) for value in sensor.read())
    line.plug(fake)
    assert sensor.read() == (100, 0, 100)


def test_names_of_the_other_modules_of_the_kit_mock(jd, line):
    for n, product in enumerate((932148851, 1064434129, 1054009247, 1000568338), 1):
        line.plug(FakeJacdacDevice("%016x" % n, [REFLECTED], {}, product=product))
    assert [name for _, name in jd.devices()] == [
        "Dial Button",
        "Touch Sensor",
        "LED Lights",
        "Line Sensor",
    ]
