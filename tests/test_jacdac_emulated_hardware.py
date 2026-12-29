"""Scenarios of lib/jacdac against the Jacdac module emulator.

Two boards are wired Jacdac to Jacdac (see tests/jacdac_emulator/README.md). The tested
board, a STeaMi or another one, runs the sources of lib/jacdac mounted with mpremote, or the
library installed on it (tests/runner/jacdac_board.py). The second board, a STeaMi, runs the
emulator, which plays KittenBot kit A modules; the PC drives it with text commands.

Run: make test-jacdac-emulated PORT=<tested board> EMULATOR_PORT=<emulator board>
or: python -m pytest tests/test_jacdac_emulated_hardware.py --port P --emulator-port E -v -s

The whole file is skipped unless both --port and --emulator-port are given.

Limits (design: docs/superpowers/specs/2026-12-18-jacdac-emulator-design.md, "Non-goals"):

- The emulator follows the Jacdac specification, not the KittenBot firmware. The real modules
  restart under board traffic (micropython-steami-lib#784); the emulator does not.
- These scenarios do NOT replace tests/test_jacdac_hardware.py and the bench protocol of #784:
  a run on real modules stays required before each release of lib/jacdac.
- They check behaviour, not speed: the waits are generous (hundreds of ms).

Handshake: every mpremote run soft resets the tested board, and its startup time varies. A
board script prints "SYNC <name>" once its objects are bound and subscribed. The test sends
the emulator its actions when it sees that line (delays between actions go through `after`),
and the script then waits a fixed time before it checks. A reading made after a `level` waits
more than 50 ms, because `Bus.get` reuses a reply younger than 50 ms (micropython-steami-lib#785).

The last scenarios (restarts announced late, or twice with the same counter) need an emulator
of protocol 6: they ask the emulator and skip, saying why, when it cannot play them. Each
prints the numbers it judges on a line that starts with "RAW", and fails with "scenario not
played" when the timing did not give the sequence it is about.
"""

import itertools
import json
import time

import pytest

from tests.runner.jacdac_board import JacdacBoard
from tests.runner.jacdac_emulator import EmulatorError

LIGHT_LEVEL = 0x17DC9A1C
LED = 0x1609D4F0
BUTTON = 0x1473A263
ROTARY = 0x10FA29C9
POTENTIOMETER = 0x1F274746
MAGNETIC_FIELD_LEVEL = 0x12FE180F

TOLERANCE = 0.5  # percentage points (slider and light), strength points (magnet)

pytestmark = pytest.mark.hardware


# -- fixtures and helpers -----------------------------------------------------------------


_LINE_CHECK = {}  # "foreign": ids found on the line, once per session (None: line is clean)

LINE_SCAN = (
    "import jacdac\n"
    "from time import sleep_ms\n"
    "bus = jacdac.get_bus()\n"
    "sleep_ms(1200)\n"
    "result = [d.id.hex() for d in bus.devices()]\n"
)


def check_line_is_clean(bridge):
    """Fail if a module other than the emulator's is on the line (the emulator is empty).

    Run once per session, right after the first `emu.reset()`: scripts pick the emulated
    modules by id, but a foreign module still changes discovery and the sharing of the ring
    current.
    """
    if "foreign" not in _LINE_CHECK:
        result, _ = run(bridge, LINE_SCAN)
        _LINE_CHECK["foreign"] = sorted(i for i in result if not i.startswith("ee")) or None
    foreign = _LINE_CHECK["foreign"]
    if foreign:
        pytest.fail(
            f"foreign Jacdac device(s) on the line: {', '.join(foreign)}. Unplug every Jacdac "
            "module except the emulator cable (see tests/jacdac_emulator/README.md)."
        )


@pytest.fixture
def emu(request, jacdac_emulator):
    """The started emulator with nothing plugged; the file needs both ports."""
    if not request.config.getoption("--port"):
        pytest.skip("needs --port (the tested board)")
    jacdac_emulator.reset()
    return jacdac_emulator


@pytest.fixture
def bridge(request, emu):
    board = JacdacBoard.from_options(request.config)
    check_line_is_clean(board)  # the emulator is reset and empty here
    return board


def run(bridge, script, on_sync=None):
    """Run `script` on the tested board; call `on_sync[name]()` on each "SYNC <name>" line.

    Returns (result, lines): the decoded `result` of the script and every line it printed.
    Fails if a handler of `on_sync` never ran: its emulator actions were never sent.
    """
    handlers = on_sync or {}
    lines = []
    seen = set()

    def on_line(line):
        lines.append(line)
        if line.startswith("SYNC "):
            name = line[5:].strip()
            seen.add(name)
            handler = handlers.get(name)
            if handler is not None:
                handler()

    result = bridge.stream(script, on_line)
    for line in lines:
        print(line)
    missing = sorted(set(handlers) - seen)
    assert not missing, f"the board script never printed SYNC {missing}; lines: {lines}"
    return result, lines


def plug_or_skip(emu, kind):
    """Plug a module; skip the test if the emulator does not play its kind.

    Asked by kind, not by protocol number: the two emulators do not get the kinds in the same
    order.
    """
    try:
        return emu.plug(kind)
    except EmulatorError as err:
        if str(err) == f"unknown kind {kind}":
            pytest.skip(f"this emulator does not play the kind {kind}")
        raise


def settle(plugged_at):
    """Wait until 1 s after a `plug`: the module has announced twice."""
    wait = plugged_at + 1.0 - time.monotonic()
    if wait > 0:
        time.sleep(wait)


def restart_after_settling(emu, device_id, plugged_at, late_ms=None):
    """Restart a module at least 1 s after its `plug` (two announces).

    The emulator refuses a restart the library could not see, until the module announced a
    restart counter above 1 (once, since protocol 6); one retry covers a slow start.
    `late_ms`: the first announce of the restart leaves that many ms later.
    """
    settle(plugged_at)
    try:
        emu.restart(device_id, late_ms)
    except EmulatorError:
        time.sleep(0.6)
        emu.restart(device_id, late_ms)


def register(state, index, reg):
    return state["registers"]["%d:%03x" % (index, reg)]


# -- scenarios ----------------------------------------------------------------------------


def test_discovery_names_the_six_modules_hardware(emu, bridge):
    ids = {
        kind: emu.plug(kind) for kind in ("keycap", "rotary", "slider", "light", "magnet", "ring")
    }
    script = (
        "import jacdac\n"
        "from time import sleep_ms\n"
        "bus = jacdac.get_bus()\n"
        "sleep_ms(1000)\n"  # two more announces each: one lost announce does not fail the test
        "classes = {d.id.hex(): list(d.services) for d in bus.devices()}\n"
        "named = jacdac.devices()\n"
        "result = {'classes': classes, 'named': named}\n"
    )
    result, _ = run(bridge, script)
    expected_classes = {
        ids["keycap"]: [BUTTON],
        ids["rotary"]: [ROTARY, BUTTON],
        ids["slider"]: [POTENTIOMETER],
        ids["light"]: [LIGHT_LEVEL],
        ids["magnet"]: [MAGNETIC_FIELD_LEVEL],
        ids["ring"]: [LED],
    }
    assert result["classes"] == expected_classes
    expected_names = {
        ids["keycap"]: "Keycap Button",
        ids["rotary"]: "Rotary Button",
        ids["slider"]: "Slider",
        ids["light"]: "Light Sensor",
        ids["magnet"]: "Magnet Sensor",
        ids["ring"]: "RGB Ring",
    }
    assert dict(result["named"]) == expected_names


def test_keycap_press_count_and_hold_hardware(emu, bridge):
    key = emu.plug("keycap")
    script = (
        "from time import sleep_ms\n"
        "from jacdac import KeycapButton\n"
        "button = KeycapButton()\n"
        "button.is_connected()\n"
        "print('SYNC click')\n"
        "sleep_ms(1000)\n"
        "first = button.was_pressed()\n"
        "again = button.was_pressed()\n"
        "button.get_presses()\n"
        "print('SYNC three')\n"
        "sleep_ms(1200)\n"
        "three = button.get_presses()\n"
        "button.was_released()\n"  # the clicks' releases are not the hold's
        "print('SYNC hold')\n"
        "sleep_ms(1300)\n"  # two hold events (0x81), neither a press nor a release
        "held = button.is_pressed()\n"
        "early = button.was_released()\n"
        "print('SYNC release')\n"
        "sleep_ms(500)\n"
        "result = {'first': first, 'again': again, 'three': three, 'held': held,\n"
        "          'early': early, 'presses': button.get_presses(),\n"
        "          'after': button.is_pressed(), 'released': button.was_released()}\n"
    )
    result, _ = run(
        bridge,
        script,
        {
            "click": lambda: emu.click(key),
            "three": lambda: emu.click(key, 3),
            "hold": lambda: emu.press(key),
            "release": lambda: emu.release(key),
        },
    )
    assert result == {
        "first": True,
        "again": False,
        "three": 3,
        "held": True,
        "early": False,
        "presses": 1,
        "after": False,
        "released": True,
    }


def test_rotary_position_and_push_button_hardware(emu, bridge):
    knob = emu.plug("rotary")
    script = (
        "from time import sleep_ms\n"
        "from jacdac import RotaryButton\n"
        "knob = RotaryButton()\n"
        "start = knob.position()\n"
        "print('SYNC turn')\n"
        "sleep_ms(1000)\n"
        "turned = knob.position()\n"
        "print('SYNC click')\n"
        "sleep_ms(1000)\n"
        "result = {'start': start, 'turned': turned, 'presses': knob.get_presses(),\n"
        "          'released': knob.was_released()}\n"
    )

    def turn():
        emu.turn(knob, 3)
        assert emu.turn(knob, -1) == 2

    result, _ = run(bridge, script, {"turn": turn, "click": lambda: emu.click(knob)})
    assert result == {"start": 0, "turned": 2, "presses": 1, "released": True}


def test_slider_and_light_readings_hardware(emu, bridge):
    slider = emu.plug("slider")
    light = emu.plug("light")
    script = (
        "from time import sleep_ms\n"
        "from jacdac import LightSensor, Slider\n"
        "slider = Slider()\n"
        "sensor = LightSensor()\n"
        "slider.is_connected()\n"
        "sensor.is_connected()\n"
        "print('SYNC first')\n"
        "sleep_ms(1000)\n"
        "first = [slider.position(), sensor.light_level()]\n"
        "print('SYNC second')\n"
        "sleep_ms(1000)\n"
        "second = [slider.position(), sensor.light_level()]\n"
        "result = [first, second]\n"
    )

    def first():
        emu.level(slider, 37)
        emu.level(light, 62)

    def second():
        emu.level(slider, 100)
        emu.level(light, 5)

    result, _ = run(bridge, script, {"first": first, "second": second})
    (slider_1, light_1), (slider_2, light_2) = result
    assert slider_1 == pytest.approx(37, abs=TOLERANCE)
    assert light_1 == pytest.approx(62, abs=TOLERANCE)
    assert slider_2 == pytest.approx(100, abs=TOLERANCE)
    assert light_2 == pytest.approx(5, abs=TOLERANCE)


def test_magnet_events_and_strength_hardware(emu, bridge):
    magnet = emu.plug("magnet")
    script = (
        "from time import sleep_ms\n"
        "from jacdac import MagnetSensor\n"
        "sensor = MagnetSensor()\n"
        "sensor.is_connected()\n"
        "print('SYNC in')\n"
        "sleep_ms(1000)\n"
        "came = [sensor.is_detected(), sensor.was_detected(), sensor.strength()]\n"
        "print('SYNC out')\n"
        "sleep_ms(1000)\n"
        "went = [sensor.is_detected(), sensor.was_detected(), sensor.strength()]\n"
        "print('SYNC level')\n"
        "sleep_ms(1000)\n"
        "result = [came, went, sensor.strength()]\n"
    )
    result, _ = run(
        bridge,
        script,
        {
            "in": lambda: emu.magnet(magnet, True),
            "out": lambda: emu.magnet(magnet, False),
            "level": lambda: emu.level(magnet, -30),  # the other pole: the library gives |x|
        },
    )
    came, went, other_pole = result
    assert came[:2] == [True, True]
    assert came[2] == pytest.approx(50, abs=TOLERANCE)
    assert went[:2] == [False, False]
    assert went[2] == pytest.approx(0, abs=TOLERANCE)
    assert other_pole == pytest.approx(30, abs=TOLERANCE)


def test_ring_pixels_brightness_and_power_share_hardware(emu, bridge):
    first = emu.plug("ring")
    second = emu.plug("ring")
    seen = {}
    script = (
        "from time import sleep_ms\n"
        "from jacdac import RgbRing\n"
        "ring = RgbRing(0)\n"
        "try:\n"
        "    ring.fill((0, 0, 255))\n"
        "    sleep_ms(500)\n"
        "    count = ring.num_pixels()\n"
        "    print('SYNC one')\n"
        "    sleep_ms(1000)\n"
        "    other = RgbRing(1)\n"
        "    other.fill((0, 255, 0))\n"
        "    sleep_ms(500)\n"
        "    print('SYNC two')\n"
        "    sleep_ms(1000)\n"
        "    result = count\n"
        "finally:\n"
        "    ring.clear()\n"
        "    try:\n"
        "        other.clear()\n"
        "    except NameError:\n"
        "        pass\n"
        "    sleep_ms(300)\n"
    )

    def one():
        seen["one"] = emu.state(first)

    def two():
        seen["two"] = (emu.state(first), emu.state(second))

    count, _ = run(bridge, script, {"one": one, "two": two})
    assert count == 8
    # One ring: 60 mA for it alone, default brightness 26, all pixels blue.
    assert register(seen["one"], 1, 0x002) == "0000ff" * 8
    assert register(seen["one"], 1, 0x001) == "1a"
    assert register(seen["one"], 1, 0x007) == "3c00"
    # Two rings share the 60 mA: 30 each; the second one is green.
    assert register(seen["two"][0], 1, 0x007) == "1e00"
    assert register(seen["two"][1], 1, 0x007) == "1e00"
    assert register(seen["two"][1], 1, 0x001) == "1a"
    assert register(seen["two"][1], 1, 0x002) == "00ff00" * 8
    # The ring is always switched off at the end.
    for ring_id in (first, second):
        assert register(emu.state(ring_id), 1, 0x002) == "00" * 24


def test_restart_between_two_clicks_counts_both_hardware(emu, bridge):
    key = emu.plug("keycap")
    plugged_at = time.monotonic()
    script = (
        "from time import sleep_ms\n"
        "from jacdac import KeycapButton\n"
        "button = KeycapButton()\n"
        "button.is_connected()\n"
        "print('SYNC click one')\n"
        "sleep_ms(1000)\n"
        "before = button.get_presses()\n"
        "print('SYNC restart')\n"
        "sleep_ms(900)\n"
        "button.is_connected()\n"  # sees the restart, subscribes again
        "sleep_ms(100)\n"
        "print('SYNC click two')\n"
        "sleep_ms(1000)\n"
        "result = [before, button.get_presses()]\n"
    )
    result, _ = run(
        bridge,
        script,
        {
            "click one": lambda: emu.click(key),
            "restart": lambda: restart_after_settling(emu, key, plugged_at),
            "click two": lambda: emu.click(key),
        },
    )
    assert result == [1, 1]  # the event counter starts again: the second click is not dropped


def test_restarted_ring_gets_brightness_and_cap_again_hardware(emu, bridge):
    ring_id = emu.plug("ring")
    plugged_at = time.monotonic()
    seen = {}
    script = (
        "from time import sleep_ms\n"
        "from jacdac import RgbRing\n"
        "ring = RgbRing()\n"
        "try:\n"
        "    ring.fill((255, 0, 0))\n"
        "    sleep_ms(300)\n"
        "    print('SYNC restart')\n"
        "    sleep_ms(900)\n"
        "    result = ring.num_pixels()\n"  # sees the restart, writes its configuration again
        "    sleep_ms(300)\n"
        "    print('SYNC check')\n"
        "    sleep_ms(500)\n"
        "finally:\n"
        "    ring.clear()\n"
        "    sleep_ms(300)\n"
    )

    def check():
        seen["state"] = emu.state(ring_id)

    count, _ = run(
        bridge,
        script,
        {
            "restart": lambda: restart_after_settling(emu, ring_id, plugged_at),
            "check": check,
        },
    )
    assert count == 8
    assert register(seen["state"], 1, 0x001) == "1a"  # brightness written again
    assert register(seen["state"], 1, 0x007) == "3c00"  # and the current cap


def test_unplug_then_replug_hardware(emu, bridge):
    sensor_id = emu.plug("light")
    emu.level(sensor_id, 40)
    script = (
        "from time import sleep_ms\n"
        "from jacdac import LightSensor\n"
        "sensor = LightSensor()\n"
        "bound = sensor.is_connected()\n"
        "print('SYNC unplug')\n"
        "sleep_ms(2800)  # GONE_MS (2000) plus a margin\n"
        "gone = sensor.is_connected()\n"
        "reading = sensor.light_level()\n"
        "print('SYNC replug')\n"
        "sleep_ms(1200)\n"
        "back = sensor.is_connected()\n"
        "result = {'bound': bound, 'gone': gone, 'reading_is_nan': reading != reading,\n"
        "          'back': back, 'level': sensor.light_level()}\n"
    )
    result, lines = run(
        bridge,
        script,
        {"unplug": lambda: emu.unplug(sensor_id), "replug": lambda: emu.replug(sensor_id)},
    )
    assert result["bound"] is True
    assert result["gone"] is False
    assert result["reading_is_nan"] is True
    assert result["back"] is True
    assert result["level"] == pytest.approx(40, abs=TOLERANCE)
    assert any(line.endswith("not on the Jacdac bus (J01)") for line in lines), lines


def test_two_of_a_kind_get_different_ids_hardware(emu, bridge):
    low = emu.plug("keycap")
    high = emu.plug("keycap")
    assert low < high  # the library takes the modules in id order
    script = (
        "import jacdac\n"
        "from time import sleep_ms\n"
        "from jacdac import KeycapButton\n"
        "jacdac.get_bus()\n"
        "sleep_ms(1000)\n"  # two more announces each: one lost announce does not fail the test
        "first = KeycapButton(0)\n"
        "second = KeycapButton(1)\n"
        "result = [first.device_id(), second.device_id()]\n"
    )
    result, lines = run(bridge, script)
    assert result == [low, high]
    assert any(line.endswith("(J02)") for line in lines), lines


def test_choose_binds_the_clicked_one_hardware(emu, bridge):
    emu.plug("keycap")
    clicked = emu.plug("keycap")
    # The sentence of choose() is the sync line: it is printed before the listening starts,
    # so the click goes 600 ms later, on the emulator's clock.
    script = (
        "import jacdac\n"
        "from jacdac import KeycapButton\n"
        "jacdac.get_bus()\n"
        "button = KeycapButton.choose('SYNC choose', timeout_ms=20000)\n"
        "result = [button.is_connected(), button.device_id()]\n"
    )
    result, _ = run(bridge, script, {"choose": lambda: emu.after(600, f"click {clicked}")})
    assert result == [True, clicked]


def test_one_button_is_chosen_again_after_release_hardware(emu, bridge):
    only = emu.plug("keycap")
    # The loop of the README with one button: release() frees it for the next choose().
    # Each click goes 600 ms after the sentence. A choose() that returned sooner would
    # have taken a late copy of the click of the turn before (issue #929).
    script = (
        "import jacdac\n"
        "from time import ticks_ms, ticks_diff\n"
        "from jacdac import KeycapButton\n"
        "bus = jacdac.get_bus()\n"
        "turns = []\n"
        "for turn in range(4):\n"
        "    start = ticks_ms()\n"
        "    button = KeycapButton.choose('SYNC choose', timeout_ms=20000)\n"
        "    turns.append([button.device_id(), ticks_diff(ticks_ms(), start) >= 500])\n"
        "    button.release()\n"
        "result = [turns, len(bus._holders), len(bus._handlers)]\n"
    )
    result, _ = run(bridge, script, {"choose": lambda: emu.after(600, f"click {only}")})
    assert result == [[[only, True]] * 4, 0, 0]


def test_faults_mute_get_gives_nan_until_next_announce_hardware(emu, bridge):
    sensor_id = emu.plug("light")
    emu.level(sensor_id, 40)
    script = (
        "import jacdac\n"
        "from time import sleep_ms\n"
        "from jacdac import LightSensor\n"
        "sensor = LightSensor()\n"
        "normal = sensor.light_level()\n"
        "bus = jacdac.get_bus()\n"
        "print('SYNC mute')\n"
        "sleep_ms(300)\n"
        "silent = sensor.light_level()\n"
        "dev = [d for d in bus.devices() if d.id == bytes.fromhex(%r)][0]\n"
        "marked = dev.mute\n"
        "print('SYNC normal')\n"
        "sleep_ms(1000)\n"  # two announces
        "unmarked = not dev.mute\n"
        "result = {'normal': normal, 'silent_is_nan': silent != silent, 'marked': marked,\n"
        "          'unmarked': unmarked, 'back': sensor.light_level()}\n"
    ) % (sensor_id,)
    result, _ = run(
        bridge,
        script,
        {
            "mute": lambda: emu.mute(sensor_id, "get"),
            "normal": lambda: emu.mute(sensor_id, "none"),
        },
    )
    assert result["normal"] == pytest.approx(40, abs=TOLERANCE)
    assert result["silent_is_nan"] is True
    assert result["marked"] is True
    assert result["unmarked"] is True
    assert result["back"] == pytest.approx(40, abs=TOLERANCE)


def test_faults_mute_ack_makes_set_fail_hardware(emu, bridge):
    ring_id = emu.plug("ring")
    script = (
        "import jacdac\n"
        "from time import sleep_ms\n"
        "from jacdac import RgbRing\n"
        "ring = RgbRing()\n"
        "try:\n"
        "    ring.num_pixels()\n"  # bound and configured
        "    bus = jacdac.get_bus()\n"
        f"    dev = [d for d in bus.devices() if d.id == bytes.fromhex('{ring_id}')][0]\n"
        "    index = dev.index_of(0x1609D4F0)\n"
        "    print('SYNC mute')\n"
        "    sleep_ms(300)\n"
        "    failed = bus.set(dev, index, 0x01, bytes([100]))\n"
        "    marked = dev.mute\n"
        "    print('SYNC normal')\n"
        "    sleep_ms(1000)\n"
        "    result = {'failed': failed, 'marked': marked, 'again': bus.set(dev, index, 0x01, bytes([26]))}\n"
        "finally:\n"
        "    ring.clear()\n"
        "    sleep_ms(300)\n"
    )
    result, _ = run(
        bridge,
        script,
        {
            "mute": lambda: emu.mute(ring_id, "ack"),
            "normal": lambda: emu.mute(ring_id, "none"),
        },
    )
    assert result == {"failed": False, "marked": True, "again": True}


def test_identify_reaches_the_module_hardware(emu, bridge):
    key = emu.plug("keycap")
    script = (
        "from time import sleep_ms\n"
        "from jacdac import KeycapButton\n"
        "button = KeycapButton()\n"
        "button.identify()\n"
        "sleep_ms(300)\n"
        "result = True\n"
    )
    run(bridge, script)
    commands = emu.state(key)["commands"]
    assert [0, 0x81, ""] in commands, commands  # CONTROL service, identify, no payload


def test_traffic_of_a_reading_loop_is_printed_hardware(emu, bridge):
    knob = emu.plug("rotary")
    stats = {}
    script = (
        "from time import sleep_ms\n"
        "from jacdac import RotaryButton\n"
        "knob = RotaryButton()\n"
        "knob.is_connected()\n"
        "print('SYNC start')\n"
        "sleep_ms(300)\n"
        "for _ in range(20):\n"
        "    knob.position()\n"
        "    sleep_ms(60)\n"  # over 50 ms: no reply reused
        "print('SYNC end')\n"
        "sleep_ms(300)\n"
        "result = True\n"
    )
    run(
        bridge,
        script,
        {"start": emu.stats, "end": lambda: stats.update(emu.stats())},
    )
    # No assertion on the rate: it depends on the fix of micropython-steami-lib#784.
    print(f"Traffic seen by the emulator during 20 position() calls ({knob}): {stats}")
    assert stats.get("gets", 0) > 0, f"the emulator saw no get: {stats}"


def test_frame_shape_of_a_reading_loop_hardware(emu, bridge):
    if not emu.capabilities.get("physical"):
        pytest.skip("the emulator does not check the physical layer")
    emu.plug("rotary")
    before = {}
    answer = {}
    script = (
        "from time import sleep_ms\n"
        "from jacdac import RotaryButton\n"
        "knob = RotaryButton()\n"
        "knob.is_connected()\n"
        "print('SYNC start')\n"
        "sleep_ms(300)\n"
        "for _ in range(20):\n"
        "    knob.position()\n"
        "    sleep_ms(60)\n"
        "print('SYNC end')\n"
        "sleep_ms(300)\n"
        "result = True\n"
    )
    emu.physical("on")
    try:
        # Reading clears the counters. "start" reads what came before the loop (soft reset,
        # imports, first announces): printed, and only `lost_samples` is asserted, a sampler
        # fault whatever the traffic; the other counters of that part are outside the measured
        # reading loop. "end" reads the 20 reads of the loop.
        run(
            bridge,
            script,
            {
                "start": lambda: before.update(emu.physical()),
                "end": lambda: answer.update(emu.physical()),
            },
        )
    finally:
        emu.physical("off")
    # The out-of-spec counters and `last` are printed, not asserted: the frames of MicroPython
    # sit outside the spec windows, as the KittenBot modules' do (micropython-steami-lib#784).
    print(f"PHYSICAL start {json.dumps(before)}")
    print(f"PHYSICAL {json.dumps(answer)}")
    assert before.get("lost_samples") == 0, f"samples lost before the loop: {before}"
    assert answer.get("frames", 0) > 0, f"the emulator measured no frame: {answer}"
    for key in ("unmeasured", "lost_samples", "dropped", "would_panic"):
        assert answer.get(key) == 0, f"{key} is not 0: {answer}"


def test_kit_b_modules_hardware(emu, bridge):
    if emu.capabilities.get("protocol", 2) < 2:  # {} for the MicroPython emulator
        pytest.skip("this emulator does not play the modules of the kit B")
    kinds = ("power", "env", "accelerometer", "relay", "haptic", "servo", "strip")
    ids = {kind: emu.plug(kind) for kind in kinds}
    emu.climate(ids["env"], 26.5, 85)
    emu.force(ids["accelerometer"], -1, 0.5, 0.25)
    script = (
        "from time import sleep_ms\n"
        "from jacdac import (Accelerometer, EnvSensor, Haptic, PowerModule, Relay, RgbStrip,\n"
        "    Servo)\n"
        "env, acc, relay, power = EnvSensor(), Accelerometer(), Relay(), PowerModule()\n"
        "climate = env.temperature(), env.humidity()\n"
        "forces = acc.read()\n"
        "acc.was_gesture('shake'), power.was_overloaded()\n"
        "relay.on()\n"
        "closed = relay.is_on()\n"
        "Haptic().vibrate(400)\n"
        "Servo(output=1).set_angle(45)\n"
        "Servo(output=2).set_angle(-30)\n"
        "strip = RgbStrip(length=30)\n"
        "strip.fill((1, 2, 3))\n"
        "print('SYNC act')\n"
        "sleep_ms(1500)\n"
        "result = {'climate': climate, 'forces': forces, 'closed': closed,\n"
        "    'shake': acc.was_gesture('shake'), 'status': power.status(),\n"
        "    'overloaded': power.was_overloaded()}\n"
    )

    def act():
        assert emu.gesture(ids["accelerometer"], "shake")
        emu.power(ids["power"], "overload")

    result, lines = run(bridge, script, {"act": act})
    assert result["climate"] == pytest.approx([26.5, 85], abs=0.01)
    assert result["forces"] == pytest.approx([-1, 0.5, 0.25], abs=0.001)
    assert result["closed"] and result["shake"] and result["overloaded"]
    assert result["status"] == "OVERLOAD"
    assert not [line for line in lines if "J05" in line]
    assert register(emu.state(ids["relay"]), 1, 0x001) == "01"
    assert emu.state(ids["haptic"])["commands"] == [[1, 0x80, "32ff"]]
    servo = emu.state(ids["servo"])
    assert [register(servo, i, 0x002) for i in (1, 2)] == ["00002d00", "00000000"]
    assert [register(servo, i, 0x001) for i in (1, 2)] == ["01", "01"]
    assert emu.state(ids["strip"])["pixels"] == "010203" * 30


def test_climate_action_kit_sensors_hardware(emu, bridge):
    kinds = ("moisture", "solar", "sonar")
    moisture, solar, sonar = (plug_or_skip(emu, kind) for kind in kinds)
    emu.level(moisture, 42)
    emu.level(solar, 80)
    emu.distance(sonar, 150)
    script = (
        "from jacdac import MoistureSensor, SolarSensor, SonarSensor\n"
        "result = [MoistureSensor().moisture(), SolarSensor().light_level(),\n"
        "    SonarSensor().distance()]\n"
    )
    result, _ = run(bridge, script)
    assert result == pytest.approx([42, 80, 150], abs=0.01)


def test_ph_sensor_hardware(emu, bridge):
    sensor = plug_or_skip(emu, "ph")
    emu.ph(sensor, 6.5)
    result, _ = run(bridge, "from jacdac import PhSensor\nresult = PhSensor().ph()\n")
    assert result == pytest.approx(6.5, abs=0.001)


def test_climate_action_kit_other_modules_hardware(emu, bridge):
    kinds = ("dial", "touch", "lights", "line")
    dial, touch, lights, line = (plug_or_skip(emu, kind) for kind in kinds)
    emu.line(line, 90, 5, 80)
    script = (
        "from time import sleep_ms\n"
        "from jacdac import KeycapButton, LineSensor, RgbRing, RotaryButton\n"
        "dial, touch, ring, line = RotaryButton(), KeycapButton(), RgbRing(), LineSensor()\n"
        "ring.fill((1, 2, 3))\n"
        "result = [dial.position(), touch.is_connected(), ring.num_pixels(), line.read()]\n"
        "print('SYNC gestures')\n"
        "sleep_ms(2000)\n"
        "result += [dial.position(), dial.get_presses(), touch.get_presses()]\n"
        "result.append([line.is_bright(spot) for spot in (1, 2, 3)])\n"
    )

    def gestures():
        emu.turn(dial, -7)
        emu.click(dial, 2)
        emu.click(touch, 3)

    result, _ = run(bridge, script, {"gestures": gestures})
    assert result[:3] == [0, True, 8]
    assert list(result[3]) == [100, 0, 100]  # the module tells dark or bright only
    assert result[4:] == [-7, 2, 3, [True, False, True]]
    assert register(emu.state(lights), 1, 0x002) == "010203" * 8


def test_ultrasonic_sensor_hardware(emu, bridge):
    ident = plug_or_skip(emu, "ultrasonic")
    emu.distance(ident, 87.5)
    script = (
        "from time import sleep_ms\n"
        "from jacdac import UltrasonicSensor\n"
        "sensor = UltrasonicSensor()\n"
        "result = [sensor.distance()]\n"
        "print('SYNC unplug')\n"
        "sleep_ms(3000)\n"
        "result.append(sensor.distance() != sensor.distance())\n"
        "print('SYNC replug')\n"
        "sleep_ms(1500)\n"
        "result.append(sensor.distance())\n"
    )
    actions = {
        "unplug": lambda: emu.unplug(ident),
        "replug": lambda: emu.replug(ident, cold=True),
    }
    result, _ = run(bridge, script, actions)
    assert result[1] is True
    assert [result[0], result[2]] == pytest.approx([87.5, 87.5], abs=0.01)


# -- restarts announced late, or twice with the same counter ------------------------------

NOBODY = "0000000000000000"  # no module has this id: a command for it changes nothing
BLUE = "0000ff" * 8
ANGLE_45 = "00002d00"
LATE_MS = 500  # between a restart and its first announce
READ_LATE_MS = 1000  # the same for a sensor read every 100 ms: four readings are asked first
SECOND_MS = 400  # between two restarts: before the second announce of the first, at 523 ms
CLICK_MS = 50  # between a restart and a click asked right after it
CLICK_LASTS_MS = 50  # between the press and the release of a click
LOGGED = 200  # announces kept for each device by the board script

# First lines of a board script that needs the announces as the library read them.
# `announces()` gives {id: [counters, how many times the library took it for restarted]}.
# It wraps `bus._announce` and calls nothing else of the library.
SPY = (
    "import jacdac\n"
    "bus = jacdac.get_bus()\n"
    "seen = {}\n"
    "def _spy(device_id, payload, _announce=bus._announce, _devices=bus._devices):\n"
    "    before = _devices.get(device_id)\n"
    "    _announce(device_id, payload)\n"
    "    log = seen.get(device_id)\n"
    "    if log is None:\n"
    "        log = seen[device_id] = [bytearray(%d), 0, 0]\n"
    "    if log[1] < %d:\n"
    "        log[0][log[1]] = payload[0] & 15\n"
    "        log[1] += 1\n"
    "    if before is not None and _devices.get(device_id) is not before:\n"
    "        log[2] += 1\n"
    "bus._announce = _spy\n"
    "def announces():\n"
    "    return {k.hex(): [list(v[0][:v[1]]), v[2]] for k, v in seen.items()}\n"
) % (LOGGED, LOGGED)


def show(title, **numbers):
    print("RAW %s: %s" % (title, json.dumps(numbers, sort_keys=True)))


def need_late_announce(emu):
    """Skip unless the emulator has `restart <id> <ms>`.

    Asked for a module that does not exist, so nothing changes: with the delay the emulator
    answers "unknown module", without it "wrong number of arguments".
    """
    try:
        emu.restart(NOBODY, 0)
    except EmulatorError as err:
        if str(err).startswith("unknown module"):
            return
        pytest.skip(
            f"this emulator has no `restart <id> <ms>` ({err}): it announces a restart at "
            "once, before any event or reading"
        )
    pytest.fail(f"the emulator restarted a module that does not exist ({NOBODY})")


def need_second_restart(emu):
    """Skip unless the emulator restarts a module that has announced the counter 1 only.

    Tried on a Keycap, then the emulator is emptied: the ids of the scenario stay the same.
    """
    key = emu.plug("keycap")
    time.sleep(0.2)  # its first announce has left
    try:
        emu.restart(key)
    except EmulatorError as err:
        pytest.skip(
            f"this emulator does not restart a module that announced the counter 1 only "
            f"({err}): it cannot announce the counter 1 twice"
        )
    finally:
        emu.reset()


def restart_twice(emu, device_id, plugged_at):
    """Restart a module, and again SECOND_MS later: it announces the counter 1 twice.

    The second restart is sent first, with its delay: the time the serial link takes for the
    next command then brings the two restarts closer, where it would push the second one
    past the announce of the counter 2, 523 ms after the first.
    """
    settle(plugged_at)
    emu.after(SECOND_MS, f"restart {device_id}")
    emu.restart(device_id)


def twice_the_same(counters):
    """How many times the counter 1 was read twice in a row."""
    return sum(1 for a, b in itertools.pairwise(counters) if a == b == 1)


def test_press_before_the_announce_of_a_restart_counts_hardware(emu, bridge):
    """One click is heard, the button restarts, counts its events from 1 again and tells a
    click LATE_MS before its announce. Expected: one press, and one release.

    Failed on the library before micropython-steami-lib#984 (v0.93.13), with 0 press: the press
    bears the counter 1, behind the counter 2 of the release heard before the restart, and was
    dropped as a late copy (issue #973).
    """
    need_late_announce(emu)
    key = emu.plug("keycap")
    plugged_at = time.monotonic()
    seen = {}
    script = SPY + (
        "from time import sleep_ms\n"
        "from jacdac import KeycapButton\n"
        "button = KeycapButton()\n"
        "button.is_connected()\n"
        "print('SYNC click')\n"
        "sleep_ms(1200)\n"
        "before = button.get_presses()\n"
        "button.was_released()\n"
        "print('SYNC restart')\n"
        "sleep_ms(2000)\n"
        "result = {'before': before, 'presses': button.get_presses(),\n"
        "          'released': button.was_released(), 'announces': announces()}\n"
    )

    def restart():
        restart_after_settling(emu, key, plugged_at, LATE_MS)
        emu.click(key)
        time.sleep(0.2)  # the press and its release have left, the announce has not
        seen["announced"] = emu.state(key)["restarts"]

    result, _ = run(bridge, script, {"click": lambda: emu.click(key), "restart": restart})
    counters, replaced = result["announces"][key]
    show(
        "press before the announce",
        before=result["before"],
        presses=result["presses"],
        released=result["released"],
        counters=counters,
        replaced=replaced,
        announced_200_ms_after_the_press=seen["announced"],
    )
    assert seen["announced"] == 0, "scenario not played: the announce left before the press"
    assert replaced == 1, f"scenario not played: {replaced} restart(s) seen by the library"
    assert result["before"] == 1
    assert result["presses"] == 1
    assert result["released"] is True


def test_press_after_a_second_restart_with_the_same_counter_hardware(emu, bridge):
    """A click is heard, the button restarts, tells a click, restarts again SECOND_MS at most
    after the first restart and announces the counter 1 a second time, then tells another click,
    whose events count from 1 again. Expected: 2 presses since the first restart.

    Failed on the library before micropython-steami-lib#984 (v0.93.13), with 1 press: it did
    not see the second restart, and dropped the last click as late copies (issue #973). Since
    #984 the press is counted by its 200 ms rule; since #985 (v0.93.14) the restart is seen too
    (`replaced` 2 on the RAW line, 1 before).
    """
    need_second_restart(emu)
    key = emu.plug("keycap")
    plugged_at = time.monotonic()
    seen = {}
    script = SPY + (
        "from time import sleep_ms\n"
        "from jacdac import KeycapButton\n"
        "button = KeycapButton()\n"
        "button.is_connected()\n"
        "print('SYNC click')\n"
        "sleep_ms(1200)\n"
        "before = button.get_presses()\n"
        "print('SYNC restart')\n"
        "sleep_ms(2500)\n"
        "result = {'before': before, 'presses': button.get_presses(), 'announces': announces()}\n"
    )

    def restart():  # sent from the last action to the first, as in restart_twice()
        settle(plugged_at)
        emu.after(SECOND_MS + 350, f"click {key}")
        began = time.monotonic()
        restart_twice(emu, key, plugged_at)
        emu.after(CLICK_MS, f"click {key}")
        seen["took_ms"] = round((time.monotonic() - began) * 1000)

    result, _ = run(bridge, script, {"click": lambda: emu.click(key), "restart": restart})
    counters, replaced = result["announces"][key]
    show(
        "press after a second restart with the same counter",
        before=result["before"],
        presses=result["presses"],
        counters=counters,
        replaced=replaced,
        commands_took_ms=seen["took_ms"],
    )
    assert twice_the_same(counters) == 1, f"scenario not played: counters read {counters}"
    assert seen["took_ms"] + CLICK_MS + CLICK_LASTS_MS < SECOND_MS, (
        f"scenario not played: the commands took {seen['took_ms']} ms, the first click may "
        "have come after the second restart"
    )
    assert result["before"] == 1
    assert result["presses"] == 2


def test_ring_lit_again_after_a_second_restart_with_the_same_counter_hardware(emu, bridge):
    """A ring lit by fill(), two restarts SECOND_MS apart, and no other call for 6.5 s.
    Expected: the ring has its brightness (1a), its cap (3c00) and its blue image again,
    written by the bus itself.

    Failed on the library before micropython-steami-lib#985 (v0.93.14): the second restart
    announces the counter 1 again, the ring kept the registers of a module that has just
    started (brightness 64, cap 4b00, image all 00).
    """
    need_second_restart(emu)
    ring_id = emu.plug("ring")
    plugged_at = time.monotonic()
    seen = {}
    script = SPY + (
        "from time import sleep_ms\n"
        "from jacdac import RgbRing\n"
        "ring = RgbRing()\n"
        "try:\n"
        "    ring.fill((0, 0, 255))\n"
        "    sleep_ms(300)\n"
        "    print('SYNC restarts')\n"
        "    sleep_ms(6500)\n"  # no call: the second image leaves 2 s after the first one
        "    print('SYNC check')\n"
        "    sleep_ms(800)\n"
        "    result = announces()\n"
        "finally:\n"
        "    ring.clear()\n"
        "    sleep_ms(300)\n"
    )

    def restarts():
        seen["lit"] = emu.state(ring_id)  # also empties the list of writes
        restart_twice(emu, ring_id, plugged_at)

    def check():
        seen["state"] = emu.state(ring_id)

    result, _ = run(bridge, script, {"restarts": restarts, "check": check})
    counters, replaced = result[ring_id]
    after = [register(seen["state"], 1, reg) for reg in (0x001, 0x007, 0x002)]
    show(
        "ring after a second restart with the same counter",
        counters=counters,
        replaced=replaced,
        registers_after=after,
        writes_since_the_first_restart=seen["state"]["writes"],
        dropped=seen["state"]["dropped"],
    )
    assert register(seen["lit"], 1, 0x002) == BLUE
    assert twice_the_same(counters) == 1, f"scenario not played: counters read {counters}"
    assert after == ["1a", "3c00", BLUE]


def test_servo_set_again_after_a_second_restart_with_the_same_counter_hardware(emu, bridge):
    """A servo at 45 degrees, two restarts SECOND_MS apart, and no other call for 6.5 s.
    Expected: the module has its angle (00002d00) then its power (01) again, in that order,
    written by the bus itself.

    Failed on the library before micropython-steami-lib#985 (v0.93.14): angle 00000000 and
    power 00, the output stayed off.
    """
    need_second_restart(emu)
    plug_or_skip(emu, "power")  # no J05 hint
    servo_id = plug_or_skip(emu, "servo")
    plugged_at = time.monotonic()
    seen = {}
    script = SPY + (
        "from time import sleep_ms\n"
        "from jacdac import Servo\n"
        "servo = Servo(output=1)\n"
        "servo.set_angle(45)\n"
        "sleep_ms(300)\n"
        "print('SYNC restarts')\n"
        "sleep_ms(6500)\n"
        "print('SYNC check')\n"
        "sleep_ms(800)\n"
        "result = announces()\n"
    )

    def restarts():
        seen["set"] = emu.state(servo_id)
        restart_twice(emu, servo_id, plugged_at)

    def check():
        seen["state"] = emu.state(servo_id)

    result, _ = run(bridge, script, {"restarts": restarts, "check": check})
    counters, replaced = result[servo_id]
    writes = seen["state"]["writes"]
    after = [register(seen["state"], 1, reg) for reg in (0x002, 0x001)]
    show(
        "servo after a second restart with the same counter",
        counters=counters,
        replaced=replaced,
        registers_after=after,
        writes_since_the_first_restart=writes,
        dropped=seen["state"]["dropped"],
    )
    assert [register(seen["set"], 1, reg) for reg in (0x002, 0x001)] == [ANGLE_45, "01"]
    assert twice_the_same(counters) == 1, f"scenario not played: counters read {counters}"
    assert after == [ANGLE_45, "01"]
    assert writes[-2:] == [[1, 2, ANGLE_45], [1, 1, "01"]]  # the angle, then the power


@pytest.mark.parametrize("how", ["announced late", "same counter"])
def test_moisture_reading_is_never_zero_after_a_restart_hardware(emu, bridge, how):
    """A moisture read every 100 ms for 7.5 s; five times the Moisture Sensor restarts:
    asleep again, it answers zeros, as the real one does. "announced late": its announce leaves READ_LATE_MS after the
    restart, and readings are asked meanwhile. "same counter": it restarts again SECOND_MS later and
    announces the counter 1 a second time. Expected: the true value or nan, never 0.

    Failed on the library before micropython-steami-lib#986 (v0.93.15) for "announced late"
    and before #985 (v0.93.14) for "same counter": one "0" or two after each restart, the
    reading of a sensor that sleeps given for a measure (issue #972).
    """
    if how == "announced late":
        need_late_announce(emu)
    else:
        need_second_restart(emu)
    ident = plug_or_skip(emu, "moisture")
    plugged_at = time.monotonic()
    emu.level(ident, 42)
    early = []  # for each late announce: [readings asked before it, counter announced by then]
    sent = []
    script = SPY + (
        "from time import sleep_ms\n"
        "from jacdac import MoistureSensor\n"
        "sensor = MoistureSensor()\n"
        "text = ''\n"  # one character per reading: "." true, "0" zero, "n" nan, "?" other
        "other = []\n"
        "for turn in range(75):\n"
        "    if turn % 15 == 8:\n"
        "        print('SYNC restart')\n"
        "    if turn % 15 == 12:\n"
        "        print('SYNC early')\n"
        "    value = sensor.moisture()\n"
        "    if value != value:\n"
        "        text += 'n'\n"
        "    elif value == 0:\n"
        "        text += '0'\n"
        "    elif abs(value - 42) < 0.01:\n"
        "        text += '.'\n"
        "    else:\n"
        "        text += '?'\n"
        "        other.append(value)\n"
        "    sleep_ms(100)\n"
        "sleep_ms(1000)\n"  # the announce of the last restart
        "result = {'text': text, 'other': other, 'announces': announces()}\n"
    )

    def restart():
        sent.append(time.monotonic())
        if how == "same counter":
            restart_twice(emu, ident, plugged_at)
            return
        restart_after_settling(emu, ident, plugged_at, READ_LATE_MS)
        early.append(emu.state(ident)["gets"])

    def check():  # four readings later: the announce has not left
        if how == "announced late":
            state = emu.state(ident)
            early[-1] = [state["gets"] - early[-1], state["restarts"]]

    result, _ = run(bridge, script, {"restart": restart, "early": check})
    text = result["text"]
    counters, replaced = result["announces"][ident]
    show(
        f"moisture, {how}",
        readings=text,
        zeros=text.count("0"),
        nans=text.count("n"),
        true=text.count("."),
        other=result["other"],
        restarts_sent=len(sent),
        asked_before_the_announce=early,
        counters=counters,
        replaced=replaced,
    )
    if how == "same counter":
        assert twice_the_same(counters) == len(sent), (
            f"scenario not played: counters read {counters}"
        )
    else:
        assert all(asked and not announced for asked, announced in early), (
            f"scenario not played: [readings asked, counter announced] four readings after "
            f"each restart: {early}"
        )
        assert replaced == len(sent), f"scenario not played: {replaced} restart(s) seen"
    assert text.count("0") == 0, "a zero was given for a measure"
    assert result["other"] == []
    assert text.count(".") >= len(text) // 2
