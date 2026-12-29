"""The Climate Action Kit sensors of the Jacdac emulator: command core, then the real library."""

import math
import struct

import pytest

from tests.test_jacdac_emulator_core_mock import plug, run
from tests.test_jacdac_emulator_kit_b_mock import READ, STATUS, WAKE, advance, ask
from tests.test_jacdac_emulator_wire_mock import rig  # noqa: F401  (fixture)

from emulator_core import Emulator  # isort: skip  # noqa: E402

READY, WAKING, ASLEEP = b"\x00\x00\x00\x00", b"\x01\x00\x00\x00", b"\x03\x00\x00\x00"
KINDS = ("moisture", "solar", "sonar")
SLEEPING = ("moisture", "sonar")  # read on the kit: the Solar Sensor does not sleep


# Command core


@pytest.mark.parametrize(
    ("kind", "service", "product"),
    [
        ("moisture", 0x1D4AA3B3, 870361737),
        ("solar", 0x17DC9A1C, 1005257879),
        ("sonar", 0x141A6B8A, 926591985),
    ],
)
def test_service_and_product_of_the_catalog(kind, service, product):
    emu = Emulator()
    ident = plug(emu, kind)
    assert struct.unpack("<I", emu.due(0)[0][3][4:]) == (service,)
    registers = run(emu, "state " + ident)["registers"]
    assert registers["0:181"] == struct.pack("<I", product).hex()


@pytest.mark.parametrize("kind", SLEEPING)
def test_a_sleeping_sensor_gives_no_measure_then_its_reading(kind):
    emu = Emulator()
    ident = plug(emu, kind)
    # Read on the kit: asleep, the Moisture Sensor answers zeros and the Sonar Sensor nothing.
    asleep = [] if kind == "sonar" else [bytes(2)]
    assert ask(emu, ident, 1, STATUS, 10) == [ASLEEP]
    ask(emu, ident, 1, WAKE, 20, b"\x01")
    assert ask(emu, ident, 1, STATUS, 119) == [WAKING]
    assert ask(emu, ident, 1, READ, 119) == asleep
    assert ask(emu, ident, 1, STATUS, 120) == [READY]
    assert ask(emu, ident, 1, READ, 121) not in (asleep, [])
    ask(emu, ident, 1, WAKE, 130, b"\x00")
    assert ask(emu, ident, 1, STATUS, 140) == [ASLEEP]
    assert ask(emu, ident, 1, READ, 141) == asleep


def test_the_solar_sensor_has_no_status_and_reads_at_once():
    emu = Emulator()
    ident = plug(emu, "solar")
    run(emu, "level %s 80" % ident)
    assert ask(emu, ident, 1, STATUS, 10) == []
    assert ask(emu, ident, 1, READ, 11) == [struct.pack("<H", round(0.8 * 65535))]
    assert ask(emu, ident, 1, 0x1001, 12) == []  # nor an intensity


def test_the_optional_registers_are_those_read_on_the_kit():
    emu = Emulator()
    moisture, solar, sonar = (plug(emu, kind) for kind in KINDS)
    assert ask(emu, moisture, 1, 0x1107, 0) == [b"\x02"]
    assert ask(emu, solar, 1, 0x1107, 1) == [b"\x01"]
    assert ask(emu, sonar, 1, 0x1107, 2) == []
    # The module gives its range and its error without the scale of the service (4, not 4 m).
    assert [ask(emu, sonar, 1, reg, 3) for reg in (0x1104, 0x1105, 0x1106)] == [
        [bytes(4)],
        [b"\x04\x00\x00\x00"],
        [b"\x04\x00\x00\x00"],
    ]


def test_values_are_those_of_the_specification():
    emu = Emulator()
    moisture, solar, sonar = (plug(emu, kind) for kind in KINDS)
    for ident in (moisture, sonar):
        ask(emu, ident, 1, WAKE, 0, b"\x01")
    for percent, raw in ((0, "0000"), (50, "0080"), (100, "ffff")):
        for ident in (moisture, solar):
            run(emu, "level %s %s" % (ident, percent), 200)
            assert ask(emu, ident, 1, READ, 200) == [bytes.fromhex(raw)]
    for cm, raw in ((0, "00000000"), (50, "00800000"), (150, "00800100"), (400, "00000400")):
        run(emu, "distance %s %s" % (sonar, cm), 200)
        assert ask(emu, sonar, 1, READ, 200) == [bytes.fromhex(raw)]


def test_a_value_set_during_the_sleep_is_read_once_awake():
    emu = Emulator()
    ident = plug(emu, "moisture")
    run(emu, "level %s 100" % ident)
    assert ask(emu, ident, 1, READ, 0) == [b"\x00\x00"]  # and this wakes it
    assert ask(emu, ident, 1, READ, 150) == [b"\xff\xff"]


def test_wrong_arguments_are_errors_and_change_nothing():
    emu = Emulator()
    idents = [plug(emu, kind) for kind in (*KINDS, "light")]
    moisture, solar, sonar, light = idents
    before = [emu.slots[bytes.fromhex(ident)].model.true_readings for ident in idents]
    for line in (
        "level %s 101" % moisture,
        "level %s -1" % solar,
        "level %s nan" % moisture,
        "level %s 20" % sonar,
        "distance %s 20" % moisture,
        "distance %s 20" % light,
        "distance %s" % sonar,
        "distance %s nan" % sonar,
        "distance %s -1" % sonar,
        "distance %s 1001" % sonar,
    ):
        assert emu.execute(line, 0).startswith("ERR "), line
    after = [emu.slots[bytes.fromhex(ident)].model.true_readings for ident in idents]
    assert after == before


# The real library on the simulated wire


def _bind(rig):  # noqa: F811
    idents = [rig.plug(kind) for kind in KINDS]
    rig.cmd("level %s 12.5" % idents[0])
    rig.cmd("level %s 80" % idents[1])
    rig.cmd("distance %s 150" % idents[2])
    rig.discover()
    moisture, solar, sonar = rig.jd.MoistureSensor(), rig.jd.SolarSensor(), rig.jd.SonarSensor()
    return idents, (moisture.moisture, solar.light_level, sonar.distance)


def test_library_reads_the_three_sensors(rig):  # noqa: F811
    idents, reads = _bind(rig)
    assert [read() for read in reads] == pytest.approx([12.5, 80, 150], abs=0.01)
    rig.cmd("level %s 42" % idents[0])
    rig.cmd("level %s 0" % idents[1])
    rig.cmd("distance %s 2" % idents[2])
    advance(rig, 60)  # the library reuses a reply younger than 50 ms
    assert [read() for read in reads] == pytest.approx([42, 0, 2], abs=0.01)
    assert [name for _, name in rig.jd.devices()] == [
        "Moisture Sensor",
        "Solar Sensor",
        "Sonar Sensor",
    ]


def test_library_wakes_them_again_after_a_restart(rig):  # noqa: F811
    idents, reads = _bind(rig)
    [read() for read in reads]
    advance(rig, 1200)
    for ident in idents:
        rig.cmd("restart " + ident)
    rig.cmd("level %s 80" % idents[1])  # as the Light Sensor, it starts again from 0
    advance(rig, 50)
    assert [read() for read in reads] == pytest.approx([12.5, 80, 150], abs=0.01)


def test_library_gives_nan_while_they_are_unplugged(rig):  # noqa: F811
    idents, reads = _bind(rig)
    [read() for read in reads]
    for ident in idents:
        rig.cmd("unplug " + ident)
    advance(rig, 2500)
    assert all(math.isnan(read()) for read in reads)
    for ident in idents:
        rig.cmd("replug %s cold" % ident)
    rig.cmd("level %s 80" % idents[1])
    advance(rig, 50)
    assert [read() for read in reads] == pytest.approx([12.5, 80, 150], abs=0.01)
