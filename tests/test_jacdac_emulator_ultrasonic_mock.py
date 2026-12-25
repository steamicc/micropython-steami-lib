"""The Ultrasonic Sensor of the kit B in the Jacdac emulator, and its driver on it."""

import math
import struct

import pytest

from tests.test_jacdac_emulator_core_mock import plug, run
from tests.test_jacdac_emulator_kit_b_mock import READ, WAKE, advance, ask
from tests.test_jacdac_emulator_wire_mock import rig  # noqa: F401  (fixture)

from emulator_core import Emulator  # isort: skip  # noqa: E402


def test_service_and_product_of_the_catalog():
    emu = Emulator()
    ident = plug(emu, "ultrasonic")
    assert struct.unpack("<I", emu.due(0)[0][3][4:]) == (0x141A6B8A,)
    registers = run(emu, "state " + ident)["registers"]
    assert registers["0:181"] == struct.pack("<I", 983895657).hex()


def test_distance_sets_the_reading():
    emu = Emulator()
    ident = plug(emu, "ultrasonic")
    ask(emu, ident, 1, WAKE, 0, b"\x01")
    run(emu, "distance %s 150" % ident, 200)
    assert ask(emu, ident, 1, READ, 200) == [bytes.fromhex("00800100")]
    assert emu.execute("distance %s 1001" % ident, 0).startswith("ERR ")


def test_driver_reads_unplugs_and_reads_again(rig):  # noqa: F811
    ident = rig.plug("ultrasonic")
    rig.cmd("distance %s 87.5" % ident)
    rig.discover()
    sensor = rig.jd.UltrasonicSensor()
    assert sensor.distance() == pytest.approx(87.5, abs=0.01)
    rig.cmd("unplug " + ident)
    advance(rig, 2500)
    assert math.isnan(sensor.distance())
    rig.cmd("replug %s cold" % ident)
    advance(rig, 1200)
    assert sensor.distance() == pytest.approx(87.5, abs=0.01)
