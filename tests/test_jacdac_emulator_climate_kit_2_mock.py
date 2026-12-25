"""The Dial, Touch Sensor, LED Lights and Line Sensor of the Climate Action Kit, emulated.

The Dial announces its button before its encoder, the other way round from the Rotary Button
of the kit A (order of the Jacdac catalog, not read on the module).
"""

import math
import struct

import pytest

from tests.test_jacdac_emulator_core_mock import plug, run
from tests.test_jacdac_emulator_kit_b_mock import READ, WAKE, advance, ask
from tests.test_jacdac_emulator_wire_mock import rig  # noqa: F401  (fixture)

from emulator_core import Emulator  # isort: skip  # noqa: E402

BUTTON, ENCODER, LED, REFLECTED = 0x1473A263, 0x10FA29C9, 0x1609D4F0, 0x126C4CB2


@pytest.mark.parametrize(
    ("kind", "services", "product"),
    [
        ("dial", (BUTTON, ENCODER), 932148851),
        ("touch", (BUTTON,), 1064434129),
        ("lights", (LED,), 1054009247),
        ("line", (REFLECTED,) * 3, 1000568338),
    ],
)
def test_services_and_product_of_the_catalog(kind, services, product):
    emu = Emulator()
    ident = plug(emu, kind)
    assert struct.unpack("<%dI" % len(services), emu.due(0)[0][3][4:]) == services
    registers = run(emu, "state " + ident)["registers"]
    assert registers["0:181"] == struct.pack("<I", product).hex()


def test_line_command_sets_each_spot():
    emu = Emulator()
    ident = plug(emu, "line")
    for index in (1, 2, 3):
        ask(emu, ident, index, WAKE, 0, b"\x01")
    run(emu, "line %s 0 50 100" % ident, 200)
    assert [ask(emu, ident, i, READ, 200) for i in (1, 2, 3)] == [
        [b"\x00\x00"],
        [b"\x00\x80"],
        [b"\xff\xff"],
    ]


def test_wrong_line_commands_are_errors():
    emu = Emulator()
    ident, light = plug(emu, "line"), plug(emu, "light")
    for command in (
        "line %s 0 50" % ident,
        "line %s 0 50 101" % ident,
        "line %s 0 nan 10" % ident,
        "line %s 0 50 100" % light,
        "level %s 50" % ident,
        "turn %s 1" % ident,
        "click %s" % ident,
    ):
        assert emu.execute(command, 0).startswith("ERR "), command


def test_dial_with_the_rotary_button_class(rig):  # noqa: F811
    ident = rig.plug("dial")
    rig.discover()
    dial = rig.jd.RotaryButton()
    assert dial.position() == 0
    rig.cmd("turn %s -7" % ident)
    advance(rig, 60)
    assert dial.position() == -7
    rig.cmd("click %s 3" % ident)
    advance(rig, 600)
    assert dial.get_presses() == 3
    assert dial.was_pressed()
    rig.cmd("press " + ident)
    advance(rig, 60)
    assert dial.is_pressed()


def test_touch_sensor_with_the_keycap_class(rig):  # noqa: F811
    dial, touch = rig.plug("dial"), rig.plug("touch")
    rig.discover()
    key = rig.jd.KeycapButton()
    assert key.device_id() == touch  # never the button of the Dial
    rig.cmd("click %s 2" % touch)
    rig.cmd("click %s 5" % dial)
    advance(rig, 800)
    assert key.get_presses() == 2


def test_led_lights_with_the_ring_class(rig):  # noqa: F811
    ident = rig.plug("lights")
    rig.discover()
    ring = rig.jd.RgbRing()
    assert ring.num_pixels() == 8
    ring.fill((255, 0, 10))
    ring.set_brightness(20)
    registers = rig.cmd("state " + ident)["registers"]
    assert registers["1:002"] == "ff000a" * 8
    assert registers["1:180"] == registers["1:001"] == "33"


def test_line_sensor_class(rig):  # noqa: F811
    ident = rig.plug("line")
    rig.cmd("line %s 90 5 80" % ident)
    rig.discover()
    sensor = rig.jd.LineSensor()
    assert sensor.read() == pytest.approx((90, 5, 80), abs=0.01)
    assert [sensor.is_bright(spot) for spot in (1, 2, 3)] == [True, False, True]
    advance(rig, 1200)
    rig.cmd("restart " + ident)
    advance(rig, 50)
    assert sensor.read() == pytest.approx((90, 5, 80), abs=0.01)
    rig.cmd("unplug " + ident)
    advance(rig, 2500)
    assert all(math.isnan(value) for value in sensor.read())


def test_the_four_kinds_are_named(rig):  # noqa: F811
    for kind in ("dial", "touch", "lights", "line"):
        rig.plug(kind)
    rig.discover()
    assert sorted(name for _, name in rig.jd.devices()) == [
        "Dial Button",
        "LED Lights",
        "Line Sensor",
        "Touch Sensor",
    ]
