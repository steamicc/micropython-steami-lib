"""The Breakout Board of the Climate Action Kit: three servo outputs and a relay for its pump.

As read on the board (micropython-steami-lib#883): one device, the servos first, the relay last.
"""

import struct

import pytest

from tests.test_jacdac_emulator_core_mock import plug, run
from tests.test_jacdac_emulator_wire_mock import rig  # noqa: F401  (fixture)

from emulator_core import Emulator  # isort: skip  # noqa: E402

SERVO, RELAY = 0x12FC9103, 0x183FE656


def _angle(degrees):
    return struct.pack("<i", degrees * 65536).hex()


def test_the_emulated_board_is_the_one_read():
    emu = Emulator()
    ident = plug(emu, "breakout")
    assert struct.unpack("<4I", emu.due(0)[0][3][4:]) == (SERVO, SERVO, SERVO, RELAY)
    registers = run(emu, "state " + ident)["registers"]
    assert registers["0:181"] == struct.pack("<I", 943529908).hex()
    for output in (1, 2, 3):
        assert registers["%d:001" % output] == "00"
        assert registers["%d:110" % output] == _angle(0)
        assert registers["%d:111" % output] == _angle(270)


@pytest.mark.parametrize("output", [1, 2, 3])
def test_servo_drives_each_output_and_no_other(rig, output):  # noqa: F811
    ident = rig.plug("breakout")
    rig.discover()
    rig.jd.Servo(output=output).set_angle(200)
    registers = rig.cmd("state " + ident)["registers"]
    for other in (1, 2, 3):
        asked = other == output
        assert registers["%d:002" % other] == _angle(200 if asked else 0)
        assert registers["%d:001" % other] == ("01" if asked else "00")
    assert registers["4:001"] == "00"  # nor the pump


def test_relay_switches_the_pump_without_the_power_hint(rig, capsys):  # noqa: F811
    ident = rig.plug("breakout")
    rig.discover()
    pump = rig.jd.Relay()
    pump.on()
    assert pump.is_on()
    assert rig.cmd("state " + ident)["registers"]["4:001"] == "01"
    pump.off()
    assert not pump.is_on()
    rig.jd.Servo(output=3).set_angle(90)
    assert "J05" not in capsys.readouterr().out  # the board has its own supply


def test_the_board_is_named(rig):  # noqa: F811
    ident = rig.plug("breakout")
    rig.discover()
    assert rig.jd.devices() == [(ident, "Breakout Board")]
