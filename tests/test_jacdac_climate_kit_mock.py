"""Mock tests of the Moisture, Solar and Sonar sensors of the Climate Action Kit.

No module of the kit was tried yet. The frames follow the Jacdac specification, and the two
ways to start are those of the reference firmwares of Microsoft: jacdac-c (STM32) measures
nothing until it is asked, jacdac-padauk measures all the time and has no status register.
"""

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
MOISTURE = ("MoistureSensor", "moisture", 0x1D4AA3B3)
SOLAR = ("SolarSensor", "light_level", 0x17DC9A1C)
SONAR = ("SonarSensor", "distance", 0x141A6B8A)
HALF = {MOISTURE: b"\x00\x80", SOLAR: b"\x00\x80", SONAR: b"\x00\x80\x00\x00"}  # 50 % or 50 cm

every_module = pytest.mark.parametrize("module", [MOISTURE, SOLAR, SONAR], ids=lambda m: m[0])


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.uart, line.tx)
    yield module
    cleanup_jacdac()


def _device(module, raw=None, ident=ID, **options):
    registers = {0x101: HALF[module] if raw is None else raw}
    return FakeJacdacDevice(ident, [module[2]], registers, **options)


def _sensor(jd, module, *args):
    """The object of the program, and its method that reads."""
    sensor = getattr(jd, module[0])(*args)
    return sensor, getattr(sensor, module[1])


@pytest.mark.parametrize(
    ("module", "raw", "expected"),
    [
        (MOISTURE, b"\x00\x00", 0.0),
        (MOISTURE, b"\x01\x00", 0.0015),
        (MOISTURE, b"\x00\x80", 50.0),
        (MOISTURE, b"\xff\xff", 100.0),
        (SOLAR, b"\x00\x00", 0.0),
        (SOLAR, b"\x00\x80", 50.0),
        (SOLAR, b"\xff\xff", 100.0),
        (SONAR, b"\x00\x00\x00\x00", 0.0),
        (SONAR, b"\x1f\x05\x00\x00", 2.0),  # 0.02 m, the low end of the service
        (SONAR, b"\x00\x80\x00\x00", 50.0),
        (SONAR, b"\x00\x00\x04\x00", 400.0),  # 4 m, its high end
        (SONAR, b"\xff\xff\xff\xff", 6553600.0),  # unsigned
    ],
)
def test_reading_mock(jd, line, module, raw, expected):
    line.plug(_device(module, raw))
    _, read = _sensor(jd, module)
    assert read() == pytest.approx(expected, abs=0.01)
    assert type(read()) is float


@pytest.mark.parametrize(
    ("module", "announce", "answer", "expected"),
    [
        (
            MOISTURE,
            "789f0c00d1b2c3d4e5f607180800000001030000b3a34a1d",
            "b1180800d1b2c3d4e5f6071802010111856b0000",
            42.0,
        ),
        (
            SOLAR,
            "d3e90c00d1b2c3d4e5f6071808000000010300001c9adc17",
            "fb0f0800d1b2c3d4e5f607180201011100400000",
            25.0,
        ),
        (
            SONAR,
            "26500c00d1b2c3d4e5f6071808000000010300008a6b1a14",
            "f69a0800d1b2c3d4e5f607180401011100800100",
            150.0,
        ),
    ],
)
def test_frames_of_the_specification_mock(jd, line, module, announce, answer, expected):
    """Whole frames as bytes: the announce of the service, then the answer to a get."""
    fake = _device(module)
    line.plug(fake, announce=False)
    fake.last_announce = line.clock.ticks_ms()
    line.inject(bytes.fromhex(announce))
    asked = []

    def handle(data):
        if data[14:16] == b"\x01\x11":
            asked.append(data[12:16].hex())
            return [bytes.fromhex(answer)]
        return FakeJacdacDevice.handle(fake, data)

    fake.handle = handle
    _, read = _sensor(jd, module)
    assert read() == pytest.approx(expected, abs=0.01)
    assert asked == ["00010111"]  # no payload, service 1, get reading


@every_module
def test_missing_module_mock(jd, line, module, capsys):
    sensor, read = _sensor(jd, module)
    assert math.isnan(read())
    assert math.isnan(read())
    assert not sensor.is_connected()
    assert sensor.device_id() is None
    name = module[0].replace("Sensor", " sensor")
    assert capsys.readouterr().out == f"[STeaMi] {name}: not on the Jacdac bus (J01)\n"


@every_module
def test_unplugged_then_plugged_back_mock(jd, line, module):
    fake = _device(module)
    line.plug(fake)
    sensor, read = _sensor(jd, module)
    assert read() == pytest.approx(50.0, abs=0.01)
    assert sensor.device_id() == ID
    line.unplug(fake)
    line.clock.advance(100_000)
    assert math.isnan(read())  # at once, before the bus forgets the module
    line.clock.advance(2_500_000)
    assert math.isnan(read())
    assert not sensor.is_connected()
    line.plug(fake)
    assert read() == pytest.approx(50.0, abs=0.01)


@every_module
def test_silent_module_mock(jd, line, module):
    fake = _device(module)
    fake.silent = True
    line.plug(fake)
    assert math.isnan(_sensor(jd, module)[1]())


@every_module
@pytest.mark.parametrize("missing", [1, 2])
def test_short_reply_mock(jd, line, module, missing):
    line.plug(_device(module, HALF[module][:-missing]))
    assert math.isnan(_sensor(jd, module)[1]())


@every_module
def test_first_reading_is_measured_mock(jd, line, module):
    # jacdac-c: nothing is measured before the first request, and the reading is 0 meanwhile.
    raw = HALF[module]
    line.plug(SleepingSensor(line.clock, ID, [module[2]], {0x101: raw}, stale=bytes(len(raw))))
    assert _sensor(jd, module)[1]() == pytest.approx(50.0, abs=0.01)


@every_module
def test_module_without_sleep_mock(jd, line, module):
    # jacdac-padauk: intensity is acked and dropped, status gets no answer.
    fake = _device(module)
    line.plug(fake)
    _, read = _sensor(jd, module)
    for _ in range(3):
        assert read() == pytest.approx(50.0, abs=0.01)
        line.clock.advance(60_000)
    assert fake.writes == [(1, 0x001, b"\x01")]  # asked once


@every_module
def test_two_modules_of_a_kind_mock(jd, line, module):
    zeros = bytes(len(HALF[module]))
    line.plug(_device(module, zeros, ident="0000000000000001"))
    line.plug(_device(module, ident="0000000000000002"))
    assert _sensor(jd, module, 0)[1]() == 0
    assert _sensor(jd, module, 1)[1]() == pytest.approx(50.0, abs=0.01)


@pytest.mark.parametrize(("module", "twin"), [(SOLAR, "LightSensor"), (SONAR, "UltrasonicSensor")])
def test_module_with_the_service_of_a_kittenbot_one_mock(jd, line, module, twin):
    """The bus compares the services: each object takes a module, the first free one."""
    line.plug(_device(module, bytes(len(HALF[module])), ident="0000000000000001"))
    line.plug(_device(module, ident="0000000000000002"))
    first, second = _sensor(jd, module)[1], _sensor(jd, (twin, module[1]))[1]
    assert first() == 0
    assert second() == pytest.approx(50.0, abs=0.01)


def test_devices_names_the_three_modules_mock(jd, line, capsys):
    products = {MOISTURE: 870361737, SOLAR: 1005257879, SONAR: 926591985}
    for n, (module, product) in enumerate(products.items(), 1):
        line.plug(_device(module, ident="%016x" % n, product=product))
    assert [name for _, name in jd.devices()] == [
        "Moisture Sensor",
        "Solar Sensor",
        "Sonar Sensor",
    ]


@pytest.mark.parametrize("name", ["moisturesensor", "Moisture", "Dial", "_nothing"])
def test_unknown_name_is_an_attribute_error_mock(jd, name):
    with pytest.raises(AttributeError):
        getattr(jd, name)
