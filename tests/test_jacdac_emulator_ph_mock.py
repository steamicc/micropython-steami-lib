"""The pH Sensor of the Jacdac emulator: command core, then the real library."""

import math
import struct

import pytest

from tests.test_jacdac_emulator_core_mock import plug, run
from tests.test_jacdac_emulator_kit_b_mock import READ, WAKE, advance, ask
from tests.test_jacdac_emulator_wire_mock import rig  # noqa: F401  (fixture)

from emulator_core import Emulator  # isort: skip  # noqa: E402


def test_service_and_product_of_the_catalog():
    emu = Emulator()
    ident = plug(emu, "ph")
    assert struct.unpack("<I", emu.due(0)[0][3][4:]) == (0x1E9778C5,)
    registers = run(emu, "state " + ident)["registers"]
    assert registers["0:181"] == struct.pack("<I", 931094303).hex()


def test_values_are_those_of_the_specification():
    emu = Emulator()
    ident = plug(emu, "ph")
    ask(emu, ident, 1, WAKE, 0, b"\x01")
    for value, raw in ((0, "0000"), (6.5, "0068"), (7, "0070"), (14, "00e0")):
        run(emu, "ph %s %s" % (ident, value), 200)
        assert ask(emu, ident, 1, READ, 200) == [bytes.fromhex(raw)]


def test_wrong_arguments_are_errors_and_change_nothing():
    emu = Emulator()
    ident, soil = plug(emu, "ph"), plug(emu, "moisture")
    slot = emu.slots[bytes.fromhex(ident)]
    before = dict(slot.model.true_readings)
    for line in (
        "ph %s" % ident,
        "ph %s -0.1" % ident,
        "ph %s 14.1" % ident,
        "ph %s nan" % ident,
        "ph %s 7" % soil,
        "level %s 50" % ident,
    ):
        assert emu.execute(line, 0).startswith("ERR "), line
    assert slot.model.true_readings == before


def test_library_reads_the_sensor_through_its_life(rig):  # noqa: F811
    ident = rig.plug("ph")
    rig.cmd("ph %s 4" % ident)
    rig.discover()
    sensor = rig.jd.PhSensor()
    assert sensor.ph() == pytest.approx(4)
    assert [name for _, name in rig.jd.devices()] == ["pH Sensor"]
    rig.cmd("ph %s 9.25" % ident)
    advance(rig, 60)  # the library reuses a reply younger than 50 ms
    assert sensor.ph() == pytest.approx(9.25)
    advance(rig, 1200)
    rig.cmd("restart " + ident)
    advance(rig, 50)
    assert sensor.ph() == pytest.approx(9.25)  # woken again, never the zeros of the sleep
    rig.cmd("unplug " + ident)
    advance(rig, 2500)
    assert math.isnan(sensor.ph())
