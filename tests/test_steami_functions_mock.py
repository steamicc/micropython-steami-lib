"""Tests of the STeaMi function classes (steami.handle and one module per function)."""

import ast
import json
import math
import sys
import types
from pathlib import Path

import pytest

from tests.fake_machine import FakePin, steami_chips
from tests.fake_machine.i2c_bus import FakeI2CBus
from tests.fake_machine.mcp23009 import ADDR as MCP_ADDR
from tests.fake_machine.mcp23009 import (
    DOWN,
    GPINTEN,
    GPIO,
    GPPU,
    INTCON,
    IODIR,
    LEFT,
    RIGHT,
    UP,
    FakeMCP23009,
)
from tests.test_steami_board_mock import (  # noqa: F401 (board_module is a fixture)
    Setup,
    board_module,
    calibration,
)

V1AB = "V1a/V1b"
HINT = "Check the board or try another one."


class Board(Setup):
    """A board under test whose log holds every bus transfer, not only readfrom_mem."""

    def __init__(self, module, release="V1c", **kwargs):
        super().__init__(module, release, **kwargs)
        for name in ("readfrom_mem_into", "readfrom", "writeto", "writeto_mem", "writevto"):
            self._log(name)

    def _log(self, name):
        method = getattr(self.bus, name)

        def logged(addr, *args, **kwargs):
            self.reads.append((addr, name))
            return method(addr, *args, **kwargs)

        setattr(self.bus, name, logged)

    def messages(self):
        """The coded lines, without the board banner."""
        return [line for line in self.lines if not line.startswith("[STeaMi] Board")]


@pytest.fixture
def steami(board_module):  # noqa: F811 (the imported fixture)
    """The board module, the const module and the function classes."""
    from steami.accelerometer import Accelerometer
    from steami.battery import Battery
    from steami.buttons import Buttons
    from steami.color import Color
    from steami.compass import Compass
    from steami.distance import Distance
    from steami.gesture import Gesture
    from steami.gyroscope import Gyroscope
    from steami.handle import Handle
    from steami.humidity import Humidity
    from steami.led import Led
    from steami.light import Light
    from steami.magnetometer import Magnetometer
    from steami.pad import Pad
    from steami.pressure import Pressure
    from steami.proximity import Proximity
    from steami.temperature import Temperature
    from steami.usb_file import UsbFile

    yield {
        "board": board_module,
        "const": board_module[1],
        "Handle": Handle,
        "Battery": Battery,
        "Distance": Distance,
        "Temperature": Temperature,
        "Humidity": Humidity,
        "Pressure": Pressure,
        "Accelerometer": Accelerometer,
        "Gyroscope": Gyroscope,
        "Magnetometer": Magnetometer,
        "Compass": Compass,
        "Light": Light,
        "Proximity": Proximity,
        "Color": Color,
        "Gesture": Gesture,
        "Buttons": Buttons,
        "Led": Led,
        "Pad": Pad,
        "UsbFile": UsbFile,
    }


def board(steami, release="V1c", config="", zone=False, **kwargs):
    """A board found by probing, unless a config is given."""
    return Board(steami["board"], release, config=config, zone=zone, **kwargs)


def unknown_release(steami, present=()):
    """A board whose release cannot be found, with some environment chips still answering.

    The probing reads of the chips in `present` get a wrong ID once, so that
    detection fails while their drivers start normally afterwards.
    """
    missing = tuple(c for c in ("WSEN-HIDS", "WSEN-PADS") if c not in present)
    s = Board(steami["board"], V1AB, missing=(*missing, "APDS-9960"), config="", zone=False)
    if "BME280" in present:
        s.bus._devices[0x76] = FakeI2CBus({0x76: steami_chips.image("BME280")})._devices[0x76]
    for chip in present:
        reg = 0xD0 if chip == "BME280" else 0x0F
        s.bus.set_register_sequence(steami_chips.ADDRESS[chip], reg, [b"\x00"])
    assert s.steami.begin() == ""
    s.reads.clear()
    return s


def first_contacts(s):
    """The addresses in the order they were first used on the bus."""
    order = []
    for addr, _ in s.reads:
        if addr not in order:
            order.append(addr)
    return order


# --------------------------------------------------
# Routing
# --------------------------------------------------


@pytest.mark.parametrize(
    ("cls", "release", "missing", "chip"),
    [
        ("Temperature", "V1c", (), "BME280"),
        ("Temperature", V1AB, (), "WSEN-HIDS"),
        ("Temperature", V1AB, ("WSEN-HIDS",), "WSEN-PADS"),
        ("Humidity", "V1c", (), "BME280"),
        ("Humidity", V1AB, (), "WSEN-HIDS"),
        ("Pressure", "V1c", (), "BME280"),
        ("Pressure", V1AB, (), "WSEN-PADS"),
    ],
)
def test_mock_routing(steami, cls, release, missing, chip):
    board(steami, release, missing=missing)
    handle = steami[cls]()
    assert handle.chip() == ""
    assert handle.begin() is True
    assert handle.chip() == chip
    assert handle.is_available() is True
    assert handle.status() == steami["const"].Status.OK
    assert handle.error() == ""


@pytest.mark.parametrize(
    ("cls", "present", "chip", "tried"),
    [
        ("Temperature", ("BME280", "WSEN-HIDS", "WSEN-PADS"), "BME280", [0x76]),
        ("Temperature", ("WSEN-HIDS", "WSEN-PADS"), "WSEN-HIDS", [0x76, 0x5F]),
        ("Temperature", ("WSEN-PADS",), "WSEN-PADS", [0x76, 0x5F, 0x5D]),
        ("Humidity", ("BME280",), "BME280", [0x76]),
        ("Humidity", ("WSEN-HIDS",), "WSEN-HIDS", [0x76, 0x5F]),
        ("Pressure", ("BME280",), "BME280", [0x76]),
        ("Pressure", ("WSEN-PADS",), "WSEN-PADS", [0x76, 0x5D]),
    ],
)
def test_mock_routing_unknown_release(steami, cls, present, chip, tried):
    s = unknown_release(steami, present)
    handle = steami[cls]()
    assert handle.begin() is True
    assert handle.chip() == chip
    # Candidates are tried in the order of the table.
    assert first_contacts(s) == tried


# --------------------------------------------------
# Reads
# --------------------------------------------------


def expected(chip, method, *args):
    """What the chip's own driver computes from the same register image."""
    import bme280
    import wsen_hids
    import wsen_pads

    cls = {
        "BME280": bme280.BME280,
        "WSEN-HIDS": wsen_hids.WSEN_HIDS,
        "WSEN-PADS": wsen_pads.WSEN_PADS,
    }[chip]
    release = "V1c" if chip == "BME280" else V1AB
    return getattr(cls(steami_chips.board(release)), method)(*args)


@pytest.mark.parametrize(
    ("cls", "release", "missing", "chip", "method"),
    [
        ("Temperature", "V1c", (), "BME280", "temperature"),
        ("Temperature", V1AB, (), "WSEN-HIDS", "temperature"),
        ("Temperature", V1AB, ("WSEN-HIDS",), "WSEN-PADS", "temperature"),
        ("Humidity", "V1c", (), "BME280", "humidity"),
        ("Humidity", V1AB, (), "WSEN-HIDS", "humidity"),
        ("Pressure", "V1c", (), "BME280", "pressure_hpa"),
        ("Pressure", V1AB, (), "WSEN-PADS", "pressure_hpa"),
    ],
)
def test_mock_read(steami, cls, release, missing, chip, method):
    board(steami, release, missing=missing)
    value = steami[cls]().read()
    assert value == pytest.approx(expected(chip, method))
    assert not math.isnan(value)


def test_mock_read_values_are_plausible(steami):
    board(steami)
    assert 10 < steami["Temperature"]().read() < 40
    assert 0 < steami["Humidity"]().read() < 100
    assert 900 < steami["Pressure"]().read() < 1100


def test_mock_altitude_bme280(steami):
    board(steami)
    pressure = steami["Pressure"]()
    assert pressure.altitude() == pytest.approx(expected("BME280", "altitude"))


def test_mock_altitude_wsen_pads(steami):
    board(steami, V1AB)
    p = expected("WSEN-PADS", "pressure_hpa")
    assert steami["Pressure"]().altitude(1000.0) == pytest.approx(
        44330.0 * (1.0 - (p / 1000.0) ** 0.1903)
    )


def test_mock_altitude_absent(steami):
    board(steami, missing=("BME280",))
    pressure = steami["Pressure"]()
    assert math.isnan(pressure.altitude())
    board(steami)
    pressure = steami["Pressure"]()
    assert math.isnan(pressure.altitude(0))
    assert math.isnan(pressure.altitude(-5))


def test_mock_set_offset_adds_to_calibrated_reading(steami):
    s = board(steami, config=calibration(bme={"g": 1.0, "o": -0.5}), zone=True)
    temperature = steami["Temperature"]()
    raw = expected("BME280", "temperature")
    assert temperature.read() == pytest.approx(raw - 0.5)
    assert s.steami.calibrated("BME280") is True
    temperature.set_offset(2)
    assert temperature.read() == pytest.approx(raw + 1.5)
    # The offset belongs to this object: the shared driver is not changed.
    assert steami["Temperature"]().read() == pytest.approx(raw - 0.5)


def test_mock_failed_read_returns_nan(steami):
    s = board(steami, V1AB)
    temperature = steami["Temperature"]()
    humidity = steami["Humidity"]()
    pressure = steami["Pressure"]()
    assert temperature.begin() and humidity.begin() and pressure.begin()
    # The chips stop answering after begin(): the drivers raise their own errors.
    del s.bus._devices[0x5F]
    del s.bus._devices[0x5D]
    assert math.isnan(temperature.read())
    assert math.isnan(humidity.read())
    assert math.isnan(pressure.read())
    assert math.isnan(pressure.altitude())
    assert temperature.status() == steami["const"].Status.OK


# --------------------------------------------------
# Absence and messages
# --------------------------------------------------


@pytest.mark.parametrize(
    ("cls", "chip", "address", "noun"),
    [
        ("Temperature", "BME280", 0x76, "temperature sensor"),
        ("Humidity", "BME280", 0x76, "humidity sensor"),
        ("Pressure", "BME280", 0x76, "pressure sensor"),
    ],
)
def test_mock_absent_e10(steami, cls, chip, address, noun):
    # Found by probing the BME280's ID; then the chip stops answering.
    s = board(steami)
    assert s.steami.begin() == "V1c"
    del s.bus._devices[0x76]
    handle = steami[cls]()
    assert handle.begin() is False
    const = steami["const"]
    assert handle.status() == const.Status.NOT_RESPONDING
    assert handle.error() == "no answer"
    assert handle.is_available() is False
    assert handle.chip() == ""
    assert math.isnan(handle.read())
    assert s.messages() == [
        "[STeaMi] {}: the {} {} (I2C 0x{:02X}) did not answer. {} (E10)".format(
            cls, chip, noun, address, HINT
        )
    ]


def test_mock_absent_several_candidates_e10(steami):
    s = board(steami, V1AB, missing=("WSEN-HIDS", "WSEN-PADS"))
    temperature = steami["Temperature"]()
    assert math.isnan(temperature.read())
    assert s.messages() == [
        "[STeaMi] Temperature: no temperature sensor answered (WSEN-HIDS, WSEN-PADS). "
        + HINT
        + " (E10)"
    ]


def test_mock_absent_unknown_release_e10(steami):
    s = unknown_release(steami)
    s.lines.clear()
    assert steami["Temperature"]().begin() is False
    assert steami["Humidity"]().begin() is False
    assert steami["Pressure"]().begin() is False
    assert s.messages() == [
        "[STeaMi] Temperature: no temperature sensor answered (BME280, WSEN-HIDS, WSEN-PADS). "
        + HINT
        + " (E10)",
        "[STeaMi] Humidity: no humidity sensor answered (BME280, WSEN-HIDS). " + HINT + " (E10)",
        "[STeaMi] Pressure: no pressure sensor answered (BME280, WSEN-PADS). " + HINT + " (E10)",
    ]


def test_mock_message_once_per_class(steami):
    s = board(steami, V1AB, missing=("WSEN-HIDS", "WSEN-PADS"))
    for _ in range(3):
        assert steami["Temperature"]().begin() is False
    assert len(s.messages()) == 1


def test_mock_e11_forced(steami):
    s = board(steami, V1AB)
    s.steami.begin("V1c")
    temperature = steami["Temperature"]()
    assert temperature.begin() is False
    assert temperature.status() == steami["const"].Status.NOT_RESPONDING
    assert temperature.error() == "no answer"
    assert s.messages() == [
        (
            "[STeaMi] Temperature: this STeaMi is set as a V1c (forced by Steami.begin()), but its "
            "BME280 temperature sensor (I2C 0x76) did not answer. Check Steami.begin() or the board "
            "config. (E11)"
        )
    ]


def test_mock_e11_forced_names_the_first_candidate(steami):
    s = board(steami)
    s.steami.begin("V1a")
    assert steami["Temperature"]().begin() is False
    assert s.messages() == [
        (
            "[STeaMi] Temperature: this STeaMi is set as a V1a (forced by Steami.begin()), but its "
            "WSEN-HIDS temperature sensor (I2C 0x5F) did not answer. Check Steami.begin() or the "
            "board config. (E11)"
        )
    ]


def test_mock_e11_config(steami):
    s = board(steami, V1AB, config='{"rev": 131}', zone=True)
    assert steami["Humidity"]().begin() is False
    assert s.messages() == [
        (
            "[STeaMi] Humidity: this STeaMi is set as a V1c (read from the board config), but its "
            "BME280 humidity sensor (I2C 0x76) did not answer. Check Steami.begin() or the board "
            "config. (E11)"
        )
    ]


def test_mock_probe_origin_gives_e10_not_e11(steami):
    s = board(steami, V1AB, missing=("WSEN-PADS",))
    assert s.steami.origin() == steami["const"].Origin.PROBE
    assert steami["Pressure"]().begin() is False
    assert s.messages() == [
        "[STeaMi] Pressure: the WSEN-PADS pressure sensor (I2C 0x5D) did not answer. "
        + HINT
        + " (E10)"
    ]


class _Handles:
    """Handles of functions that Task 5 has no class for, to reach every branch of Handle."""

    @staticmethod
    def distance(steami):
        class Distance(steami["Handle"]):
            _NOUN = "distance sensor"

            def __init__(self):
                super().__init__(steami["const"].Function.DISTANCE)

        return Distance()

    @staticmethod
    def light(steami):
        class Light(steami["Handle"]):
            _NOUN = "light sensor"
            _FALLBACK = "read() will return 0."

            def __init__(self):
                super().__init__(steami["const"].Function.LIGHT)

        return Light()


def test_mock_forced_but_same_chip_on_every_release_gives_e10(steami):
    s = board(steami, missing=("VL53L1X",))
    s.steami.begin("V1c")
    distance = _Handles.distance(steami)
    assert distance.begin() is False
    assert s.messages() == [
        "[STeaMi] Distance: the VL53L1X distance sensor (I2C 0x29) did not answer. "
        + HINT
        + " (E10)"
    ]


def test_mock_not_on_this_board_e20(steami):
    s = board(steami)
    light = _Handles.light(steami)
    assert light.begin() is False
    assert light.status() == steami["const"].Status.NOT_ON_THIS_BOARD
    assert light.error() == "not on this board"
    assert light._driver() is None
    assert s.messages() == [
        (
            "[STeaMi] Light: this STeaMi is a V1c, it has no light sensor (APDS-9960 is on V1a/V1b "
            "only). read() will return 0. (E20)"
        )
    ]


# --------------------------------------------------
# Drivers that are not on the board (E21)
# --------------------------------------------------


@pytest.fixture
def without_driver(steami, monkeypatch):
    """Make some driver modules missing, as on a firmware that does not hold them."""

    def remove(*names):
        for name in names:
            monkeypatch.setitem(sys.modules, name, None)  # import raises ImportError

    return remove


def not_installed(who, module):
    return (
        f"[STeaMi] {who}: the driver {module} is not on this board. Send the program from "
        "https://python.steami.cc to install it. (E21)"
    )


@pytest.mark.parametrize(
    ("cls", "module"),
    [("Humidity", "wsen_hids"), ("Pressure", "wsen_pads"), ("Light", "apds9960")],
)
def test_mock_missing_driver_e21(steami, without_driver, cls, module):
    without_driver(module)
    s = board(steami, V1AB)
    handle = steami[cls]()
    assert handle.begin() is False
    handle.read()
    assert handle.status() == steami["const"].Status.NOT_RESPONDING
    assert s.messages() == [not_installed(cls, module)]


def test_mock_missing_driver_e21_on_a_forced_release(steami, without_driver):
    without_driver("wsen_hids")
    s = board(steami, V1AB)
    s.steami.begin("V1b")
    assert steami["Humidity"]().begin() is False
    assert s.messages() == [not_installed("Humidity", "wsen_hids")]


def test_mock_missing_driver_falls_back_silently(steami, without_driver):
    without_driver("wsen_hids")
    s = board(steami, V1AB)
    temperature = steami["Temperature"]()
    assert temperature.begin() is True
    assert temperature.chip() == "WSEN-PADS"
    assert s.messages() == []


def test_mock_missing_drivers_on_an_unknown_release(steami, without_driver):
    without_driver("wsen_hids", "wsen_pads")
    s = unknown_release(steami, ("BME280",))
    assert steami["Temperature"]().chip() == ""
    assert steami["Temperature"]().begin() is True
    s = unknown_release(steami)
    assert steami["Temperature"]().begin() is False
    assert len(s.messages()) == 2  # E01, then E10
    assert s.messages()[-1].endswith("(E10)")


def test_mock_missing_driver_is_tried_again_after_end(steami, without_driver, monkeypatch):
    with monkeypatch.context():
        without_driver("wsen_hids")
        board(steami, V1AB)
        assert steami["Humidity"]().begin() is False
    monkeypatch.undo()
    board(steami, V1AB)  # calls Steami.end()
    assert steami["Humidity"]().begin() is True


def test_mock_missing_common_driver_still_raises(steami, without_driver):
    without_driver("vl53l1x")
    board(steami)
    with pytest.raises(ImportError):
        steami["Distance"]().begin()


def test_mock_driver_is_the_shared_one(steami):
    s = board(steami)
    temperature = steami["Temperature"]()
    assert temperature._driver() is s.steami.bme280()
    assert temperature.status() == steami["const"].Status.OK


# --------------------------------------------------
# Bus traffic
# --------------------------------------------------


@pytest.mark.parametrize("cls", ["Temperature", "Humidity", "Pressure"])
def test_mock_no_retry_after_failed_begin(steami, cls):
    s = board(steami, missing=("BME280",))
    handle = steami[cls]()
    assert handle.begin() is False
    reads, lines = len(s.reads), list(s.lines)
    claims = []
    claim = s.steami.claim
    s.steami.claim = lambda chip: claims.append(chip) or claim(chip)
    for _ in range(10):
        assert math.isnan(handle.read())
    assert handle.begin() is False
    assert len(s.reads) == reads
    assert s.lines == lines
    # The handle itself does not try again (the board would answer from its cache).
    assert claims == []


def test_mock_no_bus_access_before_first_read(steami):
    s = board(steami)
    temperature = steami["Temperature"]()
    humidity = steami["Humidity"]()
    pressure = steami["Pressure"]()
    temperature.set_offset(1.0)
    assert temperature.status() == steami["const"].Status.NOT_STARTED
    assert temperature.error() == "not started"
    assert temperature.is_available() is False
    assert temperature.chip() == ""
    assert humidity.chip() == pressure.chip() == ""
    assert s.reads == []
    assert s.lines == []
    temperature.read()
    assert s.reads != []
    assert temperature.status() == steami["const"].Status.OK


def test_mock_begin_is_idempotent(steami):
    s = board(steami)
    temperature = steami["Temperature"]()
    assert temperature.begin() is True
    reads = len(s.reads)
    assert temperature.begin() is True
    assert len(s.reads) == reads


# --------------------------------------------------
# Errors inside reads
# --------------------------------------------------


def probe(steami, method, *args):
    """A temperature handle whose read() is _read(nan, method, *args)."""

    class Probe(steami["Handle"]):
        _NOUN = "temperature sensor"

        def __init__(self):
            super().__init__(steami["const"].Function.TEMPERATURE)

        def read(self):
            return self._read(float("nan"), method, *args)

    return Probe()


def test_mock_read_misspelt_method_raises(steami):
    board(steami)
    handle = probe(steami, "temprature")
    with pytest.raises(AttributeError):
        handle.read()
    assert handle.status() == steami["const"].Status.OK


def test_mock_read_wrong_argument_count_raises(steami):
    board(steami)
    with pytest.raises(TypeError):
        probe(steami, "temperature", 1).read()


def test_mock_read_driver_exception_gives_absent_value(steami):
    from wsen_hids.exceptions import WSENHIDSError

    s = board(steami, V1AB)
    humidity = steami["Humidity"]()
    assert humidity.begin() is True
    del s.bus._devices[0x5F]
    # The driver raises its own class, an OSError subclass (#320).
    with pytest.raises(WSENHIDSError) as info:
        s.steami.wsen_hids().humidity()
    assert isinstance(info.value, OSError)
    assert math.isnan(humidity.read())


def test_mock_read_with_a_function(steami):
    s = board(steami)
    assert probe(steami, lambda d, k: d.temperature() * k, 2).read() == pytest.approx(
        2 * expected("BME280", "temperature")
    )
    # Same policy as a method name: driver errors give the absent value...
    del s.bus._devices[0x76]
    assert math.isnan(probe(steami, lambda d: d.pressure_hpa()).read())
    # ...programming errors propagate.
    with pytest.raises(AttributeError):
        probe(steami, lambda d: d.no_such_method()).read()
    with pytest.raises(TypeError):
        probe(steami, lambda d: d.temperature(), 1).read()


# --------------------------------------------------
# Distance, Proximity and Battery
# --------------------------------------------------


def test_mock_distance_read_and_cm(steami):
    s = board(steami)
    distance = steami["Distance"]()
    assert distance.read() == 250
    assert isinstance(distance.read(), int)
    assert distance.cm() == pytest.approx(25.0)
    assert distance.chip() == "VL53L1X"
    assert s.messages() == []


def test_mock_distance_is_the_same_on_every_release(steami):
    board(steami, V1AB)
    assert steami["Distance"]().read() == 250


def test_mock_distance_begin_starts_ranging_once(steami):
    s = board(steami)
    s.steami.claim("VL53L1X")  # the driver exists; the function has not started it
    s.bus.clear_write_log()
    distance = steami["Distance"]()
    assert s.bus.get_write_log() == []
    assert distance.begin() is True
    start = (0x29, 0x0087, b"\x40")
    assert s.bus.get_write_log().count(start) == 1
    distance.begin()
    distance.read()
    assert s.bus.get_write_log().count(start) == 1


def test_mock_distance_zero_means_no_target(steami):
    s = board(steami)
    distance = steami["Distance"]()
    assert distance.begin() is True
    s.bus._devices[0x29][0x0089] = bytes(17)
    assert distance.read() == -1
    assert math.isnan(distance.cm())


def test_mock_distance_absent(steami):
    s = board(steami, missing=("VL53L1X",))
    distance = steami["Distance"]()
    assert distance.read() == -1
    assert math.isnan(distance.cm())
    assert distance.status() == steami["const"].Status.NOT_RESPONDING
    assert s.messages() == [
        "[STeaMi] Distance: the VL53L1X distance sensor (I2C 0x29) did not answer. "
        + HINT
        + " (E10)"
    ]


def test_mock_distance_failed_read(steami):
    s = board(steami)
    distance = steami["Distance"]()
    assert distance.begin() is True
    del s.bus._devices[0x29]
    assert distance.read() == -1
    assert math.isnan(distance.cm())


def test_mock_distance_set_fast(steami):
    s = board(steami)
    distance = steami["Distance"]()
    assert distance.set_fast() is True  # begins on first use
    assert distance.status() == steami["const"].Status.OK
    bus = s.bus._devices[0x29]
    assert bus[0x004B] == b"\x14"  # short mode
    assert bus[0x005E][:2] == b"\x00\xd6"  # 33 ms
    assert distance.read() == 250
    assert s.messages() == []


def test_mock_proximity_shares_the_fast_ranging(steami):
    s = board(steami)
    assert steami["Distance"]().set_fast() is True
    proximity = steami["Proximity"]()
    proximity.read()
    s.bus.clear_write_log()
    proximity.read()
    assert (0x29, 0x0087, b"\x40") not in s.bus.get_write_log()
    assert s.bus._devices[0x29][0x004B] == b"\x14"


def test_mock_distance_set_fast_absent(steami):
    board(steami, missing=("VL53L1X",))
    assert steami["Distance"]().set_fast() is False


def test_mock_distance_set_fast_failed_write(steami):
    s = board(steami)
    distance = steami["Distance"]()
    assert distance.begin() is True
    del s.bus._devices[0x29]
    assert distance.set_fast() is False


def at_distance(s, mm):
    """Make the shared VL53L1X driver read mm millimetres."""
    s.steami.vl53l1x().read = lambda: mm


@pytest.mark.parametrize(
    ("mm", "expected"),
    [(1, 254), (100, 155), (254, 1), (255, 0), (1000, 0), (0, 0)],
)
def test_mock_proximity_read(steami, mm, expected):
    s = board(steami)
    proximity = steami["Proximity"]()
    assert proximity.begin() is True
    at_distance(s, mm)
    assert proximity.read() == expected
    assert isinstance(proximity.read(), int)
    assert s.messages() == []


def test_mock_proximity_reads_the_vl53l1x(steami):
    s = board(steami)
    proximity = steami["Proximity"]()
    assert proximity.read() == 5  # the fake sensor reads 250 mm
    assert proximity.chip() == "VL53L1X"
    assert s.messages() == []


@pytest.mark.parametrize("release", ["V1c", V1AB])
def test_mock_proximity_is_on_every_release(steami, release):
    s = board(steami, release)
    proximity = steami["Proximity"]()
    assert proximity.begin() is True
    assert proximity.chip() == "VL53L1X"
    at_distance(s, 100)
    assert proximity.read() == 155
    assert s.messages() == []


def test_mock_proximity_shares_the_distance_driver(steami):
    s = board(steami)
    proximity, distance = steami["Proximity"](), steami["Distance"]()
    assert proximity.begin() and distance.begin()
    assert proximity._driver() is distance._driver() is s.steami.vl53l1x()
    at_distance(s, 80)
    assert distance.read() == 80
    assert proximity.read() == 175


@pytest.mark.parametrize(
    ("mm", "threshold", "expected"),
    [
        (99, None, True),
        (100, None, False),
        (0, None, False),  # no target
        (149, 150, True),
        (150, 150, False),
        (30, 20, False),
    ],
)
def test_mock_proximity_is_near(steami, mm, threshold, expected):
    s = board(steami)
    proximity = steami["Proximity"]()
    assert proximity.begin() is True
    at_distance(s, mm)
    near = proximity.is_near() if threshold is None else proximity.is_near(threshold)
    assert near is expected


def test_mock_proximity_absent(steami):
    s = board(steami, missing=("VL53L1X",))
    proximity = steami["Proximity"]()
    assert proximity.read() == 0
    assert proximity.is_near() is False
    assert proximity.status() == steami["const"].Status.NOT_RESPONDING
    assert s.messages() == [
        "[STeaMi] Proximity: the VL53L1X distance sensor (I2C 0x29) did not answer. "
        + HINT
        + " (E10)"
    ]


def test_mock_proximity_failed_read(steami):
    s = board(steami)
    proximity = steami["Proximity"]()
    assert proximity.begin() is True
    del s.bus._devices[0x29]
    assert proximity.read() == 0
    assert proximity.is_near() is False


def test_mock_battery_reads(steami):
    s = board(steami)
    battery = steami["Battery"]()
    assert battery.percent() == 92
    assert isinstance(battery.percent(), int)
    assert battery.voltage() == pytest.approx(3.7)
    assert battery.current() == 50
    assert isinstance(battery.current(), int)
    assert battery.is_charging() is True
    assert battery.capacity() == 600
    assert isinstance(battery.capacity(), int)
    assert battery.full_capacity() == 650
    assert isinstance(battery.full_capacity(), int)
    assert battery.chip() == "BQ27441"
    assert s.messages() == []


@pytest.mark.parametrize(
    ("raw", "charging"), [(b"\xce\xff", False), (b"\x00\x00", False), (b"\x01\x00", True)]
)
def test_mock_battery_is_charging_follows_the_sign_of_the_current(steami, raw, charging):
    s = board(steami)
    battery = steami["Battery"]()
    assert battery.begin() is True
    s.bus._devices[0x55][0x10] = raw
    assert battery.is_charging() is charging
    if raw == b"\xce\xff":
        assert battery.current() == -50


def test_mock_battery_zero_voltage_is_nan(steami):
    s = board(steami)
    battery = steami["Battery"]()
    assert battery.begin() is True
    s.bus._devices[0x55][0x04] = b"\x00\x00"
    assert math.isnan(battery.voltage())


def test_mock_battery_absent(steami):
    s = board(steami, missing=("BQ27441",))
    battery = steami["Battery"]()
    assert battery.percent() == 0
    assert math.isnan(battery.voltage())
    assert battery.current() == 0
    assert battery.is_charging() is False
    assert battery.capacity() == 0
    assert battery.full_capacity() == 0
    assert s.messages() == [
        (
            "[STeaMi] Battery: the BQ27441 battery gauge (I2C 0x55) did not answer. "
            "Plug in a battery, then reset the board. (E10)"
        )
    ]


def test_mock_battery_failed_read(steami):
    s = board(steami)
    battery = steami["Battery"]()
    assert battery.begin() is True
    del s.bus._devices[0x55]
    assert battery.percent() == 0
    assert math.isnan(battery.voltage())
    assert battery.current() == 0
    assert battery.is_charging() is False
    assert battery.capacity() == 0
    assert battery.full_capacity() == 0


# --------------------------------------------------
# Accelerometer, Gyroscope, Magnetometer and Compass
# --------------------------------------------------

CTRL1_XL = (0x6B, 0x10)


def set_raw(s, addr, reg, *values):
    """Put signed 16-bit values (little endian) in consecutive registers of a chip."""
    s.bus._devices[addr][reg] = b"".join(v.to_bytes(2, "little", signed=True) for v in values)


def set_field(s, x, y, z=0):
    """The raw magnetic field of the LIS2MDL, in LSB."""
    set_raw(s, 0x1E, 0xE8, x, y, z)


def nan_vector(vector):
    return all(math.isnan(v) for v in vector)


def test_mock_vector_is_a_namedtuple(steami):
    vector = steami["const"].Vector(1, 2, 3)
    assert (vector.x, vector.y, vector.z) == (1, 2, 3)
    assert tuple(vector) == (1, 2, 3)
    assert steami["const"].Vector._fields == ("x", "y", "z")


def test_mock_accelerometer_and_gyroscope_share_one_driver(steami):
    s = board(steami)
    accelerometer, gyroscope = steami["Accelerometer"](), steami["Gyroscope"]()
    assert accelerometer.begin() is True
    assert gyroscope.begin() is True
    assert accelerometer._driver() is gyroscope._driver() is s.steami.ism330dl()
    assert accelerometer.chip() == gyroscope.chip() == "ISM330DL"


def test_mock_accelerometer_begin_sets_8g_at_104hz(steami):
    s = board(steami)
    accelerometer = steami["Accelerometer"]()
    s.bus.clear_write_log()
    assert accelerometer.begin() is True
    # CTRL1_XL = ODR 104 Hz (0x4) << 4 | FS +-8 g (0b11) << 2
    writes = [w for w in s.bus.get_write_log() if w[:2] == CTRL1_XL]
    assert writes[-1] == (*CTRL1_XL, b"\x4c")
    accelerometer.begin()
    accelerometer.read()
    assert [w for w in s.bus.get_write_log() if w[:2] == CTRL1_XL] == writes


def test_mock_accelerometer_begin_waits_for_a_sample_at_8g(steami, monkeypatch):
    # The output registers keep the last +-2 g sample until the sensor takes
    # the next one, about 10 ms at 104 Hz: begin() waits so that the first
    # read is not converted with the wrong scale (4 times too large).
    import steami.accelerometer as accelerometer_module

    board(steami)
    events = []
    monkeypatch.setattr(accelerometer_module, "sleep_ms", events.append)
    accelerometer = steami["Accelerometer"]()
    assert accelerometer.begin() is True
    assert events == [20]
    accelerometer.begin()
    accelerometer.read()
    assert events == [20]


def test_mock_accelerometer_absent_does_not_wait(steami, monkeypatch):
    import steami.accelerometer as accelerometer_module

    board(steami, missing=("ISM330DL",))
    events = []
    monkeypatch.setattr(accelerometer_module, "sleep_ms", events.append)
    assert steami["Accelerometer"]().begin() is False
    assert events == []


def test_mock_gyroscope_does_not_change_the_accelerometer_range(steami):
    s = board(steami)
    gyroscope = steami["Gyroscope"]()
    assert gyroscope.begin() is True
    assert (*CTRL1_XL, b"\x4c") not in s.bus.get_write_log()


def test_mock_accelerometer_reads_g(steami):
    s = board(steami)
    accelerometer = steami["Accelerometer"]()
    set_raw(s, 0x6B, 0x28, 4096, -8192, 16384)
    vector = accelerometer.read()
    assert vector == pytest.approx((0.999424, -1.998848, 3.997696), abs=1e-6)  # 0.244 mg/LSB
    assert (accelerometer.x(), accelerometer.y(), accelerometer.z()) == pytest.approx(
        tuple(vector)
    )
    assert vector.x == vector[0]
    assert accelerometer.strength() == pytest.approx(math.sqrt(sum(v * v for v in vector)))
    assert accelerometer.chip() == "ISM330DL"
    assert s.messages() == []


def test_mock_accelerometer_includes_the_driver_offset(steami):
    s = board(steami)
    accelerometer = steami["Accelerometer"]()
    set_raw(s, 0x6B, 0x28, 0, 0, 4096)
    s.steami.ism330dl().set_accel_offset(0.0, 0.0, 0.25)
    assert accelerometer.z() == pytest.approx(0.999424 - 0.25)


@pytest.mark.parametrize(
    ("raw", "g", "shaken"),
    [((0, 0, 4096), None, False), ((0, 0, 9000), None, True), ((0, 0, 9000), 3.0, False)],
)
def test_mock_accelerometer_is_shaken(steami, raw, g, shaken):
    s = board(steami)
    accelerometer = steami["Accelerometer"]()
    set_raw(s, 0x6B, 0x28, *raw)  # 4096 is about 1 g, 9000 about 2.2 g
    assert (accelerometer.is_shaken() if g is None else accelerometer.is_shaken(g)) is shaken


def test_mock_accelerometer_shaken_is_a_strict_comparison(steami):
    s = board(steami)
    accelerometer = steami["Accelerometer"]()
    set_raw(s, 0x6B, 0x28, 0, 0, 4096)
    assert accelerometer.is_shaken(accelerometer.strength()) is False


@pytest.mark.parametrize(
    ("raw", "g", "falling"),
    [
        ((0, 0, 4096), None, False),  # at rest: 1 g
        ((0, 0, 400), None, True),  # about 0.1 g: free fall
        ((0, 0, 1600), None, False),  # about 0.39 g
        ((0, 0, 1600), 0.5, True),
    ],
)
def test_mock_accelerometer_is_falling(steami, raw, g, falling):
    s = board(steami)
    accelerometer = steami["Accelerometer"]()
    set_raw(s, 0x6B, 0x28, *raw)
    assert (accelerometer.is_falling() if g is None else accelerometer.is_falling(g)) is falling


def test_mock_accelerometer_falling_is_a_strict_comparison(steami):
    s = board(steami)
    accelerometer = steami["Accelerometer"]()
    set_raw(s, 0x6B, 0x28, 0, 0, 400)
    assert accelerometer.is_falling(accelerometer.strength()) is False


@pytest.mark.parametrize(
    ("raw", "text"),
    [
        ((0, 0, -4096), "SCREEN_UP"),
        ((0, 0, 4096), "SCREEN_DOWN"),
        ((4096, 0, 0), "TOP_EDGE_DOWN"),
        ((-4096, 0, 0), "BOTTOM_EDGE_DOWN"),
        ((0, 4096, 0), "RIGHT_EDGE_DOWN"),
        ((0, -4096, 0), "LEFT_EDGE_DOWN"),
        ((2048, 2048, 2048), "MOVING"),
    ],
)
def test_mock_accelerometer_orientation_is_the_driver_text(steami, raw, text):
    s = board(steami)
    accelerometer = steami["Accelerometer"]()
    set_raw(s, 0x6B, 0x28, *raw)
    assert accelerometer.orientation() == text
    assert accelerometer.orientation() == s.steami.ism330dl().orientation()


def test_mock_accelerometer_orientation_reads_at_8g(steami):
    # begin() sets +-8 g first: 4096 LSB is 1 g, not 0.25 g (which would be MOVING).
    s = board(steami)
    set_raw(s, 0x6B, 0x28, 0, 0, -4096)
    assert steami["Accelerometer"]().orientation() == "SCREEN_UP"


def test_mock_accelerometer_absent(steami):
    s = board(steami, missing=("ISM330DL",))
    accelerometer = steami["Accelerometer"]()
    assert nan_vector(accelerometer.read())
    assert math.isnan(accelerometer.x())
    assert math.isnan(accelerometer.strength())
    assert accelerometer.is_shaken() is False
    assert accelerometer.is_falling() is False
    assert accelerometer.orientation() == ""
    assert s.messages() == [
        "[STeaMi] Accelerometer: the ISM330DL accelerometer (I2C 0x6B) did not answer. "
        + HINT
        + " (E10)"
    ]


def test_mock_accelerometer_failed_read(steami):
    s = board(steami)
    accelerometer = steami["Accelerometer"]()
    assert accelerometer.begin() is True
    del s.bus._devices[0x6B]
    assert nan_vector(accelerometer.read())
    assert accelerometer.is_shaken() is False
    assert accelerometer.is_falling() is False
    assert accelerometer.orientation() == ""


def test_mock_gyroscope_reads_dps(steami):
    s = board(steami)
    gyroscope = steami["Gyroscope"]()
    set_raw(s, 0x6B, 0x22, 1000, -2000, 3000)
    expected_dps = s.steami.ism330dl().gyroscope_dps()
    vector = gyroscope.read()
    assert vector == pytest.approx(expected_dps)
    assert vector.x > 0 > vector.y
    assert (gyroscope.x(), gyroscope.y(), gyroscope.z()) == pytest.approx(expected_dps)
    assert s.messages() == []


def test_mock_gyroscope_absent(steami):
    s = board(steami, missing=("ISM330DL",))
    gyroscope = steami["Gyroscope"]()
    assert nan_vector(gyroscope.read())
    assert math.isnan(gyroscope.z())
    assert s.messages() == [
        "[STeaMi] Gyroscope: the ISM330DL gyroscope (I2C 0x6B) did not answer. " + HINT + " (E10)"
    ]


def test_mock_gyroscope_failed_read(steami):
    s = board(steami)
    gyroscope = steami["Gyroscope"]()
    assert gyroscope.begin() is True
    del s.bus._devices[0x6B]
    assert nan_vector(gyroscope.read())


def test_mock_magnetometer_reads_microtesla(steami):
    s = board(steami)
    magnetometer = steami["Magnetometer"]()
    set_field(s, 300, -150, 450)
    vector = magnetometer.read()
    assert vector == pytest.approx((45.0, -22.5, 67.5))  # 0.15 uT/LSB
    assert (magnetometer.x(), magnetometer.y(), magnetometer.z()) == pytest.approx(
        (45.0, -22.5, 67.5)
    )
    assert magnetometer.strength() == pytest.approx(math.sqrt(45.0**2 + 22.5**2 + 67.5**2))
    assert magnetometer.chip() == "LIS2MDL"
    assert s.messages() == []


def test_mock_magnetometer_subtracts_the_offset_in_lsb(steami):
    s = board(steami)
    magnetometer = steami["Magnetometer"]()
    set_field(s, 300, -150, 450)
    mag = s.steami.lis2mdl()
    mag.x_off, mag.y_off, mag.z_off = 100, -50, 50
    assert magnetometer.read() == pytest.approx((30.0, -15.0, 60.0))


def test_mock_magnetometer_uses_the_config_zone_calibration(steami):
    config = '{"rev": 131, "cm": {"hx": 100, "hy": -50, "hz": 50, "sx": 1, "sy": 1, "sz": 1}}'
    s = board(steami, config=config, zone=True)
    magnetometer = steami["Magnetometer"]()
    set_field(s, 300, -150, 450)
    assert magnetometer.read() == pytest.approx((30.0, -15.0, 60.0))
    assert s.steami.calibrated("LIS2MDL") is True


def test_mock_magnetometer_absent(steami):
    s = board(steami, missing=("LIS2MDL",))
    magnetometer = steami["Magnetometer"]()
    assert nan_vector(magnetometer.read())
    assert math.isnan(magnetometer.strength())
    magnetometer.calibrate(1)  # nothing to calibrate, no error
    assert s.messages() == [
        "[STeaMi] Magnetometer: the LIS2MDL magnetometer (I2C 0x1E) did not answer. "
        + HINT
        + " (E10)"
    ]


def test_mock_magnetometer_failed_read(steami):
    s = board(steami)
    magnetometer = steami["Magnetometer"]()
    assert magnetometer.begin() is True
    del s.bus._devices[0x1E]
    assert nan_vector(magnetometer.read())
    assert math.isnan(magnetometer.strength())


def test_mock_magnetometer_and_compass_share_one_driver(steami):
    s = board(steami)
    magnetometer, compass = steami["Magnetometer"](), steami["Compass"]()
    assert magnetometer.begin() is True
    assert compass.begin() is True
    assert magnetometer._driver() is compass._driver() is s.steami.lis2mdl()


@pytest.fixture
def fake_time(steami):
    """The sleeps of the LIS2MDL driver, recorded instead of waited for."""
    import lis2mdl.device

    sleeps = []
    saved = lis2mdl.device.sleep_ms
    lis2mdl.device.sleep_ms = sleeps.append
    yield sleeps
    lis2mdl.device.sleep_ms = saved


@pytest.mark.parametrize(
    ("x", "y", "heading"),
    [
        (0, 100, 0),
        (-100, 100, 45),
        (-100, 0, 90),
        (-100, -100, 135),
        (0, -100, 180),
        (100, -100, 225),
        (100, 0, 270),
        (100, 100, 315),
    ],
)
def test_mock_compass_heading_of_a_known_field(steami, x, y, heading):
    s = board(steami)
    compass = steami["Compass"]()
    set_field(s, x, y, 300)
    assert compass.heading() == pytest.approx(heading)
    assert s.messages() == []


def test_mock_compass_heading_is_in_0_360(steami):
    s = board(steami)
    compass = steami["Compass"]()
    set_field(s, 300, -150)  # atan2(-300, -150) is negative
    assert compass.heading() == pytest.approx(243.4349, abs=1e-3)


@pytest.mark.parametrize(
    ("heading", "text"),
    [
        (0, "N"),
        (22.4, "N"),
        (22.5, "NE"),
        (45, "NE"),
        (67.5, "E"),
        (90, "E"),
        (112.5, "SE"),
        (157.5, "S"),
        (180, "S"),
        (202.5, "SW"),
        (247.5, "W"),
        (270, "W"),
        (292.5, "NW"),
        (337.4, "NW"),
        (337.5, "N"),
    ],
)
def test_mock_compass_direction_sectors(steami, heading, text):
    s = board(steami)
    compass = steami["Compass"]()
    set_field(s, 0, 100)  # north: the declination moves the heading
    compass.set_declination(heading)
    assert compass.heading() == pytest.approx(heading)
    assert compass.direction() == text


def test_mock_compass_declination_set_before_begin_is_applied_once_started(steami):
    s = board(steami)
    compass = steami["Compass"]()
    set_field(s, 0, 100)
    compass.set_declination(-2.5)
    assert s.bus.get_write_log() == [] and s.reads == []  # still no hardware
    assert compass.heading() == pytest.approx(357.5)
    compass.set_declination(10)  # after begin(): reaches the driver at once
    assert s.steami.lis2mdl()._declination_deg == 10
    assert compass.heading() == pytest.approx(10)


def test_mock_compass_declination_is_shared_with_the_driver_only(steami):
    s = board(steami)
    compass = steami["Compass"]()
    compass.set_declination(3)
    assert compass.begin() is True
    assert s.steami.lis2mdl()._declination_deg == 3


def test_mock_compass_absent(steami):
    s = board(steami, missing=("LIS2MDL",))
    compass = steami["Compass"]()
    assert math.isnan(compass.heading())
    assert compass.direction() == ""
    compass.set_declination(5)
    compass.calibrate(1)
    assert s.messages() == [
        "[STeaMi] Compass: the LIS2MDL compass (I2C 0x1E) did not answer. " + HINT + " (E10)"
    ]


def test_mock_compass_failed_read(steami):
    s = board(steami)
    compass = steami["Compass"]()
    assert compass.begin() is True
    del s.bus._devices[0x1E]
    assert math.isnan(compass.heading())
    assert compass.direction() == ""


def set_accel_g(s, ax, ay, az):
    """The raw acceleration of the ISM330DL at +-8 g (0.244 mg/LSB), from values in g."""
    set_raw(s, 0x6B, 0x28, *(round(v / 0.000244) for v in (ax, ay, az)))


@pytest.mark.parametrize(("x", "y"), [(0, 100), (-100, 100), (-100, 0), (300, -150), (100, 100)])
def test_mock_compass_tilt_heading_flat_is_the_flat_heading(steami, x, y):
    s = board(steami)
    compass = steami["Compass"]()
    set_field(s, x, y, 300)
    set_accel_g(s, 0, 0, -1)  # screen up and flat
    assert compass.heading_tilt_compensated() == compass.heading()
    assert s.messages() == []


def test_mock_compass_tilt_heading_sets_the_accelerometer_range(steami):
    s = board(steami)
    compass = steami["Compass"]()
    set_field(s, 0, 100, 300)
    set_accel_g(s, 0, 0, -1)
    s.bus.clear_write_log()
    assert compass.heading_tilt_compensated() == pytest.approx(0)
    assert (*CTRL1_XL, b"\x4c") in s.bus.get_write_log()  # +-8 g at 104 Hz, as Accelerometer


@pytest.mark.parametrize("sign", [1, -1])
def test_mock_compass_tilt_heading_removes_the_roll_error(steami, sign):
    # Pointing north with the right edge raised by 20 degrees, dip 60 degrees.
    s = board(steami)
    compass = steami["Compass"]()
    driver_sign = s.steami.lis2mdl()._MAG_Z_SIGN
    r = math.radians(20 * sign)
    h, v = 500 * 0.5, 500 * math.sqrt(3) / 2
    field = (-v * math.sin(r), h, driver_sign * -v * math.cos(r))
    set_field(s, *(round(c) for c in field))
    set_accel_g(s, 0, -math.sin(r), -math.cos(r))
    tilt = compass.heading_tilt_compensated()
    assert min(tilt, 360 - tilt) == pytest.approx(0, abs=0.1)
    flat = compass.heading()
    assert min(flat, 360 - flat) > 25  # the flat heading is about 30 degrees off


def test_mock_compass_tilt_heading_without_accelerometer(steami):
    s = board(steami, missing=("ISM330DL",))
    compass = steami["Compass"]()
    set_field(s, 0, 100, 300)
    assert math.isnan(compass.heading_tilt_compensated())
    assert math.isnan(compass.heading_tilt_compensated())
    assert compass.heading() == pytest.approx(0)  # the flat heading does not need it
    messages = s.messages()  # reported once, under the Accelerometer name
    assert len(messages) == 1
    assert messages[0].startswith("[STeaMi] Accelerometer: ")
    assert "(E10)" in messages[0]


def test_mock_compass_tilt_heading_without_magnetometer(steami):
    s = board(steami, missing=("LIS2MDL",))
    compass = steami["Compass"]()
    set_accel_g(s, 0, 0, -1)
    s.bus.clear_write_log()
    s.reads.clear()
    assert math.isnan(compass.heading_tilt_compensated())
    # As Arduino: the accelerometer is neither set up nor read (its range stays as it was).
    assert [w for w in s.bus.get_write_log() if w[:2] == CTRL1_XL] == []
    assert [r for r in s.reads if r[0] == 0x6B] == []


def test_mock_compass_tilt_heading_without_both_sensors_reports_the_compass_only(steami):
    s = board(steami, missing=("LIS2MDL", "ISM330DL"))
    compass = steami["Compass"]()
    assert math.isnan(compass.heading_tilt_compensated())
    messages = s.messages()
    assert len(messages) == 1
    assert messages[0].startswith("[STeaMi] Compass: ")
    assert "(E10)" in messages[0]


@pytest.mark.parametrize("address", [0x6B, 0x1E])
def test_mock_compass_tilt_heading_failed_read(steami, address):
    s = board(steami)
    compass = steami["Compass"]()
    set_field(s, 0, 100, 300)
    set_accel_g(s, 0, 0, -1)
    assert compass.heading_tilt_compensated() == pytest.approx(0)
    del s.bus._devices[address]
    assert math.isnan(compass.heading_tilt_compensated())


def test_mock_compass_tilt_heading_without_gravity_is_nan(steami):
    s = board(steami)
    compass = steami["Compass"]()
    set_field(s, 0, 100, 300)
    set_accel_g(s, 0, 0, 0)
    assert math.isnan(compass.heading_tilt_compensated())


@pytest.mark.parametrize("cls", ["Magnetometer", "Compass"])
def test_mock_calibrate_stores_the_result_in_the_driver(steami, fake_time, cls):
    s = board(steami, config='{"rev": 131}', zone=True)
    function = steami[cls]()
    assert function.begin() is True
    mag = s.steami.lis2mdl()
    fields = [(100, 200, 300), (300, 600, 500), (200, 400, 100)]
    calls = []

    def moving_field():
        calls.append(1)
        return fields[len(calls) % 3]

    mag.magnetic_field = moving_field
    s.bus.clear_write_log()
    fake_time.clear()  # the sleeps of the driver start
    function.calibrate(2)
    assert len(calls) == 2 * 50  # 50 samples a second, 20 ms apart
    assert fake_time == [20] * 100
    assert (mag.x_off, mag.y_off, mag.z_off) == (200, 400, 300)
    assert (mag.x_scale, mag.y_scale, mag.z_scale) == (100, 200, 200)
    # Nothing is written to the board: the config zone keeps what it has.
    assert s.bus.get_write_log() == []
    assert s.bridge.config == '{"rev": 131}'


@pytest.mark.parametrize("cls", ["Magnetometer", "Compass"])
def test_mock_calibrate_default_is_12_seconds(steami, fake_time, cls):
    s = board(steami)
    function = steami[cls]()
    set_field(s, 1, 2, 3)
    assert function.begin() is True
    fake_time.clear()
    function.calibrate()
    assert len(fake_time) == 12 * 50


@pytest.mark.parametrize("cls", ["Magnetometer", "Compass"])
def test_mock_calibrate_zero_seconds_changes_nothing(steami, fake_time, cls):
    s = board(steami)
    function = steami[cls]()
    assert function.begin() is True
    mag = s.steami.lis2mdl()
    mag.set_calibrate_step(5, 6, 7, 1.5, 2.5, 3.5)
    fake_time.clear()
    function.calibrate(0)
    assert fake_time == []
    assert (mag.x_off, mag.y_scale) == (5, 2.5)


@pytest.mark.parametrize("cls", ["Magnetometer", "Compass"])
def test_mock_calibrate_caps_the_samples(steami, cls):
    s = board(steami)
    function = steami[cls]()
    assert function.begin() is True
    asked = []
    s.steami.lis2mdl().calibrate_minmax_3d = lambda samples, delay: asked.append((samples, delay))
    function.calibrate(5000)  # 250000 samples would not fit in 16 bits
    assert asked == [(65535, 20)]


def test_mock_compass_heading_uses_the_calibration(steami, fake_time):
    s = board(steami)
    compass = steami["Compass"]()
    set_field(s, -50, 100)
    s.steami.lis2mdl().set_calibrate_step(-50, 0, 0, 1, 1, 1)  # the offset cancels x
    assert compass.heading() == pytest.approx(0)


# --------------------------
# Light, Color and Gesture
# --------------------------

ENABLE = 0x80
AEN, GEN = 1 << 1, 1 << 6  # ambient light and gesture engines in ENABLE


def enable_bits(s):
    return s.bus._devices[0x39][ENABLE][0]


def enable_writes(s):
    return [w for w in s.bus.get_write_log() if w[:2] == (0x39, ENABLE)]


@pytest.fixture
def apds_time(steami):
    """The clock and the sleeps of the gesture function and of the APDS-9960 driver."""
    import apds9960.device
    import steami.gesture

    clock = [0]
    saved = (apds9960.device.sleep_ms, steami.gesture.ticks_ms, steami.gesture.ticks_diff)
    apds9960.device.sleep_ms = lambda ms: None
    steami.gesture.ticks_ms = lambda: clock[0]
    steami.gesture.ticks_diff = lambda a, b: a - b
    yield clock
    apds9960.device.sleep_ms, steami.gesture.ticks_ms, steami.gesture.ticks_diff = saved


def test_mock_light_reads_the_clear_channel(steami):
    s = board(steami, V1AB)
    light = steami["Light"]()
    assert light.read() == 256
    assert light.chip() == "APDS-9960"
    assert s.messages() == []


def test_mock_color_reads_a_tuple_and_each_channel(steami):
    board(steami, V1AB)
    color = steami["Color"]()
    assert color.read() == (128, 64, 32)
    assert isinstance(color.read(), tuple)
    assert (color.red(), color.green(), color.blue()) == (128, 64, 32)


def test_mock_color_rgb_scales_the_largest_channel_to_255(steami):
    board(steami, V1AB)
    color = steami["Color"]()
    # (128, 64, 32): 128 -> 255, the others rounded as Arduino SteamiColor::rgb().
    assert color.rgb() == (255, 128, 64)
    assert isinstance(color.rgb(), tuple)


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ((0, 0, 0), (0, 0, 0)),
        ((3, 0, 1), (255, 0, 85)),
        ((7, 2, 1), (255, 73, 36)),
        ((65535, 65535, 1), (255, 255, 0)),
        ((1, 1, 1), (255, 255, 255)),
    ],
)
def test_mock_color_rgb_rounds_as_arduino(steami, counts, expected):
    s = board(steami, V1AB)
    color = steami["Color"]()
    assert color.begin() is True
    driver = s.steami.apds9960()
    driver.red_light = lambda: counts[0]
    driver.green_light = lambda: counts[1]
    driver.blue_light = lambda: counts[2]
    assert color.rgb() == expected


def test_mock_color_rgb_absent_or_failing_is_black(steami):
    board(steami)
    assert steami["Color"]().rgb() == (0, 0, 0)
    s = board(steami, V1AB)
    color = steami["Color"]()
    assert color.begin() is True

    def fail():
        raise OSError("bus")

    s.steami.apds9960().red_light = fail
    assert color.rgb() == (0, 0, 0)


def test_mock_light_color_and_gesture_share_one_driver(steami):
    s = board(steami, V1AB)
    light, color, gesture = steami["Light"](), steami["Color"](), steami["Gesture"]()
    assert light.begin() and color.begin() and gesture.begin()
    assert light._driver() is color._driver() is gesture._driver() is s.steami.apds9960()


def test_mock_light_and_color_do_not_turn_the_gesture_engine_on(steami):
    s = board(steami, V1AB)
    assert steami["Light"]().read() == 256
    assert steami["Color"]().read() == (128, 64, 32)
    assert enable_bits(s) & AEN
    assert not enable_bits(s) & GEN


def test_mock_gesture_begin_enables_its_engine_once_and_keeps_the_light_one(steami):
    s = board(steami, V1AB)
    steami["Light"]().read()
    gesture = steami["Gesture"]()
    s.bus.clear_write_log()
    assert gesture.begin() is True
    assert enable_bits(s) & GEN and enable_bits(s) & AEN
    written = enable_writes(s)
    assert written
    assert gesture.begin() is True
    assert gesture.read() == steami["Gesture"].NONE
    assert enable_writes(s) == written


def test_mock_light_after_gesture_keeps_the_gesture_engine(steami):
    s = board(steami, V1AB)
    assert steami["Gesture"]().begin() is True
    assert steami["Light"]().read() == 256
    assert enable_bits(s) & GEN and enable_bits(s) & AEN


def test_mock_gesture_constants_are_the_arduino_texts(steami):
    gesture_cls = steami["Gesture"]
    assert (
        gesture_cls.NONE,
        gesture_cls.UP,
        gesture_cls.DOWN,
        gesture_cls.LEFT,
        gesture_cls.RIGHT,
    ) == (
        "NONE",
        "UP",
        "DOWN",
        "LEFT",
        "RIGHT",
    )
    assert (gesture_cls.NEAR, gesture_cls.FAR) == ("NEAR", "FAR")
    for text in ("NONE", "LEFT", "RIGHT", "UP", "DOWN", "NEAR", "FAR"):
        assert gesture_cls.name(getattr(gesture_cls, text)) == text
    assert gesture_cls.name("sideways") == "NONE"


def test_mock_gesture_names_follow_the_driver_directions(steami):
    import apds9960.const as c

    s = board(steami, V1AB)
    gesture = steami["Gesture"]()
    driver = s.steami.apds9960()
    expected = {
        c.APDS9960_DIR_NONE: "NONE",
        c.APDS9960_DIR_LEFT: "LEFT",
        c.APDS9960_DIR_RIGHT: "RIGHT",
        c.APDS9960_DIR_UP: "UP",
        c.APDS9960_DIR_DOWN: "DOWN",
        c.APDS9960_DIR_NEAR: "NEAR",
        c.APDS9960_DIR_FAR: "FAR",
    }
    assert gesture.begin() is True
    for direction, text in expected.items():
        driver.gesture = lambda timeout_ms=None, direction=direction: direction
        assert gesture.read() == text


def test_mock_gesture_default_timeout_reads_once(steami, apds_time):
    s = board(steami, V1AB)
    gesture = steami["Gesture"]()
    driver = s.steami.apds9960()
    calls = []

    def noise(timeout_ms=None):
        calls.append(timeout_ms)
        apds_time[0] += 10
        return 0

    driver.gesture = noise
    driver.is_gesture_available = lambda: True
    assert gesture.read() == "NONE"
    assert len(calls) == 1


def test_mock_gesture_timeout_bounds_the_retries(steami, apds_time):
    s = board(steami, V1AB)
    gesture = steami["Gesture"]()
    driver = s.steami.apds9960()
    calls = []

    def noise(timeout_ms=None):
        calls.append(timeout_ms)
        apds_time[0] += 10
        return 0

    driver.gesture = noise
    driver.is_gesture_available = lambda: True
    assert gesture.read(50) == "NONE"
    assert len(calls) == 5  # 10, 20, 30, 40, 50 ms: the timeout is reached


def test_mock_gesture_retries_stop_when_the_chip_holds_no_more_data(steami, apds_time):
    s = board(steami, V1AB)
    gesture = steami["Gesture"]()
    driver = s.steami.apds9960()
    calls = []
    driver.gesture = lambda timeout_ms=None: calls.append(1) or 0
    driver.is_gesture_available = lambda: False
    assert gesture.read(1000) == "NONE"
    assert len(calls) == 1


def test_mock_gesture_retry_finds_the_gesture(steami, apds_time):
    s = board(steami, V1AB)
    gesture = steami["Gesture"]()
    driver = s.steami.apds9960()
    answers = [0, 0, 4]
    driver.gesture = lambda timeout_ms=None: answers.pop(0)
    driver.is_gesture_available = lambda: True
    assert gesture.read(1000) == "DOWN"


def test_mock_gesture_passes_the_time_left_to_the_driver(steami, apds_time):
    s = board(steami, V1AB)
    gesture = steami["Gesture"]()
    driver = s.steami.apds9960()
    limits = []

    def noise(timeout_ms=None):
        limits.append(timeout_ms)
        apds_time[0] += 30
        return 0

    driver.gesture = noise
    driver.is_gesture_available = lambda: True
    assert gesture.read(100) == "NONE"
    assert limits == [100, 70, 40, 10]  # each decode gets what is left of the timeout


@pytest.fixture
def apds_driver(steami):
    """A V1a/V1b APDS-9960 driver whose clock advances by the 30 ms FIFO pauses."""
    import apds9960.device

    s = board(steami, V1AB)
    driver = s.steami.apds9960()
    clock = [0]
    saved = (apds9960.device.sleep_ms, apds9960.device.ticks_ms, apds9960.device.ticks_diff)
    apds9960.device.sleep_ms = lambda ms: clock.__setitem__(0, clock[0] + ms)
    apds9960.device.ticks_ms = lambda: clock[0]
    apds9960.device.ticks_diff = lambda a, b: a - b
    yield driver, clock
    apds9960.device.sleep_ms, apds9960.device.ticks_ms, apds9960.device.ticks_diff = saved


def held_hand(driver):
    """A hand that stays over the sensor: the chip always holds data, the FIFO is empty."""
    batches = []
    driver.get_mode = lambda: 0b01000001
    driver.is_gesture_available = lambda: True
    driver._read_reg = lambda reg: batches.append(reg) or 0
    return batches


def test_mock_apds9960_gesture_stops_at_its_timeout_with_a_hand_held(apds_driver):
    driver, clock = apds_driver
    batches = held_hand(driver)
    assert driver.gesture(200) == 0
    # As Arduino readGesture(200): 7 batches 30 ms apart, then the final pause.
    assert len(batches) == 7
    assert clock[0] == 240


def test_mock_apds9960_gesture_zero_timeout_reads_one_batch(apds_driver):
    driver, _clock = apds_driver
    batches = held_hand(driver)
    assert driver.gesture(0) == 0
    assert len(batches) == 1


def fill_batch(driver, first, last):
    """Five datasets: `first` (u, d, l, r) then four times `last`."""
    data = driver.gesture_data_
    for i, (u, d, l, r) in enumerate([first] + [last] * 4):
        data.u_data[i], data.d_data[i], data.l_data[i], data.r_data[i] = u, d, l, r
    data.index = data.total_gestures = 5


@pytest.mark.parametrize(
    ("last", "expected"),
    [
        ((100, 100, 100, 100), "NEAR"),  # no change at all
        ((110, 100, 100, 100), "FAR"),  # up-down changed a little, left-right not
        ((110, 100, 110, 100), "FAR"),  # both changed a little
    ],
)
def test_mock_apds9960_near_far_decision_matches_arduino(apds_driver, last, expected):
    import apds9960.const as c

    driver, _clock = apds_driver
    driver.reset_gesture_parameters()
    driver.gesture_near_count_ = 9 if expected == "NEAR" else 10
    driver.gesture_far_count_ = 2 if expected == "NEAR" else 1
    fill_batch(driver, (100, 100, 100, 100), last)
    assert driver.process_gesture_data() is True
    assert driver.decode_gesture() is True
    motion = {c.APDS9960_DIR_NEAR: "NEAR", c.APDS9960_DIR_FAR: "FAR"}[driver.gesture_motion_]
    assert motion == expected


@pytest.mark.parametrize("cls", ["Light", "Color", "Gesture"])
def test_mock_apds_function_is_not_on_a_v1c(steami, cls):
    s = board(steami)
    function = steami[cls]()
    assert function.begin() is False
    assert function.status() == steami["const"].Status.NOT_ON_THIS_BOARD
    assert function.error() == "not on this board"
    assert function.chip() == ""
    fallback = {
        "Light": "read() will return 0.",
        "Color": "read() will return (0, 0, 0).",
        "Gesture": "read() will return NONE.",
    }[cls]
    noun = {"Light": "light", "Color": "colour", "Gesture": "gesture"}[cls]
    assert s.messages() == [
        "[STeaMi] {}: this STeaMi is a V1c, it has no {} sensor (APDS-9960 is on V1a/V1b "
        "only). {} (E20)".format(cls, noun, fallback)
    ]


def test_mock_apds_absence_values_on_a_v1c(steami):
    s = board(steami)
    color = steami["Color"]()
    assert steami["Light"]().read() == 0
    assert color.read() == (0, 0, 0)
    assert (color.red(), color.green(), color.blue()) == (0, 0, 0)
    assert steami["Gesture"]().read(100) == steami["Gesture"].NONE
    assert len(s.messages()) == 3
    assert s.bus.get_write_log() == []


@pytest.mark.parametrize("cls", ["Light", "Color", "Gesture"])
def test_mock_apds_function_absent_on_a_v1ab_gives_e10(steami, cls):
    s = board(steami, V1AB, missing=("APDS-9960",))
    function = steami[cls]()
    assert function.begin() is False
    assert function.error() == "no answer"
    assert s.messages()[0].startswith("[STeaMi] {}: the APDS-9960 ".format(cls))
    assert s.messages()[0].endswith("(E10)")


def test_mock_apds_failed_reads(steami):
    s = board(steami, V1AB)
    light, color, gesture = steami["Light"](), steami["Color"](), steami["Gesture"]()
    assert light.begin() and color.begin() and gesture.begin()
    del s.bus._devices[0x39]
    assert light.read() == 0
    assert color.read() == (0, 0, 0)
    assert gesture.read(100) == "NONE"


def test_mock_color_failing_channel_gives_all_zeros(steami):
    s = board(steami, V1AB)
    color = steami["Color"]()
    assert color.begin() is True

    def fail():
        raise OSError("bus")

    s.steami.apds9960().green_light = fail
    assert color.read() == (0, 0, 0)
    assert color.blue() == 0


# --------------------------------------------------
# Buttons
# --------------------------------------------------


class ButtonsRig:
    """A board, its fake button pins, a model of the MCP23009 and a clock that only moves when told.

    Pressing a button pin runs its IRQ handler, as the edge does on the board.
    ``taken`` names pins whose EXTI line is already used: their ``irq()``
    raises OSError, as the firmware does. The actions set with ``at()`` run
    in time order, each at its own time, while the code waits (``sleep_ms``)
    or reads the expander: ``read_us`` is the bus time of one register read
    (about 400 us at 100 kHz), 0 by default.
    """

    def __init__(self, steami, monkeypatch, release="V1c", taken=(), **kwargs):
        import steami.buttons as module

        self.pins = {}
        pins = self.pins

        class PinStub(FakePin):
            # Pin("A_BUTTON") is the same object at every call, as on the board.
            def __new__(cls, pin_id, *args, **kwargs):
                return pins.get(pin_id) or super().__new__(cls)

            def __init__(self, pin_id, mode=FakePin.IN, pull=None):
                if pin_id in pins:
                    self.init(mode, pull)
                    return
                super().__init__(pin_id, mode, pull)
                self._value = 1  # pulled up: released
                pins[pin_id] = self

            def irq(self, handler=None, trigger=3, *, hard=False):
                if self._id in taken:
                    raise OSError("IRQ resource already taken by Pin('INT_EXPANDER')")
                super().irq(handler, trigger, hard=hard)

        self.now = 1000
        self.later = []  # (time, action) run by advance()
        self.read_us = 0
        self._bus_us = 0
        monkeypatch.setattr(module, "Pin", PinStub)
        monkeypatch.setattr(module, "ticks_ms", lambda: self.now)
        monkeypatch.setattr(module, "sleep_ms", self.advance)
        self.board = board(steami, release, **kwargs)
        self.chip = None
        self.fail_reads = False
        if "MCP23009E" not in kwargs.get("missing", ()):
            self.chip = FakeMCP23009()
            self._attach(self.chip)
        self.buttons = steami["Buttons"]()

    def _attach(self, chip):
        bus = self.board.bus
        read, write = bus.readfrom_mem, bus.writeto_mem

        def readfrom_mem(addr, reg, nbytes, **kwargs):
            if addr != MCP_ADDR:
                return read(addr, reg, nbytes, **kwargs)
            self.board.reads.append((addr, reg))
            if self.fail_reads:
                raise OSError(5, "bus")
            self._bus_us += self.read_us
            if self._bus_us >= 1000:
                ms, self._bus_us = divmod(self._bus_us, 1000)
                self.advance(ms)  # the buttons may move meanwhile
            return chip.readfrom_mem(addr, reg, nbytes, **kwargs)

        def writeto_mem(addr, reg, buf, **kwargs):
            if addr != MCP_ADDR:
                return write(addr, reg, buf, **kwargs)
            self.board.reads.append((addr, "writeto_mem"))
            return chip.writeto_mem(addr, reg, buf, **kwargs)

        bus.readfrom_mem = readfrom_mem
        bus.writeto_mem = writeto_mem

    def advance(self, ms):
        end = self.now + ms
        while True:
            due = [i for i in self.later if i[0] <= end]
            if not due:
                break
            item = min(due, key=lambda i: i[0])  # the first one set, among equal times
            self.later.remove(item)
            self.now = max(self.now, item[0])
            item[1]()
        self.now = max(self.now, end)

    def at(self, delay, action):
        """Run action once the clock has moved delay ms from now."""
        self.later.append((self.now + delay, action))

    def at_time(self, t, action):
        self.later.append((t, action))

    def tap_at(self, t, name, ms):
        """A tap of ms on A, B or MENU from time t: each edge runs the IRQ."""
        self.at_time(t, lambda: self.press(name))
        self.at_time(t + ms, lambda: self.release(name))

    def dpad_tap_at(self, t, bit, ms):
        """A tap of ms on a D-pad button from time t."""
        self.at_time(t, lambda: self.chip.press(bit))
        self.at_time(t + ms, lambda: self.chip.release(bit))

    def bouncy_dpad_tap_at(self, t, bit, ms):
        """The same, with a 2 ms bounce at the press and at the release."""
        self.dpad_tap_at(t, bit, 1)
        self.dpad_tap_at(t + 2, bit, ms - 2)
        self.dpad_tap_at(t + ms + 1, bit, 1)

    def start_timeline(self):
        """Start the buttons, then read the expander with the bus time of the board."""
        assert self.buttons.begin() is True
        assert self.buttons.is_pressed("A") is False
        self.read_us = 400
        self.advance(50)
        return self.now

    def slow_loop(self, until, period):
        """The loop of the hardware check until time until: get_presses() and
        was_released() for the seven buttons, then a wait of period ms."""
        presses = [0] * 7
        releases = [0] * 7
        while self.now < until:
            self.advance(0)
            for k, name in enumerate(BUTTON_NAMES):
                presses[k] += self.buttons.get_presses(name)
                releases[k] += self.buttons.was_released(name)
            self.advance(period)
        return presses, releases

    def press(self, name):
        self.pins[name + "_BUTTON"].drive(0)

    def release(self, name):
        self.pins[name + "_BUTTON"].drive(1)

    def tap(self, name, ms):
        self.press(name)
        self.advance(ms)
        self.release(name)

    def dpad(self, port):
        """Set the MCP23009 input port (a bit at 0 is a pressed button)."""
        self.chip.pins = port
        self.chip._update()


BUTTON_NAMES = ("A", "B", "MENU", "UP", "DOWN", "LEFT", "RIGHT")


@pytest.fixture
def rig(steami, monkeypatch):
    return ButtonsRig(steami, monkeypatch)


def test_mock_buttons_creating_touches_no_hardware(rig):
    assert rig.pins == {}
    assert rig.board.reads == []
    assert rig.buttons.status() == "not started"


def test_mock_buttons_begin_sets_the_pins_up_with_pull_ups(rig):
    assert rig.buttons.begin() is True
    assert sorted(rig.pins) == ["A_BUTTON", "B_BUTTON", "MENU_BUTTON"]
    assert all(pin._pull == FakePin.PULL_UP for pin in rig.pins.values())
    assert all(pin._mode == FakePin.IN for pin in rig.pins.values())
    # The four D-pad bits of the MCP23009E are inputs with a pull-up.
    assert rig.chip.regs[GPPU] == 0xF0  # bits 4 to 7
    assert rig.chip.regs[IODIR] & 0xF0 == 0xF0


def test_mock_buttons_press_gives_one_was_pressed(rig):
    assert rig.buttons.is_pressed("A") is False
    rig.press("A")
    rig.advance(30)
    assert rig.buttons.was_pressed("A") is True
    assert rig.buttons.was_pressed("A") is False  # consumed
    assert rig.buttons.is_pressed("A") is True
    assert rig.buttons.was_released("A") is False
    rig.release("A")
    rig.advance(30)
    assert rig.buttons.is_pressed("A") is False
    assert rig.buttons.was_released("A") is True
    assert rig.buttons.was_released("A") is False


def test_mock_buttons_bounces_give_one_press(rig):
    rig.buttons.begin()
    rig.buttons.is_pressed("B")
    rig.press("B")
    assert rig.buttons.was_pressed("B") is True  # taken at once
    for level_low in (False, True, False, True):  # bounces within 20 ms
        rig.advance(4)
        (rig.press if level_low else rig.release)("B")
        assert rig.buttons.is_pressed("B") is True
    assert rig.buttons.was_pressed("B") is False
    assert rig.buttons.was_released("B") is False


def test_mock_buttons_a_short_pulse_is_held_until_20_ms_have_passed(rig):
    rig.buttons.begin()
    rig.buttons.is_pressed("MENU")
    rig.press("MENU")
    assert rig.buttons.is_pressed("MENU") is True
    rig.advance(5)
    rig.release("MENU")
    assert rig.buttons.is_pressed("MENU") is True  # the release is locked out
    rig.advance(14)
    assert rig.buttons.is_pressed("MENU") is True
    rig.advance(1)
    assert rig.buttons.is_pressed("MENU") is False
    assert rig.buttons.was_pressed("MENU") is True
    assert rig.buttons.was_released("MENU") is True


def test_mock_buttons_held_at_start_is_not_a_press(rig):
    rig.buttons.begin()
    rig.press("A")  # held before the first read
    assert rig.buttons.is_pressed("A") is True
    assert rig.buttons.was_pressed("A") is False


def test_mock_buttons_unknown_name_raises(rig):
    for method in (rig.buttons.is_pressed, rig.buttons.was_pressed, rig.buttons.was_released):
        for name in ("X", "a", "", None):
            with pytest.raises(ValueError):
                method(name)


@pytest.mark.parametrize(("name", "bit"), [("UP", 7), ("DOWN", 5), ("LEFT", 6), ("RIGHT", 4)])
def test_mock_buttons_dpad_bits(rig, name, bit):
    rig.buttons.begin()
    rig.dpad(0xFF)
    assert rig.buttons.is_pressed(name) is False
    rig.advance(30)
    rig.dpad(0xFF & ~(1 << bit))
    pressed = [n for n in ("UP", "DOWN", "LEFT", "RIGHT") if rig.buttons.is_pressed(n)]
    assert pressed == [name]
    assert rig.buttons.was_pressed(name) is True


def test_mock_buttons_without_the_expander_the_dpad_stays_released(steami, monkeypatch):
    rig = ButtonsRig(steami, monkeypatch, missing=("MCP23009E",))
    assert rig.buttons.begin() is False
    assert rig.buttons.error() == "no answer"
    assert rig.board.messages()[0] == (
        "[STeaMi] Buttons: the MCP23009E D-PAD expander (I2C 0x20) did not answer. "
        "The A, B and MENU buttons still work. (E10)"
    )
    for name in ("UP", "DOWN", "LEFT", "RIGHT"):
        assert rig.buttons.is_pressed(name) is False
    rig.press("A")
    rig.advance(30)
    assert rig.buttons.is_pressed("A") is True
    assert rig.buttons.was_pressed("A") is True
    rig.at(5, lambda: rig.press("MENU"))  # during the wait
    assert rig.buttons.wait_for_press(20) == "MENU"


def test_mock_buttons_work_without_begin_and_dpad_failures_read_released(rig):
    assert rig.buttons.is_pressed("A") is False  # calls begin() itself
    assert rig.buttons.is_available() is True

    rig.fail_reads = True
    rig.press("B")
    assert rig.buttons.is_pressed("B") is True
    assert rig.buttons.is_pressed("UP") is False


def test_mock_buttons_wait_for_press_returns_the_name(rig):
    rig.buttons.begin()
    rig.press("A")  # held at start: not a press
    rig.buttons.is_pressed("A")
    rig.at(100, lambda: rig.dpad(0xFF & ~(1 << 5)))
    assert rig.buttons.wait_for_press() == "DOWN"
    assert rig.buttons.was_pressed("DOWN") is False  # consumed by the wait


def test_mock_buttons_wait_for_press_drops_presses_latched_before(rig):
    rig.buttons.begin()
    rig.buttons.is_pressed("A")
    rig.press("A")
    rig.advance(30)
    assert rig.buttons.is_pressed("A") is True  # latched a press of A
    assert rig.buttons.wait_for_press(100) is None
    assert rig.buttons.was_pressed("A") is False


def test_mock_buttons_wait_for_press_times_out(rig):
    start = rig.now
    assert rig.buttons.wait_for_press(100) is None
    assert 100 <= rig.now - start < 110


def test_mock_buttons_a_change_after_the_clock_jumped_is_taken(rig, monkeypatch):
    # MicroPython ticks wrap: a stamp older than 2**29 ms must not lock the button.
    import steami.buttons as module

    def ticks_diff(a, b):  # MicroPython semantics: signed, modulo 2**30
        return ((a - b + 2**29) & (2**30 - 1)) - 2**29

    monkeypatch.setattr(module, "ticks_diff", ticks_diff)
    rig.buttons.begin()
    rig.buttons.is_pressed("A")
    rig.press("A")
    assert rig.buttons.was_pressed("A") is True
    rig.advance(30)
    assert rig.buttons.is_pressed("A") is True  # the stamp is forgotten here
    rig.advance(2**29 + 1000)
    rig.release("A")
    assert rig.buttons.is_pressed("A") is False
    assert rig.buttons.was_released("A") is True


# Buttons: taps made between two calls (issue #497, Arduino #251)


def test_mock_buttons_begin_attaches_hard_irqs_on_both_edges_of_a_b_menu(rig):
    assert rig.buttons.begin() is True
    for pin in rig.pins.values():
        handler, trigger, hard = pin._irq
        assert callable(handler)
        assert trigger == FakePin.IRQ_FALLING | FakePin.IRQ_RISING
        assert hard is True
    # MENU (PA0) and INT_EXPANDER (PB0) share EXTI line 0: the line goes to MENU.
    assert "INT_EXPANDER" not in rig.pins


@pytest.mark.parametrize("name", ["A", "B", "MENU"])
def test_mock_buttons_mcu_tap_between_two_calls_is_caught(rig, name):
    assert rig.buttons.was_pressed(name) is False
    rig.advance(150)
    rig.tap(name, 100)  # a 100 ms tap between two calls 300 ms apart
    rig.advance(50)
    assert rig.buttons.is_pressed(name) is False
    assert rig.buttons.was_pressed(name) is True
    assert rig.buttons.was_released(name) is True
    assert rig.buttons.was_pressed(name) is False
    assert rig.buttons.was_released(name) is False


def test_mock_buttons_mcu_bounces_between_two_calls_give_one_press(rig):
    # Each edge of a bounce runs the IRQ: the lock-out keeps one press and one release.
    assert rig.buttons.is_pressed("A") is False
    rig.advance(50)
    for level in (0, 1, 0, 1, 0):
        rig.pins["A_BUTTON"].drive(level)
        rig.advance(1)
    rig.advance(100)
    for level in (1, 0, 1, 0, 1):
        rig.pins["A_BUTTON"].drive(level)
        rig.advance(2)
    rig.advance(200)
    presses = releases = 0
    for _ in range(5):
        presses += rig.buttons.was_pressed("A")
        releases += rig.buttons.was_released("A")
        rig.advance(30)
    assert (presses, releases) == (1, 1)
    assert rig.buttons.is_pressed("A") is False


def test_mock_buttons_mcu_bounce_after_a_release_is_not_a_press(rig):
    assert rig.buttons.is_pressed("B") is False
    rig.advance(50)
    rig.press("B")
    rig.advance(50)
    assert rig.buttons.was_pressed("B") is True
    rig.advance(100)
    rig.release("B")
    rig.advance(2)
    rig.tap("B", 1)  # a bounce 2 ms after the release the IRQ took
    rig.advance(100)
    assert rig.buttons.was_released("B") is True
    assert rig.buttons.was_pressed("B") is False
    assert rig.buttons.is_pressed("B") is False


def test_mock_buttons_two_mcu_taps_between_two_calls_give_one_press(rig):
    # At most one press per button between two calls: a flag, not a counter.
    assert rig.buttons.is_pressed("MENU") is False
    rig.advance(50)
    for _ in range(2):
        rig.tap("MENU", 60)
        rig.advance(60)
    assert rig.buttons.was_pressed("MENU") is True
    assert rig.buttons.was_pressed("MENU") is False
    assert rig.buttons.was_released("MENU") is True
    assert rig.buttons.was_released("MENU") is False


def test_mock_buttons_mcu_release_then_tap_between_two_calls(rig):
    # Held at one call, released and tapped again before the next one: both are reported.
    assert rig.buttons.is_pressed("A") is False
    rig.advance(50)
    rig.press("A")
    rig.advance(50)
    assert rig.buttons.was_pressed("A") is True
    rig.release("A")
    rig.advance(80)
    rig.tap("A", 80)
    rig.advance(80)
    assert rig.buttons.is_pressed("A") is False
    assert rig.buttons.was_released("A") is True
    assert rig.buttons.was_pressed("A") is True


def test_mock_buttons_mcu_tap_shorter_than_the_lock_out(rig):
    # The IRQ takes the press, ignores the release; the next call reads the pin released.
    assert rig.buttons.is_pressed("A") is False
    rig.advance(50)
    rig.tap("A", 10)
    rig.advance(200)
    assert rig.buttons.is_pressed("A") is False
    assert rig.buttons.was_pressed("A") is True
    assert rig.buttons.was_released("A") is True


def test_mock_buttons_mcu_irq_before_the_first_call_is_ignored(rig):
    rig.buttons.begin()
    rig.tap("B", 50)  # before the first sample: not a press
    rig.advance(50)
    assert rig.buttons.was_pressed("B") is False
    assert rig.buttons.was_released("B") is False


def test_mock_buttons_a_taken_exti_line_leaves_the_button_sampled(steami, monkeypatch):
    # MCP23009E(interrupt_pin=Pin("INT_EXPANDER")) took EXTI line 0 before.
    rig = ButtonsRig(steami, monkeypatch, taken=("MENU_BUTTON",))
    assert rig.buttons.begin() is True
    assert rig.pins["MENU_BUTTON"]._irq is None
    assert rig.pins["A_BUTTON"]._irq is not None
    assert rig.buttons.is_pressed("MENU") is False
    rig.press("MENU")
    assert rig.buttons.is_pressed("MENU") is True
    assert rig.buttons.was_pressed("MENU") is True


@pytest.mark.parametrize(
    ("name", "bit"), [("UP", UP), ("DOWN", DOWN), ("LEFT", LEFT), ("RIGHT", RIGHT)]
)
def test_mock_buttons_dpad_tap_between_two_calls_is_caught(rig, name, bit):
    # The expander latch keeps the tap: the next call finds the press, reads
    # the expander again 20 ms later and finds the release, as for A.
    assert rig.buttons.was_pressed(name) is False
    rig.advance(150)
    rig.chip.press(bit)
    rig.advance(100)
    rig.chip.release(bit)
    rig.advance(50)
    assert rig.buttons.was_pressed(name) is True
    assert rig.buttons.is_pressed(name) is False
    assert rig.buttons.was_released(name) is True
    rig.advance(300)
    assert rig.buttons.is_pressed(name) is False
    assert rig.buttons.was_released(name) is False
    assert rig.buttons.was_pressed(name) is False


def test_mock_buttons_dpad_read_during_a_release_bounce_gives_no_false_press(rig):
    # A call reads the D-pad in the middle of a release bounce, and the tail
    # of the bounce comes just after that read: the expander latches it, the
    # read made 20 ms later finds it and takes it for a bounce, not for a
    # release then a press.
    assert rig.buttons.is_pressed("DOWN") is False
    rig.advance(50)
    rig.chip.press(DOWN)
    rig.advance(30)
    presses = rig.buttons.was_pressed("DOWN")
    rig.advance(100)
    rig.chip.release(DOWN)
    tail = []

    def bounce(reg):
        if reg == GPIO and not tail:
            tail.append(1)  # just after the read that found the release
            rig.chip.press(DOWN)
            rig.chip.release(DOWN)

    rig.chip.on_read = bounce
    presses += rig.buttons.was_pressed("DOWN")  # read in the bounce
    rig.chip.on_read = None
    assert tail
    releases = rig.buttons.was_released("DOWN")
    rig.advance(30)
    for _ in range(4):
        presses += rig.buttons.was_pressed("DOWN")
        releases += rig.buttons.was_released("DOWN")
        rig.advance(30)
    assert (presses, releases) == (1, 1)
    assert rig.buttons.is_pressed("DOWN") is False


def test_mock_buttons_dpad_bus_error_gives_no_false_press(rig):
    # A failed read must not read as 0, every active-low D-pad button pressed.
    assert rig.buttons.is_pressed("UP") is False
    rig.advance(50)
    rig.fail_reads = True
    presses = 0
    for _ in range(5):
        for name in ("UP", "DOWN", "LEFT", "RIGHT"):
            presses += rig.buttons.was_pressed(name)
            presses += rig.buttons.is_pressed(name)
        rig.advance(30)
    assert presses == 0
    rig.fail_reads = False
    rig.chip.press(LEFT)
    rig.advance(30)
    assert rig.buttons.was_pressed("LEFT") is True


def test_mock_buttons_dpad_registration_bus_error_is_retried(rig):
    # A bus error while begin() sets the D-pad up leaves it unregistered in
    # the driver: the next calls set it up again once the bus answers, and
    # read its level then (held: a press). Same as arduino-steami-lib (#330).
    rig.chip.fail_read_regs = 1 << INTCON  # every registration fails
    assert rig.buttons.begin() is True
    assert rig.buttons.is_pressed("UP") is False
    rig.advance(50)
    rig.chip.press(UP)  # held while the bus fails
    rig.advance(30)
    assert rig.buttons.was_pressed("UP") is False
    rig.chip.fail_read_regs = 0
    rig.advance(30)
    assert rig.buttons.was_pressed("UP") is True  # level read at the registration
    assert rig.buttons.is_pressed("UP") is True
    rig.chip.release(UP)
    rig.buttons.is_pressed("UP")
    rig.advance(30)
    assert rig.buttons.was_released("UP") is True
    rig.chip.press(LEFT)  # a tap between two calls, through the latch
    rig.advance(50)
    rig.chip.release(LEFT)
    rig.advance(50)
    assert rig.buttons.was_pressed("LEFT") is True


def _fail_one_registration(rig, k):
    # The GPINTEN read of the k-th registration of the D-pad fails, once.
    intcon_writes = []

    def on_write(reg, value):
        if reg == INTCON:
            intcon_writes.append(value)
            rig.chip.fail_read_regs = 1 << GPINTEN if len(intcon_writes) == k else 0

    rig.chip.on_write = on_write
    return intcon_writes


def test_mock_buttons_dpad_one_failed_registration_is_retried(rig):
    # The registration of LEFT (the third one) fails: the other directions
    # stay registered and LEFT is registered again at the next call.
    intcon_writes = _fail_one_registration(rig, 3)
    assert rig.buttons.begin() is True
    # RIGHT, DOWN, LEFT fails, then UP is still tried (as watchChanges() in
    # arduino-steami-lib)
    assert len(intcon_writes) == 4
    rig.chip.fail_read_regs = 0
    rig.chip.on_write = None
    assert rig.buttons.is_pressed("LEFT") is False
    assert rig.board.steami.mcp23009e().watched() == 0xF0
    rig.advance(50)
    for name, bit in (("UP", UP), ("DOWN", DOWN), ("LEFT", LEFT), ("RIGHT", RIGHT)):
        rig.chip.press(bit)
        rig.advance(30)
        assert rig.buttons.was_pressed(name) is True
        rig.chip.release(bit)
        rig.buttons.is_pressed(name)
        rig.advance(30)
        assert rig.buttons.was_released(name) is True


def test_mock_buttons_dpad_held_through_a_failed_registration_is_held(rig):
    # DOWN is registered before the registration of LEFT fails: its level,
    # read at the next setup, is held (not a press, at start), and its
    # release is reported.
    rig.chip.press(DOWN)
    _fail_one_registration(rig, 3)
    assert rig.buttons.begin() is True
    rig.chip.fail_read_regs = 0
    rig.chip.on_write = None
    assert rig.buttons.is_pressed("DOWN") is True
    assert rig.buttons.was_pressed("DOWN") is False
    rig.advance(50)
    rig.chip.release(DOWN)
    rig.advance(30)
    assert rig.buttons.was_released("DOWN") is True
    assert rig.buttons.is_pressed("DOWN") is False


def test_mock_buttons_dpad_held_at_start_is_not_a_press(rig):
    rig.chip.press(UP)
    assert rig.buttons.begin() is True
    assert rig.buttons.was_pressed("UP") is False
    assert rig.buttons.is_pressed("UP") is True
    rig.advance(50)
    assert rig.buttons.was_pressed("UP") is False
    rig.chip.release(UP)
    rig.buttons.is_pressed("UP")
    rig.advance(30)
    assert rig.buttons.was_released("UP") is True
    assert rig.buttons.was_pressed("UP") is False


def test_mock_buttons_wait_for_press_drops_taps_made_before_the_call(rig):
    # Taps latched by an IRQ or by the expander before the call are dropped.
    assert rig.buttons.is_pressed("A") is False
    rig.advance(50)
    rig.tap("A", 60)
    rig.advance(60)
    rig.chip.press(LEFT)
    rig.advance(60)
    rig.chip.release(LEFT)
    rig.advance(60)
    assert rig.buttons.wait_for_press(100) is None


def test_mock_buttons_wait_for_press_returns_a_dpad_press_made_during_the_wait(rig):
    assert rig.buttons.is_pressed("RIGHT") is False
    rig.advance(50)
    rig.at(20, lambda: rig.chip.press(RIGHT))
    start = rig.now
    assert rig.buttons.wait_for_press(500) == "RIGHT"
    assert rig.now - start < 500


def test_mock_buttons_wait_for_press_returns_an_mcu_tap_made_during_the_wait(rig):
    assert rig.buttons.is_pressed("B") is False
    rig.advance(50)
    rig.at(20, lambda: rig.tap("B", 1))  # shorter than one turn of the wait
    assert rig.buttons.wait_for_press(500) == "B"


def test_mock_buttons_deliver_the_pad_callbacks_of_the_program(rig, steami):
    # The calls read the expander through interrupt_event(): the pad callbacks still run.
    rig.chip.release(0)
    assert rig.buttons.begin() is True
    assert rig.buttons.is_pressed("A") is False
    expander = rig.board.steami.mcp23009e()
    falls = []
    mcp = pytest.importorskip("mcp23009e.const")
    expander.setup(0, mcp.MCP23009_DIR_INPUT, mcp.MCP23009_PULLUP)
    expander.interrupt_on_falling(0, lambda: falls.append(1))
    rig.chip.press(0)
    rig.advance(30)
    assert rig.buttons.is_pressed("A") is False
    assert falls == [1]
    assert rig.buttons.was_pressed("UP") is False
    expander.disable_interrupt(0)


def test_mock_buttons_dpad_survives_the_pad_callbacks_of_the_program(rig, steami):
    # A program that registers its own callback on a D-pad bit, or disables
    # its interrupt, does not stop the D-pad of Buttons: both keep working.
    assert rig.buttons.is_pressed("UP") is False
    expander = rig.board.steami.mcp23009e()
    levels = []
    expander.interrupt_on_change(UP, levels.append)
    expander.disable_interrupt(DOWN)
    rig.advance(50)
    rig.chip.press(UP)
    rig.advance(60)
    rig.chip.release(UP)
    rig.advance(60)
    assert rig.buttons.was_pressed("UP") is True
    rig.chip.press(DOWN)
    rig.advance(60)
    rig.chip.release(DOWN)
    rig.advance(60)
    assert rig.buttons.was_pressed("DOWN") is True
    assert levels == [0, 1]  # the press, then the release
    rig.advance(30)
    assert rig.buttons.is_pressed("UP") is False
    assert rig.buttons.was_released("UP") is True
    assert rig.buttons.was_released("DOWN") is True
    expander.disable_interrupt(UP)
    assert expander.watched() & (1 << UP)


def test_mock_buttons_dpad_follows_again_after_a_reset_of_the_expander(rig, steami):
    # A reset of the expander by the program removes the watch of Buttons:
    # the next call sets the D-pad up again.
    assert rig.buttons.is_pressed("LEFT") is False
    expander = rig.board.steami.mcp23009e()
    expander.reset()
    assert expander.watched() == 0
    assert rig.buttons.is_pressed("LEFT") is False
    assert expander.watched() == 0xF0
    rig.advance(50)
    rig.chip.press(LEFT)
    rig.advance(60)
    rig.chip.release(LEFT)
    rig.advance(60)
    assert rig.buttons.was_pressed("LEFT") is True


def _fail_get_gpio_once(expander, monkeypatch):
    # The next get_gpio() of the expander raises a bus error, the later ones work.
    get_gpio = expander.get_gpio
    failed = []

    def get_gpio_failing_once():
        if not failed:
            failed.append(True)
            raise OSError(5, "bus")
        return get_gpio()

    monkeypatch.setattr(expander, "get_gpio", get_gpio_failing_once)
    return failed


def test_mock_buttons_dpad_level_read_error_after_a_reset_keeps_a_held_button(rig, monkeypatch):
    # UP is held. After a reset() of the expander, the next call sets the
    # D-pad up again, but the read of the level that follows fails once. The
    # watch took UP pressed as its last known level and gives no event for
    # it: UP is never taken as released meanwhile. Same as arduino-steami-lib.
    rig.chip.press(UP)
    assert rig.buttons.is_pressed("UP") is True
    expander = rig.board.steami.mcp23009e()
    expander.reset()
    failed = _fail_get_gpio_once(expander, monkeypatch)
    held = []
    for _ in range(5):
        rig.advance(30)
        held.append(rig.buttons.is_pressed("UP"))
    assert failed == [True]
    assert held == [True] * 5
    assert rig.buttons.was_released("UP") is False
    assert rig.buttons.was_pressed("UP") is False
    rig.chip.release(UP)
    rig.advance(30)
    rig.buttons.is_pressed("UP")
    rig.advance(30)
    assert rig.buttons.is_pressed("UP") is False
    assert rig.buttons.was_released("UP") is True


def test_mock_buttons_dpad_level_read_error_after_a_reset_is_retried(rig, monkeypatch):
    # UP is held, then released while the expander is reset. The call that
    # sets the D-pad up again fails to read the level: the watch took UP
    # released as its last known level and gives no event for it. Only the
    # read of the level at the next call finds the release. Same as
    # arduino-steami-lib.
    rig.chip.press(UP)
    assert rig.buttons.is_pressed("UP") is True
    expander = rig.board.steami.mcp23009e()
    expander.reset()
    rig.chip.release(UP)
    failed = _fail_get_gpio_once(expander, monkeypatch)
    held = []
    for _ in range(4):
        rig.advance(30)
        held.append(rig.buttons.is_pressed("UP"))
    assert failed == [True]
    assert held == [True, False, False, False]
    assert rig.buttons.was_released("UP") is True
    assert rig.buttons.was_pressed("UP") is False


def test_mock_buttons_dpad_tap_before_the_retried_level_read_is_counted(rig, monkeypatch):
    # After a reset() of the expander, the read of the level fails once.
    # DOWN is tapped before the next call, which reads the level again: the
    # latch is read first (reading GPIO clears it), and the tap is counted.
    # Same as arduino-steami-lib.
    assert rig.buttons.is_pressed("DOWN") is False
    expander = rig.board.steami.mcp23009e()
    expander.reset()
    failed = _fail_get_gpio_once(expander, monkeypatch)
    rig.advance(30)
    assert rig.buttons.is_pressed("DOWN") is False
    assert failed == [True]
    rig.advance(30)
    rig.chip.press(DOWN)
    rig.advance(60)
    rig.chip.release(DOWN)
    rig.advance(60)
    assert rig.buttons.get_presses("DOWN") == 1
    assert rig.buttons.was_pressed("DOWN") is True
    assert rig.buttons.was_released("DOWN") is True
    assert rig.buttons.is_pressed("DOWN") is False


def _tap_after_the_last_gpinten_write(rig, bit, k):
    # A tap of bit between the k-th GPINTEN write and the next read, once.
    gpinten_writes = []

    def on_write(reg, value):
        if reg == GPINTEN:
            gpinten_writes.append(value)
            if len(gpinten_writes) == k:
                rig.chip.press(bit)
                rig.chip.release(bit)

    rig.chip.on_write = on_write
    return gpinten_writes


def test_mock_buttons_dpad_tap_between_the_setup_and_the_level_read_is_counted(rig):
    # After a reset() of the expander, the next call sets the D-pad up again.
    # DOWN is tapped just after the last GPINTEN write, before the level is
    # read: the latch is read first (reading GPIO clears it), and the tap is
    # counted. Same as watchDpad() in arduino-steami-lib (#423).
    assert rig.buttons.is_pressed("DOWN") is False
    rig.advance(50)
    expander = rig.board.steami.mcp23009e()
    expander.reset()
    gpinten_writes = _tap_after_the_last_gpinten_write(rig, DOWN, 4)
    rig.buttons.is_pressed("DOWN")
    rig.chip.on_write = None
    assert len(gpinten_writes) == 4
    assert expander.watched() == 0xF0
    assert rig.buttons.get_presses("DOWN") == 1
    assert rig.buttons.was_pressed("DOWN") is True
    rig.advance(30)
    assert rig.buttons.is_pressed("DOWN") is False
    assert rig.buttons.was_released("DOWN") is True


def test_mock_buttons_dpad_tap_during_the_first_setup_reads_the_latch_first(rig):
    # The same at begin(): the latch is read before the level, so the tap
    # made after the last GPINTEN write reaches the watch (begin() does not
    # count it: a tap before the first call is not a press) and leaves no
    # interrupt pending.
    expander = rig.board.steami.mcp23009e()
    levels = []
    watch = expander.watch_changes

    def watch_changes(mask, callback):
        def spy(gpx, level):
            levels.append((gpx, level))
            callback(gpx, level)

        watch(mask, spy)

    expander.watch_changes = watch_changes
    _tap_after_the_last_gpinten_write(rig, LEFT, 4)
    assert rig.buttons.begin() is True
    rig.chip.on_write = None
    assert levels == [(LEFT, 0), (LEFT, 1)]  # the press, then the release
    assert rig.buttons.is_pressed("LEFT") is False
    assert rig.buttons.was_pressed("LEFT") is False


def test_mock_buttons_dpad_registration_error_keeps_the_other_directions_watched(rig):
    # The registration of LEFT fails while a call sets the D-pad up again
    # after a reset(): UP, DOWN and RIGHT stay watched, their level read,
    # and the next call registers LEFT only. A tap on UP between the two
    # calls is counted. Same as watchDpad() in arduino-steami-lib
    # (mask & ~done).
    assert rig.buttons.is_pressed("UP") is False
    rig.advance(50)
    expander = rig.board.steami.mcp23009e()
    expander.reset()
    intcon_writes = _fail_one_registration(rig, 3)
    assert rig.buttons.is_pressed("UP") is False
    assert len(intcon_writes) == 4
    rig.chip.fail_read_regs = 0
    assert expander.watched() == 0xF0 & ~(1 << LEFT)
    rig.advance(50)
    rig.chip.press(UP)
    rig.advance(60)
    rig.chip.release(UP)
    rig.advance(60)
    assert rig.buttons.was_pressed("UP") is True
    assert len(intcon_writes) == 5  # LEFT only
    assert expander.watched() == 0xF0
    rig.chip.on_write = None
    rig.advance(30)
    rig.chip.press(LEFT)
    rig.advance(30)
    assert rig.buttons.was_pressed("LEFT") is True


def test_mock_buttons_dpad_registration_error_at_begin_keeps_the_other_directions(rig):
    # The same at begin(): LEFT fails, UP, DOWN and RIGHT stay watched and the
    # first call registers LEFT only.
    intcon_writes = _fail_one_registration(rig, 3)
    assert rig.buttons.begin() is True
    assert len(intcon_writes) == 4
    rig.chip.fail_read_regs = 0
    expander = rig.board.steami.mcp23009e()
    assert expander.watched() == 0xF0 & ~(1 << LEFT)
    assert rig.buttons.is_pressed("LEFT") is False
    assert len(intcon_writes) == 5
    assert expander.watched() == 0xF0


def test_mock_buttons_dpad_level_read_error_at_begin_is_retried(rig, monkeypatch):
    # The same at begin(): UP held at start, the read of its level fails
    # once. The first call reads it again: held at start, not a press.
    rig.chip.press(UP)
    expander = rig.board.steami.mcp23009e()
    failed = _fail_get_gpio_once(expander, monkeypatch)
    assert rig.buttons.begin() is True
    assert failed == [True]
    assert rig.buttons.is_pressed("UP") is True
    assert rig.buttons.was_pressed("UP") is False
    rig.advance(500)
    assert rig.buttons.is_pressed("UP") is True
    rig.chip.release(UP)
    rig.advance(30)
    rig.buttons.is_pressed("UP")
    rig.advance(30)
    assert rig.buttons.is_pressed("UP") is False
    assert rig.buttons.was_released("UP") is True


def test_mock_buttons_dpad_follows_again_after_calls_during_a_power_off(rig, steami):
    # The loop keeps calling Buttons while the expander is held in reset by
    # power_off(): the call after power_on() still sets the D-pad up again
    # (pull-ups and interrupts back on the chip). Same as arduino-steami-lib.
    assert rig.buttons.begin() is True
    expander = rig.board.steami.mcp23009e()
    expander.power_off()
    rig.chip.held = True
    assert rig.buttons.is_pressed("LEFT") is False
    assert rig.buttons.was_pressed("LEFT") is False
    assert expander.watched() == 0
    expander.power_on()
    rig.chip.power_on_reset()  # no pull-up, no interrupt
    assert rig.buttons.is_pressed("LEFT") is False
    assert expander.watched() == 0xF0
    assert rig.chip.regs[GPPU] & 0xF0 == 0xF0
    assert rig.chip.regs[GPINTEN] & 0xF0 == 0xF0
    rig.advance(50)
    rig.chip.press(LEFT)
    rig.chip.release(LEFT)  # a tap between two calls: in the latch
    assert rig.buttons.was_pressed("LEFT") is True


def test_mock_buttons_dpad_taps_all_counted_beside_a_program_callback_and_a_reset(rig):
    # The quick taps of a slow loop (#341) are all counted while the program
    # has its own callback on UP, and after it resets the expander halfway
    # and registers that callback again.
    t0 = rig.start_timeline()
    expander = rig.board.steami.mcp23009e()
    levels = []
    expander.interrupt_on_change(UP, levels.append)
    for k in range(10):
        rig.dpad_tap_at(t0 + 100 + k * 450 + 40 * (k % 3), UP, 80)
    first = rig.slow_loop(t0 + 2000, 300)  # ends between the 5th and the 6th tap
    assert rig.buttons.is_pressed("UP") is False  # the 5th one read
    expander.reset()
    expander.interrupt_on_change(UP, levels.append)
    second = rig.slow_loop(t0 + 100 + 10 * 450 + 1500, 300)
    counts = tuple([a + b for a, b in zip(x, y)] for x, y in zip(first, second))
    assert_only_on(counts, 3, 10)
    assert levels == [0, 1] * 10
    assert expander.watched() == 0xF0


def test_mock_buttons_dpad_taps_all_counted_beside_a_program_callback_that_raises(
    rig, monkeypatch
):
    # #502 meets #512: the program callback on UP raises at every edge, and
    # Buttons still counts every quick tap, before and after a reset().
    import sys

    printed = []
    monkeypatch.setattr(sys, "print_exception", printed.append, raising=False)
    t0 = rig.start_timeline()
    expander = rig.board.steami.mcp23009e()

    def bad(_level):
        raise ValueError("bug in the program")

    expander.interrupt_on_change(UP, bad)
    for k in range(10):
        rig.dpad_tap_at(t0 + 100 + k * 450 + 40 * (k % 3), UP, 80)
    first = rig.slow_loop(t0 + 2000, 300)  # ends between the 5th and the 6th tap
    assert rig.buttons.is_pressed("UP") is False  # the 5th one read
    expander.reset()
    expander.interrupt_on_change(UP, bad)
    second = rig.slow_loop(t0 + 100 + 10 * 450 + 1500, 300)
    counts = tuple([a + b for a, b in zip(x, y)] for x, y in zip(first, second))
    assert_only_on(counts, 3, 10)
    assert len(printed) >= 10
    assert rig.buttons.status() == "ok"


def test_mock_buttons_dpad_set_up_again_beside_a_pad_callback_that_raises(rig, monkeypatch):
    # After a reset() of the expander, the call that sets the D-pad up again
    # meets a pending pad event whose callback raises: the error is printed,
    # the D-pad is followed again and the call goes on.
    import sys

    printed = []
    monkeypatch.setattr(sys, "print_exception", printed.append, raising=False)
    rig.chip.release(0)
    assert rig.buttons.is_pressed("UP") is False
    expander = rig.board.steami.mcp23009e()
    expander.reset()
    mcp = pytest.importorskip("mcp23009e.const")
    expander.setup(0, mcp.MCP23009_DIR_INPUT, mcp.MCP23009_PULLUP)

    def callback():
        raise ValueError("bug in the program")

    expander.interrupt_on_falling(0, callback)
    rig.chip.press(0)  # pending until Buttons reads the expander
    assert rig.buttons.is_pressed("RIGHT") is False
    assert expander.watched() == 0xF0
    assert [type(e) for e in printed] == [ValueError]
    rig.advance(50)
    rig.chip.press(RIGHT)
    rig.chip.release(RIGHT)
    rig.advance(30)
    assert rig.buttons.was_pressed("RIGHT") is True
    assert rig.buttons.status() == "ok"
    expander.disable_interrupt(0)


@pytest.mark.parametrize("error", [ValueError, TypeError, OSError])
def test_mock_buttons_a_pad_callback_that_raises_does_not_stop_buttons(rig, monkeypatch, error):
    # As in Arduino, a pad callback of the program cannot abort Buttons: the
    # call returns, the D-pad keeps its state and the exception is printed.
    import sys

    printed = []
    monkeypatch.setattr(sys, "print_exception", printed.append, raising=False)
    rig.chip.release(0)
    rig.chip.press(UP)
    assert rig.buttons.begin() is True
    assert rig.buttons.is_pressed("UP") is True
    expander = rig.board.steami.mcp23009e()
    mcp = pytest.importorskip("mcp23009e.const")
    expander.setup(0, mcp.MCP23009_DIR_INPUT, mcp.MCP23009_PULLUP)

    def callback():
        raise error("bug in the program")

    expander.interrupt_on_falling(0, callback)
    rig.advance(50)
    rig.chip.press(LEFT)  # captured by the interrupt
    rig.chip.release(LEFT)
    rig.chip.press(0)  # found in GPIO by the same read: the callback raises
    rig.advance(30)
    assert rig.buttons.is_pressed("UP") is True  # no false release
    assert rig.buttons.was_pressed("LEFT") is True
    rig.advance(30)
    assert rig.buttons.was_released("UP") is False
    assert rig.buttons.was_released("LEFT") is True
    assert [type(e) for e in printed] == [error]
    expander.disable_interrupt(0)


@pytest.mark.parametrize("error", [ValueError, TypeError, OSError])
def test_mock_buttons_begin_survives_a_pad_callback_that_raises(rig, monkeypatch, error):
    # A pad event pending before begin() reaches its callback while Buttons
    # registers the D-pad: an error of that callback is printed, begin() goes
    # on and registers the four arrows.
    import sys

    printed = []
    monkeypatch.setattr(sys, "print_exception", printed.append, raising=False)
    rig.chip.release(0)
    expander = rig.board.steami.mcp23009e()
    mcp = pytest.importorskip("mcp23009e.const")
    expander.setup(0, mcp.MCP23009_DIR_INPUT, mcp.MCP23009_PULLUP)

    def callback():
        raise error("bug in the program")

    expander.interrupt_on_falling(0, callback)
    rig.chip.press(0)  # pending until Buttons reads the expander
    assert rig.buttons.begin() is True
    assert rig.buttons.status() == "ok"
    assert [type(e) for e in printed] == [error]
    assert rig.buttons.is_pressed("UP") is False
    for arrow, name in ((UP, "UP"), (DOWN, "DOWN"), (LEFT, "LEFT"), (RIGHT, "RIGHT")):
        rig.advance(50)
        rig.chip.press(arrow)
        rig.chip.release(arrow)
        rig.advance(30)
        assert rig.buttons.was_pressed(name) is True, name
    expander.disable_interrupt(0)


def test_mock_buttons_wait_for_press_0_drops_what_came_before_and_does_not_wait(rig):
    # wait_for_press(0) samples, drops the presses found, samples again: a
    # press made before the call is not returned, and the clock moves only
    # by the second read of the D-pad change (20 ms).
    assert rig.buttons.is_pressed("A") is False
    rig.advance(50)
    rig.tap("A", 60)
    rig.chip.press(DOWN)
    start = rig.now
    assert rig.buttons.wait_for_press(0) is None
    assert rig.now - start == 20
    assert rig.buttons.is_pressed("DOWN") is True
    start = rig.now
    assert rig.buttons.wait_for_press(0) is None
    assert rig.now == start  # no change: no wait


def test_mock_buttons_called_last_get_the_interrupts(rig, steami):
    # Two objects: the IRQs and the D-pad events go to the one called last.
    outer = rig.buttons
    assert outer.begin() is True
    assert outer.is_pressed("A") is False
    inner = steami["Buttons"]()
    assert inner.begin() is True
    assert inner.is_pressed("A") is False
    assert outer.is_pressed("A") is False
    rig.advance(50)
    rig.tap("A", 60)
    rig.chip.press(UP)
    rig.chip.release(UP)
    rig.advance(60)
    assert outer.was_pressed("A") is True
    assert outer.was_pressed("UP") is True
    assert inner.was_pressed("A") is False


def test_mock_buttons_dpad_level_is_shared_by_every_object(rig, steami):
    # The D-pad level is the hardware one: an event taken while another object
    # is active must still reach the object that is not.
    first = rig.buttons
    assert first.is_pressed("UP") is False
    rig.advance(50)
    rig.chip.press(UP)
    rig.advance(30)
    assert first.is_pressed("UP") is True
    other = steami["Buttons"]()
    assert other.is_pressed("UP") is True
    rig.advance(50)
    rig.chip.release(UP)  # its event goes to the other object
    other.is_pressed("UP")
    rig.advance(30)
    assert other.is_pressed("UP") is False
    rig.advance(500)
    assert first.is_pressed("UP") is False
    assert first.was_released("UP") is True
    assert first.is_pressed("UP") is False


def test_mock_buttons_dpad_press_while_another_object_is_active(rig, steami):
    first = rig.buttons
    assert first.is_pressed("DOWN") is False
    other = steami["Buttons"]()
    assert other.is_pressed("DOWN") is False
    rig.advance(50)
    rig.chip.press(DOWN)  # held, its event goes to the other object
    rig.advance(30)
    assert other.is_pressed("DOWN") is True
    rig.advance(30)
    assert first.is_pressed("DOWN") is True
    assert first.was_pressed("DOWN") is True
    rig.advance(500)
    assert first.is_pressed("DOWN") is True


# Buttons on the board's timeline (Arduino #341): the finger moves at given
# times while the program waits and while it reads the expander (400 us per
# register read, so 1.2 ms per call and 17 ms for the 14 calls of a turn).
# The loop is the one of the hardware check: get_presses() and was_released()
# for the seven buttons, then 300 ms (about 520 ms in the second hardware run,
# which redrew the screen at each turn). was_released() is a flag, so the
# releases count only when at most one tap falls in a turn of the loop.


def assert_only_on(counts, target, taps, releases=True):
    presses, released = counts
    for k, name in enumerate(BUTTON_NAMES):
        expected = taps if k == target else 0
        assert presses[k] == expected, "presses of " + name
        if releases or k != target:
            assert released[k] == expected, "releases of " + name


def test_mock_buttons_two_mcu_taps_between_two_calls_count_two(rig):
    assert rig.buttons.is_pressed("MENU") is False
    rig.advance(50)
    for _ in range(2):
        rig.tap("MENU", 60)
        rig.advance(60)
    assert rig.buttons.was_pressed("MENU") is True  # a flag: one
    assert rig.buttons.get_presses("MENU") == 2
    assert rig.buttons.get_presses("MENU") == 0
    with pytest.raises(ValueError):
        rig.buttons.get_presses("X")


def test_mock_buttons_unread_presses_are_not_replayed_by_was_pressed(rig):
    # A program whose mode 1 ignores B and whose mode 2 acts on was_pressed("B")
    # acts once, not 30 times. get_presses() still has them all, on its own.
    assert rig.buttons.is_pressed("A") is False
    rig.advance(50)
    for _ in range(30):
        rig.tap("B", 80)
        rig.advance(120)
        assert rig.buttons.was_pressed("A") is False
    assert rig.buttons.was_pressed("B") is True
    assert rig.buttons.was_pressed("B") is False
    assert rig.buttons.get_presses("B") == 30
    assert rig.buttons.get_presses("B") == 0
    assert rig.buttons.get_presses("A") == 0


def test_mock_buttons_get_presses_stops_at_255(rig):
    assert rig.buttons.is_pressed("A") is False
    for _ in range(300):
        rig.advance(30)
        rig.tap("A", 30)
    assert rig.buttons.get_presses("A") == 255


EXAMPLE = Path(__file__).parent.parent / "lib" / "steami" / "examples" / "buttons.py"


def run_buttons_example(rig, monkeypatch, wait_ms, turns):
    """Run lib/steami/examples/buttons.py on the rig and return what it printed.

    Each sleep_ms() of its loop waits wait_ms on the rig clock (a slow loop),
    which runs the taps set on the rig; the sleep after the given number of
    turns stops the program with KeyboardInterrupt, as Ctrl-C would.
    """
    lines = []
    waits = []

    def sleep_ms(ms):
        if len(waits) == turns:
            raise KeyboardInterrupt
        waits.append(ms)
        rig.advance(wait_ms)

    def capture(*args):
        lines.append(" ".join(str(arg) for arg in args))

    clock = types.ModuleType("time")
    clock.sleep_ms = sleep_ms
    monkeypatch.setitem(sys.modules, "time", clock)
    code = compile(EXAMPLE.read_text(encoding="utf-8"), str(EXAMPLE), "exec")
    with pytest.raises(KeyboardInterrupt):
        exec(code, {"__name__": "__main__", "print": capture})
    return lines


def test_mock_buttons_example_counts_every_tap_of_a_slow_loop(rig, monkeypatch):
    # Hardware run 2 (Arduino #341): the loop also redrew the screen, about
    # 520 ms a turn. Three taps on A and one on UP in the first turn, one more
    # on A in the second: the example prints every press of A, and on both
    # buttons the release at the call that sees the press.
    t0 = rig.now
    for k in range(3):
        rig.tap_at(t0 + 50 + k * 150, "A", 60)
    rig.dpad_tap_at(t0 + 100, UP, 60)
    rig.tap_at(t0 + 700, "A", 60)
    lines = run_buttons_example(rig, monkeypatch, 520, turns=2)
    assert lines == [
        "Buttons ready.",
        "A pressed (+3, total 3)",
        "A released",
        "UP pressed (+1, total 1)",
        "UP released",
        "A pressed (+1, total 4)",
        "A released",
    ]


def test_mock_buttons_example_docstring_matches_the_taps():
    # Since #341 a D-pad tap between two calls is seen whole by one call, and
    # get_presses() counts the presses that the was_pressed() flag merges.
    doc = ast.get_docstring(ast.parse(EXAMPLE.read_text(encoding="utf-8")))
    assert "get_presses()" in doc
    assert "At most one press per button" not in doc
    assert "as released at a later one" not in doc


def test_mock_buttons_quick_taps_on_a_faster_than_the_loop_are_all_reported(rig):
    # Hardware run 2: about 30 quick taps on A for the counter to reach 10.
    # Four taps a second with the 300 ms loop: some turns see two taps.
    t0 = rig.start_timeline()
    for k in range(10):
        rig.tap_at(t0 + 100 + k * 250, "A", 80)
    counts = rig.slow_loop(t0 + 100 + 10 * 250 + 3000, 300)
    assert_only_on(counts, 0, 10, releases=False)
    assert rig.buttons.is_pressed("A") is False


@pytest.mark.parametrize("name", ["B", "MENU"])
def test_mock_buttons_quick_taps_with_a_520_ms_loop_are_all_reported(rig, name):
    t0 = rig.start_timeline()
    for k in range(10):
        rig.tap_at(t0 + 100 + k * 337, name, 60 + 10 * (k % 5))
    counts = rig.slow_loop(t0 + 100 + 10 * 337 + 3000, 520)
    assert_only_on(counts, BUTTON_NAMES.index(name), 10, releases=False)


@pytest.mark.parametrize(
    ("name", "bit"), [("UP", UP), ("DOWN", DOWN), ("LEFT", LEFT), ("RIGHT", RIGHT)]
)
def test_mock_buttons_quick_taps_on_the_dpad_are_all_reported(rig, name, bit):
    # Hardware run 1: UP 2 presses, DOWN, LEFT and RIGHT 1 each, for 10 quick
    # taps each with the 300 ms loop.
    t0 = rig.start_timeline()
    for k in range(10):
        rig.dpad_tap_at(t0 + 100 + k * 450 + 40 * (k % 3), bit, 80)
    counts = rig.slow_loop(t0 + 100 + 10 * 450 + 1500, 300)
    assert_only_on(counts, BUTTON_NAMES.index(name), 10)
    assert rig.buttons.is_pressed(name) is False


def test_mock_buttons_dpad_taps_once_a_second_with_a_520_ms_loop_are_all_reported(rig):
    # Hardware run 2: 4 UP for 10 taps, about once a second, with the 520 ms loop.
    t0 = rig.start_timeline()
    at = t0 + 300
    for k in range(10):
        rig.dpad_tap_at(at, UP, 80)
        at += 620 + 140 * (k % 3)  # more than one turn of the loop between two taps
    counts = rig.slow_loop(at + 1500, 520)
    assert_only_on(counts, 3, 10)


def test_mock_buttons_bouncy_dpad_taps_give_one_press_each(rig):
    # Contact bounces at the press and at the release, read or not by a call.
    t0 = rig.start_timeline()
    for k in range(20):
        rig.bouncy_dpad_tap_at(t0 + 100 + k * 377, LEFT, 70 + 7 * (k % 4))
    counts = rig.slow_loop(t0 + 100 + 20 * 377 + 1500, 300)
    assert_only_on(counts, 5, 20)


def test_mock_buttons_dpad_release_is_reported_by_the_call_that_reads_it(rig):
    # As for A: is_pressed() does not stay true one more turn of the loop (the
    # long presses on UP looked longer than on A).
    rig.start_timeline()
    rig.chip.press(UP)
    assert rig.buttons.was_pressed("UP") is True
    rig.advance(1000)
    assert rig.buttons.is_pressed("UP") is True
    rig.chip.release(UP)
    assert rig.buttons.is_pressed("UP") is False
    assert rig.buttons.was_released("UP") is True


def test_mock_buttons_dpad_lever_rebound_after_a_release_is_not_a_press(rig):
    # Hardware run 2: 3 DOWN during taps on UP. The D-pad is one lever:
    # released from UP, it can touch DOWN for a moment on its way back. A call
    # that reads the release of UP just before that contact clears the
    # interrupt of UP, and the expander latches the contact.
    rig.start_timeline()
    rig.chip.press(UP)
    assert rig.buttons.was_pressed("UP") is True
    rig.advance(200)
    rig.chip.release(UP)
    rig.dpad_tap_at(rig.now + 3, DOWN, 2)  # 3 ms after the read, for 2 ms
    presses, releases = rig.slow_loop(rig.now + 1500, 300)
    assert presses[4] == 0
    assert releases[3] == 1
    assert rig.buttons.is_pressed("DOWN") is False


def test_mock_buttons_dpad_lever_rebound_read_with_the_release_is_not_a_press(rig):
    rig.start_timeline()
    rig.chip.press(UP)
    assert rig.buttons.was_pressed("UP") is True
    rig.advance(200)
    rig.chip.release(UP)
    rig.chip.press(DOWN)  # still there when the call reads the release of UP
    rig.at(3, lambda: rig.chip.release(DOWN))
    presses, releases = rig.slow_loop(rig.now + 1500, 300)
    assert presses[4] == 0
    assert releases[3] == 1
    assert rig.buttons.is_pressed("DOWN") is False


def test_mock_buttons_dpad_other_direction_held_after_a_release_is_a_press(rig):
    rig.start_timeline()
    rig.chip.press(UP)
    assert rig.buttons.was_pressed("UP") is True
    rig.advance(200)
    rig.chip.release(UP)
    rig.chip.press(DOWN)
    rig.at(200, lambda: rig.chip.release(DOWN))
    presses, releases = rig.slow_loop(rig.now + 1500, 300)
    assert releases[3] == 1
    assert presses[4] == 1
    assert releases[4] == 1


def test_mock_buttons_long_presses_stay_pressed_at_every_call(rig):
    # The hardware run reported 1 to 4 out of 10 on A: the test, not the
    # buttons (see the hardware check). is_pressed() is true at every call
    # between the press and the release, on A and on UP.
    t0 = rig.start_timeline()
    for k in range(4):
        rig.tap_at(t0 + 100 + k * 2000, "A", 1250)
        rig.dpad_tap_at(t0 + 1100 + k * 2000, UP, 1250)
    presses = [0, 0]
    releases = [0, 0]
    held = [False, False]
    drops = 0
    while rig.now - t0 < 4 * 2000 + 1500:
        rig.advance(0)
        for n, name in enumerate(("A", "UP")):
            if rig.buttons.was_pressed(name):
                presses[n] += 1
                held[n] = True
            down = rig.buttons.is_pressed(name)
            if rig.buttons.was_released(name):
                releases[n] += 1
                held[n] = False
            elif held[n] and not down:
                drops += 1
        rig.advance(300)
    assert drops == 0
    assert presses == [4, 4]
    assert releases == [4, 4]


def second_tap_after_a_read(steami, monkeypatch, off):
    # A call finds a whole UP tap in the latch (pressed, then released before
    # the read), and the second tap is pressed off ms after the start of the
    # call, while the call waits to confirm the first one.
    rig = ButtonsRig(steami, monkeypatch)
    t0 = rig.start_timeline()
    rig.dpad_tap_at(t0 + 100, UP, 80)
    rig.advance(300)  # the first tap is over, no call yet
    rig.dpad_tap_at(rig.now + off, UP, 80)
    presses, releases = rig.slow_loop(rig.now + 1500, 300)
    assert rig.buttons.is_pressed("UP") is False
    return presses[3], releases[3]


def test_mock_buttons_second_dpad_tap_just_after_a_read_is_not_merged(steami, monkeypatch):
    # The confirmation read 20 ms after a whole tap finds UP pressed again:
    # the release of the first tap and the press of a second one, not a
    # bounce. Only a press made before the read (offset 0: the chip latches
    # the first change only) or within the 5 ms that follow it (taken for a
    # bounce of the first press) merges.
    scan = {}
    for off in range(41):
        scan[off] = second_tap_after_a_read(steami, monkeypatch, off)
    assert all(p == r and p in (1, 2) for p, r in scan.values()), scan
    assert all(scan[off] == (2, 2) for off in range(8, 41)), scan


def test_mock_buttons_dpad_read_during_a_press_bounce_gives_one_press(rig):
    # The latch has the press, the port reads open, and the contact closes
    # again just after the read: one press, still held.
    rig.start_timeline()
    rig.chip.press(RIGHT)
    rig.chip.release(RIGHT)
    closed = []

    def close(reg):
        if reg == GPIO and not closed:
            closed.append(1)
            rig.chip.press(RIGHT)

    rig.chip.on_read = close
    assert rig.buttons.get_presses("RIGHT") == 1
    rig.chip.on_read = None
    assert closed
    assert rig.buttons.is_pressed("RIGHT") is True
    assert rig.buttons.was_released("RIGHT") is False
    rig.advance(200)
    rig.chip.release(RIGHT)
    rig.advance(50)
    assert rig.buttons.get_presses("RIGHT") == 0
    assert rig.buttons.was_released("RIGHT") is True
    assert rig.buttons.is_pressed("RIGHT") is False


# --------------------------------------------------
# Led
# --------------------------------------------------


@pytest.fixture
def led_pins(steami, monkeypatch):
    """The pins Led creates, by name: Pin("LED_RED") is the same object at every call."""
    import steami.led as module

    pins = {}

    class PinStub(FakePin):
        def __new__(cls, pin_id, *args, **kwargs):
            return pins.get(pin_id) or super().__new__(cls)

        def __init__(self, pin_id, mode=FakePin.IN, pull=None):
            if pin_id in pins:
                self.init(mode, pull)
                return
            super().__init__(pin_id, mode, pull)
            pins[pin_id] = self

    monkeypatch.setattr(module, "Pin", PinStub)
    return pins


def test_mock_led_creating_touches_no_pin(steami, led_pins):
    steami["Led"]()
    assert led_pins == {}


def test_mock_led_colors_are_texts(steami):
    led = steami["Led"]
    assert (led.RED, led.GREEN, led.BLUE) == ("RED", "GREEN", "BLUE")


def test_mock_led_on_and_off_drive_one_pin_as_an_output(steami, led_pins):
    led = steami["Led"]()
    led.on(led.GREEN)
    assert list(led_pins) == ["LED_GREEN"]
    assert led_pins["LED_GREEN"]._mode == FakePin.OUT
    assert led_pins["LED_GREEN"].value() == 1
    led.off(led.GREEN)
    assert led_pins["LED_GREEN"].value() == 0


def test_mock_led_off_without_color_turns_the_three_off(steami, led_pins):
    led = steami["Led"]()
    led.on("RED")
    led.on("BLUE")
    led.off()
    assert {name: pin.value() for name, pin in led_pins.items()} == {
        "LED_RED": 0,
        "LED_GREEN": 0,
        "LED_BLUE": 0,
    }


def test_mock_led_toggle_flips_one_color(steami, led_pins):
    led = steami["Led"]()
    led.toggle("BLUE")
    assert led_pins["LED_BLUE"].value() == 1
    led.toggle("BLUE")
    assert led_pins["LED_BLUE"].value() == 0
    assert list(led_pins) == ["LED_BLUE"]


def test_mock_led_objects_share_the_pins(steami, led_pins):
    steami["Led"]().on("RED")
    steami["Led"]().toggle("RED")
    assert led_pins["LED_RED"].value() == 0


@pytest.mark.parametrize("color", ["red", "WHITE", None, 1])
def test_mock_led_unknown_color_raises(steami, led_pins, color):
    led = steami["Led"]()
    with pytest.raises(ValueError):
        led.on(color)
    with pytest.raises(ValueError):
        led.toggle(color)
    assert led_pins == {}


@pytest.mark.parametrize("release", ["V1c", V1AB])
def test_mock_led_needs_no_chip(steami, led_pins, release):
    s = board(steami, release, missing=("MCP23009E",))
    steami["Led"]().on("RED")
    assert s.reads == []
    assert s.messages() == []


# --------------------------------------------------
# Pad
# --------------------------------------------------

MCP_IODIR, MCP_GPPU, MCP_GPIO, MCP_OLAT = 0x00, 0x06, 0x09, 0x0A


def mcp_reg(s, reg):
    value = s.bus._devices[0x20][reg]
    return value[0] if isinstance(value, bytes) else value


@pytest.mark.parametrize("release", ["V1c", V1AB])
def test_mock_pad_input_with_pull_up(steami, release):
    s = board(steami, release)
    const = steami["const"]
    pad = steami["Pad"](const.PAD_P24)
    pad.set_input()
    assert mcp_reg(s, MCP_IODIR) >> const.PAD_P24 & 1 == 1
    assert mcp_reg(s, MCP_GPPU) >> const.PAD_P24 & 1 == 1
    assert pad.chip() == "MCP23009E"
    pad.set_input(pullup=False)
    assert mcp_reg(s, MCP_GPPU) >> const.PAD_P24 & 1 == 0
    assert s.messages() == []


def test_mock_pad_read_gives_the_level_of_its_bit(steami):
    s = board(steami)
    const = steami["const"]
    pad = steami["Pad"](const.PAD_P25)
    s.bus._devices[0x20][MCP_GPIO] = bytes([0xF0 | 1 << const.PAD_P25])
    assert pad.read() == 1
    s.bus._devices[0x20][MCP_GPIO] = bytes([0xF0])
    assert pad.read() == 0


def mcp_writes(s):
    return [(reg, buf[0]) for addr, reg, buf in s.bus.get_write_log() if addr == 0x20 and buf]


def test_mock_pad_output_starts_released_then_writes(steami):
    s = board(steami)
    const = steami["const"]
    pad = steami["Pad"](const.PAD_P28)
    pad.set_output()
    # The latch is set before the pad becomes an output: no glitch to 0.
    assert mcp_writes(s)[0] == (MCP_OLAT, 1 << const.PAD_P28)
    assert mcp_reg(s, MCP_IODIR) >> const.PAD_P28 & 1 == 0
    s.bus.clear_write_log()
    pad.write(0)
    assert mcp_writes(s) == [(MCP_OLAT, 0)]  # an output already: the latch only
    pad.write(1)
    assert mcp_reg(s, MCP_OLAT) >> const.PAD_P28 & 1 == 1


def test_mock_pad_write_keeps_the_other_latch_bits(steami):
    s = board(steami)
    const = steami["const"]
    s.bus._devices[0x20][MCP_OLAT] = bytes([0xF0 | 1 << const.PAD_P29])
    pad = steami["Pad"](const.PAD_P28)
    pad.write(0)
    assert mcp_reg(s, MCP_OLAT) == 0xF0 | 1 << const.PAD_P29
    pad.write(1)
    assert mcp_reg(s, MCP_OLAT) == 0xF0 | 1 << const.PAD_P29 | 1 << const.PAD_P28


@pytest.mark.parametrize("value", [0, 1])
def test_mock_pad_write_on_an_input_makes_it_an_output(steami, value):
    # As Arduino SteamiPad::write(): the latch first, then the direction, so
    # the pad starts at the level written, with no pulse.
    s = board(steami)
    const = steami["const"]
    pad = steami["Pad"](const.PAD_P29)
    pad.set_input()
    s.bus.clear_write_log()
    pad.write(value)
    writes = mcp_writes(s)
    assert writes[0] == (MCP_OLAT, value << const.PAD_P29)
    later = [reg for reg, _ in writes[1:]]
    assert MCP_IODIR in later
    assert MCP_OLAT not in later
    assert mcp_reg(s, MCP_IODIR) >> const.PAD_P29 & 1 == 0
    # An output now: the next write sets the latch only.
    s.bus.clear_write_log()
    pad.write(1 - value)
    assert mcp_writes(s) == [(MCP_OLAT, (1 - value) << const.PAD_P29)]


def test_mock_pad_write_after_set_input_sets_the_direction_again(steami):
    s = board(steami)
    const = steami["const"]
    pad = steami["Pad"](const.PAD_P24)
    pad.set_output()
    pad.set_input()
    assert mcp_reg(s, MCP_IODIR) >> const.PAD_P24 & 1 == 1
    pad.write(0)
    assert mcp_reg(s, MCP_IODIR) >> const.PAD_P24 & 1 == 0
    assert mcp_reg(s, MCP_OLAT) >> const.PAD_P24 & 1 == 0


def test_mock_pad_write_failed_sets_the_direction_at_the_next_write(steami):
    s = board(steami)
    const = steami["const"]
    pad = steami["Pad"](const.PAD_P25)
    assert pad.begin() is True
    device = s.bus._devices.pop(0x20)
    pad.write(0)  # no answer: nothing done, no error
    s.bus._devices[0x20] = device
    pad.write(0)
    assert mcp_reg(s, MCP_IODIR) >> const.PAD_P25 & 1 == 0
    assert mcp_reg(s, MCP_OLAT) >> const.PAD_P25 & 1 == 0


def test_mock_pad_uses_the_shared_expander_driver(steami):
    s = board(steami)
    const = steami["const"]
    pad = steami["Pad"](const.PAD_P24)
    assert pad.begin() is True
    assert steami["Buttons"]().begin() is True
    assert s.steami.mcp23009e() is s.steami._drivers["MCP23009E"]
    assert pad._driver() is s.steami.mcp23009e()


@pytest.mark.parametrize("value", [4, -1, "P24", 24])
def test_mock_pad_unknown_pad_raises(steami, value):
    with pytest.raises(ValueError):
        steami["Pad"](value)


def test_mock_pad_creating_touches_no_hardware(steami):
    s = board(steami)
    steami["Pad"](steami["const"].PAD_P24)
    assert s.reads == []


def test_mock_pad_absent(steami):
    s = board(steami, missing=("MCP23009E",))
    pad = steami["Pad"](steami["const"].PAD_P24)
    pad.set_input()
    pad.set_output()
    pad.write(0)
    assert pad.read() == 0
    assert pad.is_available() is False
    assert s.messages() == [
        "[STeaMi] Pad: the MCP23009E pad expander (I2C 0x20) did not answer. " + HINT + " (E10)"
    ]


def test_mock_pad_failed_read(steami):
    s = board(steami)
    pad = steami["Pad"](steami["const"].PAD_P24)
    assert pad.begin() is True
    del s.bus._devices[0x20]
    assert pad.read() == 0
    pad.set_output()
    pad.write(1)


# --------------------------------------------------
# UsbFile
# --------------------------------------------------

LIB = Path(__file__).parent.parent / "lib"


class FakeFlashBridge:
    """Stands for DaplinkBridge: the calls of DaplinkFlash and of the config zone.

    who is the WHO_AM_I answer, None when the bridge does not answer. The
    file content is in data, the other commands in ops. zone is False for an
    old DAPLink firmware, which refuses the 2-byte sector numbers.
    """

    def __init__(self, who=0x4C, error=0, erase_polls=0, sector=0xFF, zone=True):
        self.who = who
        self.zone = zone
        self.error = error
        self.ops = []
        self.data = bytearray()
        self.id_reads = 0
        # The answers of busy(), then idle: a count of True, or a list where
        # None stands for no answer (OSError); "forever" stays busy. sector
        # is the first byte of sector 0 read back.
        if isinstance(erase_polls, int):
            erase_polls = [True] * erase_polls
        self.erase_polls = erase_polls
        self.polls = []
        self.sector = sector

    def has_config_zone(self):
        return self.zone

    def device_id(self):
        self.id_reads += 1
        if self.who is None:
            raise OSError(19)
        return self.who

    def _wait_busy(self, timeout_ms=30000):
        return 0

    def _start_command(self):
        pass

    def _command_error(self, reads):
        return self.error

    def _read_reg(self, reg, n):
        # GET_FILENAME: the name of the last SET_FILENAME.
        assert (reg, n) == (0x04, 11)
        return next(op[2] for op in reversed(self.ops) if op[:2] == ("reg", 0x03))

    def _write_reg(self, reg, data):
        self.ops.append(("reg", reg, bytes(data)))

    def _write_cmd(self, cmd):
        self.ops.append(("cmd", cmd))

    def _writeto(self, buf):
        self.data += buf[2 : 2 + buf[1]]

    def _error(self):
        return self.error

    def busy(self):
        if self.erase_polls == "forever":
            self.polls.append(True)
            return True
        if self.erase_polls:
            answer = self.erase_polls.pop(0)
            self.polls.append(answer)
            if answer is None:
                raise OSError(5)
            return True
        self.polls.append(False)
        return False

    def _readfrom(self, n):
        self.ops.append(("read", n))
        return bytes([self.sector]) + b"\xff" * (n - 1)


@pytest.fixture
def usb(steami, monkeypatch):
    """A V1c board whose DAPLink bridge is a FakeFlashBridge; returns (board, bridge)."""
    monkeypatch.syspath_prepend(str(LIB / "daplink_flash"))

    def make(**kwargs):
        s = board(steami)
        s.steami._bridge = FakeFlashBridge(**kwargs)
        return s, s.steami._bridge

    yield make
    sys.modules.pop("daplink_flash", None)
    sys.modules.pop("daplink_flash.device", None)
    sys.modules.pop("daplink_flash.const", None)


def test_mock_usb_file_creating_touches_no_hardware(steami, usb):
    _, bridge = usb()
    steami["UsbFile"]()
    assert bridge.id_reads == 0
    assert bridge.ops == []


def test_mock_usb_file_set_name_writes_the_8_3_name(steami, usb):
    s, bridge = usb()
    usb_file = steami["UsbFile"]()
    assert usb_file.set_name("log", "txt") is True
    assert bridge.ops == [("reg", 0x03, b"LOG     TXT")]
    assert usb_file.chip() == "DAPLink"
    assert s.messages() == []


def test_mock_usb_file_set_name_defaults_to_csv(steami, usb):
    _, bridge = usb()
    assert steami["UsbFile"]().set_name("TEMPERATURE") is True
    assert bridge.ops == [("reg", 0x03, b"TEMPERATCSV")]


def test_mock_usb_file_write_line_appends_a_newline(steami, usb):
    _, bridge = usb()
    usb_file = steami["UsbFile"]()
    assert usb_file.write_line("seconds,temperature_c") is True
    assert usb_file.write_line("10," + "9" * 40) is True  # more than one 30-byte chunk
    assert bytes(bridge.data) == b"seconds,temperature_c\n10," + b"9" * 40 + b"\n"


@pytest.fixture
def usb_clock(steami, monkeypatch):
    """The clock and the sleeps of steami.usb_file: each sleep moves the clock."""
    import daplink_flash.device as flash_device
    import steami.usb_file as usb_file_module

    clock = [0]

    def sleep(ms):
        clock[0] += ms

    monkeypatch.setattr(usb_file_module, "ticks_ms", lambda: clock[0])
    monkeypatch.setattr(usb_file_module, "ticks_diff", lambda a, b: a - b)
    monkeypatch.setattr(usb_file_module, "sleep_ms", sleep)
    monkeypatch.setattr(flash_device, "sleep_ms", lambda ms: None)
    return clock


def test_mock_usb_file_clear_waits_then_checks_the_file(steami, usb, usb_clock):
    # As Arduino SteamiUsbFile::clear(): CLEAR_FLASH, wait for the end of
    # the erase, then read sector 0 back.
    _, bridge = usb(erase_polls=3)
    assert steami["UsbFile"]().clear() is True
    assert bridge.ops == [("cmd", 0x10), ("reg", 0x20, b"\x00\x00"), ("read", 256)]
    assert bridge.polls == [True, True, True, False]
    assert usb_clock[0] == 15


def test_mock_usb_file_clear_waits_while_the_bridge_does_not_answer(steami, usb, usb_clock):
    # During the erase, a status read that gets no answer counts as busy.
    _, bridge = usb(erase_polls=[None, None, True])
    assert steami["UsbFile"]().clear() is True
    assert bridge.polls == [None, None, True, False]
    assert bridge.ops[-1] == ("read", 256)


def test_mock_usb_file_clear_fails_when_the_file_is_not_empty(steami, usb, usb_clock):
    _, bridge = usb(sector=ord("s"))
    assert steami["UsbFile"]().clear() is False
    assert bridge.ops[0] == ("cmd", 0x10)


def test_mock_usb_file_clear_fails_when_the_erase_does_not_end(steami, usb, usb_clock):
    _, bridge = usb(erase_polls="forever")
    assert steami["UsbFile"]().clear() is False
    assert usb_clock[0] == 300000  # 5 min, as Arduino DAPLINK_FLASH_CLEAR_TIMEOUT_MS
    assert bridge.ops == [("cmd", 0x10)]  # nothing read back


def test_mock_usb_file_is_empty_reads_the_start_of_the_file(steami, usb, usb_clock):
    _, bridge = usb()
    assert steami["UsbFile"]().is_empty() is True
    assert bridge.ops == [("reg", 0x20, b"\x00\x00"), ("read", 256)]  # nothing written


def test_mock_usb_file_is_empty_is_false_for_a_file_with_content(steami, usb, usb_clock):
    usb(sector=ord("s"))
    assert steami["UsbFile"]().is_empty() is False


def test_mock_usb_file_never_reads_a_sector_from_an_old_firmware(steami, usb, usb_clock):
    # It prepares no answer: the 256-byte read could leave the bus stuck.
    _, bridge = usb(zone=False)
    usb_file = steami["UsbFile"]()
    assert usb_file.is_empty() is False
    assert bridge.ops == []
    assert usb_file.clear() is False
    assert bridge.ops == [("cmd", 0x10)]


def test_mock_usb_file_refused_name_gives_false(steami, usb):
    usb(error=0x02)
    assert steami["UsbFile"]().set_name("A/B") is False


def test_mock_usb_file_write_error_gives_false(steami, usb):
    usb(error=0x02)
    assert steami["UsbFile"]().write_line("full") is False


@pytest.mark.parametrize("who", [None, 0x00])
def test_mock_usb_file_absent(steami, usb, who):
    s, bridge = usb(who=who)
    usb_file = steami["UsbFile"]()
    assert usb_file.begin() is False
    assert usb_file.set_name("LOG") is False
    assert usb_file.write_line("x") is False
    assert usb_file.clear() is False
    assert bridge.ops == []
    assert bridge.data == b""
    assert s.steami.daplink_bridge() is None
    assert s.steami.daplink_flash() is None
    assert s.messages() == [
        (
            "[STeaMi] UsbFile: the DAPLink bridge (I2C 0x3B) did not answer. "
            "Check the board or update its DAPLink firmware. (E10)"
        )
    ]


def test_mock_usb_file_uses_the_shared_drivers(steami, usb):
    s, bridge = usb()
    assert steami["UsbFile"]().begin() is True
    assert s.steami.daplink_bridge() is bridge
    flash = s.steami.daplink_flash()
    assert flash is s.steami.daplink_flash()
    assert steami["UsbFile"]()._driver() is flash
    assert bridge.id_reads == 1  # the answer is kept
    s.steami.end()
    assert s.steami._flash is None


def test_mock_daplink_bridge_is_the_one_of_the_config_zone(steami, usb):
    s, bridge = usb(zone=False)
    s.steami.begin("V1c")
    assert s.steami.config() is None  # this bridge has no config zone
    assert s.steami.daplink_bridge() is bridge


def test_mock_daplink_bridge_is_not_printed_by_print_info(steami, usb):
    s, _ = usb()
    s.steami.begin("V1c")
    assert steami["UsbFile"]().begin() is True
    s.lines.clear()
    s.steami.print_info()
    assert not [line for line in s.lines if "DAPLink" in line]


@pytest.mark.parametrize("release", ["V1c", V1AB])
def test_mock_usb_file_is_on_every_release(steami, release):
    s = board(steami, release)
    assert s.steami.has(steami["const"].Function.USB_FILE) is True


# --------------------------------------------------
# Dew point
# --------------------------------------------------


def magnus(t, rh):
    import bme280

    return bme280.BME280.dew_point_from(t, rh)


@pytest.mark.parametrize(("release", "chip"), [("V1c", "BME280"), (V1AB, "WSEN-HIDS")])
def test_mock_dew_point_from_the_board_temperature_and_humidity(steami, release, chip):
    s = board(steami, release)
    humidity = steami["Humidity"]()
    t, rh = expected(chip, "temperature"), expected(chip, "humidity")
    assert humidity.dew_point() == pytest.approx(magnus(t, rh))
    assert humidity.dew_point() < t
    assert s.messages() == []


def test_mock_dew_point_uses_the_calibrated_temperature(steami):
    board(steami, config=calibration(bme={"g": 1.0, "o": 2.0}), zone=True)
    humidity = steami["Humidity"]()
    t = steami["Temperature"]().read()
    assert t == pytest.approx(expected("BME280", "temperature") + 2.0)
    assert humidity.dew_point() == pytest.approx(magnus(t, humidity.read()))


@pytest.mark.parametrize(
    ("t", "rh", "dew"),
    [(20.0, 50.0, 9.26), (25.0, 100.0, 25.0), (0.0, 80.0, -3.0), (30.0, 0.0, None)],
)
def test_mock_dew_point_formula_is_the_bme280_one(steami, t, rh, dew):
    from steami.humidity import _dew_point

    assert _dew_point(t, rh) == pytest.approx(magnus(t, rh))
    if dew is not None:
        assert _dew_point(t, rh) == pytest.approx(dew, abs=0.05)


def test_mock_dew_point_absent(steami):
    s = board(steami, missing=("BME280",))
    s.steami.begin("V1c")
    s.lines.clear()
    assert math.isnan(steami["Humidity"]().dew_point())
    # The humidity is missing: the temperature is not tried.
    assert [line.split(":")[0] for line in s.messages()] == ["[STeaMi] Humidity"]


def test_mock_dew_point_without_temperature_is_nan(steami, monkeypatch):
    board(steami)
    import steami.temperature as temperature_module

    monkeypatch.setattr(temperature_module.Temperature, "read", lambda self: math.nan)
    assert math.isnan(steami["Humidity"]().dew_point())


def test_mock_dew_point_failed_read(steami):
    s = board(steami)
    humidity = steami["Humidity"]()
    assert humidity.begin() is True
    del s.bus._devices[0x76]
    assert math.isnan(humidity.dew_point())


# --------------------------------------------------
# Battery health, temperature and time left
# --------------------------------------------------


def test_mock_battery_health_and_temperature(steami):
    s = board(steami)
    battery = steami["Battery"]()
    assert battery.health() == 99
    assert isinstance(battery.health(), int)
    assert battery.temperature() == pytest.approx(298.1 - 273.15)
    assert s.messages() == []


@pytest.mark.parametrize(
    ("raw", "minutes"),
    [
        (b"\xce\xff", 720),  # -50 mA: 600 mAh last 12 h
        (b"\x18\xfc", 36),  # -1000 mA
        (b"\x00\x00", -1),  # idle
        (b"\x32\x00", -1),  # charging
    ],
)
def test_mock_battery_minutes_left_while_discharging(steami, raw, minutes):
    s = board(steami)
    battery = steami["Battery"]()
    assert battery.begin() is True
    s.bus._devices[0x55][0x10] = raw
    assert battery.minutes_left() == minutes
    assert isinstance(battery.minutes_left(), int)


def test_mock_battery_new_reads_absent(steami):
    board(steami, missing=("BQ27441",))
    battery = steami["Battery"]()
    assert battery.health() == 0
    assert math.isnan(battery.temperature())
    assert battery.minutes_left() == -1


def test_mock_battery_new_reads_failed(steami):
    s = board(steami)
    battery = steami["Battery"]()
    assert battery.begin() is True
    del s.bus._devices[0x55]
    assert battery.health() == 0
    assert math.isnan(battery.temperature())
    assert battery.minutes_left() == -1


# --------------------------------------------------
# Magnetometer and Compass calibration saved to the config zone
# --------------------------------------------------


class SavingBridge:
    """Stands for DaplinkBridge: a config zone that can be read, erased and written.

    reads gives the answers of read_config() in turn, then the zone itself.
    write_errors raises OSError on that many writes.
    """

    def __init__(self, config, zone=True, reads=(), write_errors=0):
        self.config = config
        self.zone = zone
        self.reads = list(reads)
        self.write_errors = write_errors
        self.erases = 0
        self.writes = 0

    def has_config_zone(self):
        return self.zone

    def read_config(self):
        if self.reads:
            return self.reads.pop(0)
        return self.config

    def clear_config(self):
        self.erases += 1
        self.config = ""

    def write_config(self, data):
        self.writes += 1
        if self.write_errors:
            self.write_errors -= 1
            raise OSError(5)
        self.config = bytes(data).decode()


@pytest.fixture
def saving(steami, fake_time, monkeypatch):
    """make(config, **bridge) -> (board, bridge, function factory), the sleeps recorded."""
    import steami.magnetometer as magnetometer_module

    monkeypatch.setattr(magnetometer_module, "sleep_ms", fake_time.append)

    def make(config='{"rev": 131}', **kwargs):
        s = board(steami, config=config, zone=True)
        s.bridge = s.steami._bridge = SavingBridge(config, **kwargs)
        return s, s.bridge

    return make


def turn(s, fields=((100, 200, 300), (300, 600, 500), (200, 400, 100))):
    """Make the LIS2MDL read the fields in turn, as a board turned around."""
    calls = []

    def moving_field():
        calls.append(1)
        return fields[len(calls) % len(fields)]

    s.steami.lis2mdl().magnetic_field = moving_field


SAVED = {"hx": 200.0, "hy": 400.0, "hz": 300.0, "sx": 100.0, "sy": 200.0, "sz": 200.0}


@pytest.mark.parametrize("cls", ["Magnetometer", "Compass"])
def test_mock_calibrate_save_writes_the_config_zone(steami, saving, cls):
    s, bridge = saving()
    function = steami[cls]()
    assert function.begin() is True
    assert s.steami.calibrated("LIS2MDL") is False
    turn(s)
    assert function.calibrate(2, save=True) is True
    assert json.loads(bridge.config) == {"rev": 131, "cm": SAVED}
    assert (bridge.erases, bridge.writes) == (1, 1)
    assert s.steami.calibrated("LIS2MDL") is True


def test_mock_calibrate_saved_is_applied_after_a_reset(steami, saving):
    s, bridge = saving()
    compass = steami["Compass"]()
    assert compass.begin() is True
    turn(s)
    assert compass.calibrate(2, save=True) is True
    # A reset: a new board reads the zone and applies the calibration.
    s2 = board(steami, config=bridge.config, zone=True)
    assert steami["Magnetometer"]().begin() is True
    mag = s2.steami.lis2mdl()
    assert (mag.x_off, mag.y_off, mag.z_off) == (200, 400, 300)
    assert (mag.x_scale, mag.y_scale, mag.z_scale) == (100, 200, 200)
    assert s2.steami.calibrated("LIS2MDL") is True


@pytest.mark.parametrize("cls", ["Magnetometer", "Compass"])
def test_mock_calibrate_without_save_writes_nothing(steami, saving, cls):
    # True once every axis was turned enough, even without save, as Arduino.
    s, bridge = saving()
    function = steami[cls]()
    assert function.begin() is True
    turn(s)
    assert function.calibrate(2) is True
    assert function.calibrate(2, save=False) is True
    assert (bridge.erases, bridge.writes) == (0, 0)
    assert s.steami.lis2mdl().x_off == 200  # the driver has the calibration


@pytest.mark.parametrize("cls", ["Magnetometer", "Compass"])
def test_mock_calibrate_without_save_unturned_gives_false(steami, saving, cls):
    s, bridge = saving()
    function = steami[cls]()
    assert function.begin() is True
    turn(s, fields=((100, 200, 300), (110, 205, 310)))  # the noise only
    assert function.calibrate(2) is False
    assert (bridge.erases, bridge.writes) == (0, 0)


@pytest.mark.parametrize("cls", ["Magnetometer", "Compass"])
def test_mock_calibrate_without_save_failed_read_gives_false(steami, saving, cls):
    s, _ = saving()
    function = steami[cls]()
    assert function.begin() is True

    def broken():
        raise OSError(5)

    s.steami.lis2mdl().magnetic_field = broken
    assert function.calibrate(2) is False


@pytest.mark.parametrize("cls", ["Magnetometer", "Compass"])
def test_mock_calibrate_without_save_zero_seconds_or_no_answer_gives_false(steami, saving, cls):
    s, _ = saving()
    function = steami[cls]()
    assert function.calibrate(0) is False
    del s.bus._devices[0x1E]
    assert steami[cls]().calibrate(2) is False


def test_mock_calibrate_save_zero_seconds_writes_nothing(steami, saving):
    _, bridge = saving()
    compass = steami["Compass"]()
    assert compass.begin() is True
    assert compass.calibrate(0, save=True) is False
    assert (bridge.erases, bridge.writes) == (0, 0)


def test_mock_calibrate_save_refuses_an_unturned_board(steami, saving):
    s, bridge = saving()
    compass = steami["Compass"]()
    assert compass.begin() is True
    turn(s, fields=((100, 200, 300), (110, 205, 310)))  # the noise only
    assert compass.calibrate(2, save=True) is False
    assert bridge.config == '{"rev": 131}'
    assert (bridge.erases, bridge.writes) == (0, 0)


def test_mock_calibrate_save_keeps_the_other_settings(steami, saving):
    zone = '{"rev": 131, "name": "STeaMi-7", "tc": {"bme": {"gain": 1.0, "offset": 0.5}}}'
    s, bridge = saving(zone)
    compass = steami["Compass"]()
    assert compass.begin() is True
    turn(s)
    assert compass.calibrate(2, save=True) is True
    saved = json.loads(bridge.config)
    assert saved["name"] == "STeaMi-7"
    assert saved["tc"] == {"bme": {"gain": 1.0, "offset": 0.5}}
    assert saved["cm"] == SAVED


def test_mock_calibrate_save_without_config_zone(steami, saving):
    s, bridge = saving("", zone=False)
    compass = steami["Compass"]()
    assert compass.begin() is True
    turn(s)
    assert compass.calibrate(2, save=True) is False
    assert (bridge.erases, bridge.writes) == (0, 0)


def test_mock_calibrate_save_refuses_a_zone_that_is_not_json(steami, saving):
    s, bridge = saving("not json")
    compass = steami["Compass"]()
    assert compass.begin() is True
    turn(s)
    assert compass.calibrate(2, save=True) is False
    assert bridge.config == "not json"
    assert (bridge.erases, bridge.writes) == (0, 0)


def test_mock_calibrate_save_refuses_a_zone_that_now_reads_empty(steami, saving, fake_time):
    # The board read settings at start-up: an empty read is a failed read.
    s, bridge = saving(reads=['{"rev": 131}', "", "", ""])
    compass = steami["Compass"]()
    assert compass.begin() is True
    assert s.steami.config() is not None
    turn(s)
    fake_time.clear()
    assert compass.calibrate(2, save=True) is False
    assert (bridge.erases, bridge.writes) == (0, 0)
    assert fake_time.count(200) == 2  # read three times, 200 ms apart


def test_mock_calibrate_save_writes_an_empty_zone(steami, saving):
    s, bridge = saving("")
    compass = steami["Compass"]()
    assert compass.begin() is True
    turn(s)
    assert compass.calibrate(2, save=True) is True
    assert json.loads(bridge.config) == {"cm": SAVED}


def test_mock_calibrate_save_tries_a_failed_write_again(steami, saving):
    s, bridge = saving(write_errors=2)
    compass = steami["Compass"]()
    assert compass.begin() is True
    turn(s)
    assert compass.calibrate(2, save=True) is True
    assert (bridge.erases, bridge.writes) == (3, 3)
    assert json.loads(bridge.config)["cm"] == SAVED


def test_mock_calibrate_save_gives_up_after_three_writes(steami, saving):
    s, bridge = saving(write_errors=3)
    compass = steami["Compass"]()
    assert compass.begin() is True
    turn(s)
    assert compass.calibrate(2, save=True) is False
    assert (bridge.erases, bridge.writes) == (3, 3)
    assert s.steami.calibrated("LIS2MDL") is False


def test_mock_calibrate_save_absent(steami, saving):
    s, bridge = saving()
    del s.bus._devices[0x1E]
    compass = steami["Compass"]()
    assert compass.calibrate(2, save=True) is False
    assert (bridge.erases, bridge.writes) == (0, 0)


def test_mock_calibrate_save_after_a_failed_calibration(steami, saving):
    s, bridge = saving()
    compass = steami["Compass"]()
    assert compass.begin() is True

    def broken(samples, delay):
        raise OSError(5)

    s.steami.lis2mdl().calibrate_minmax_3d = broken
    assert compass.calibrate(2, save=True) is False
    assert (bridge.erases, bridge.writes) == (0, 0)
