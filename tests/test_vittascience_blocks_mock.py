"""Run MicroPython extracted from the Vittascience STeaMi Blockly generators."""

import importlib
import json
import re
import signal
import sys
import time
import types
from contextlib import contextmanager
from pathlib import Path

import pytest

from tests.fake_machine import FakePin
from tests.fake_machine import bluetooth as fake_bt
from tests.radio_rig import Rig, make_timer
from tests.test_steami_board_mock import board_module  # noqa: F401
from tests.test_steami_buzzer_mock import FakeTimer
from tests.test_steami_functions_mock import ButtonsRig, FakeFlashBridge, steami  # noqa: F401
from tests.test_steami_microphone_mock import mic  # noqa: F401
from tests.test_steami_screen_class_mock import screen_env  # noqa: F401

EXTRACTS = Path(__file__).parent / "golden" / "vittascience-steami-blocks.json"


# Blocks that share one type tell their variants apart by this field (the beta names them so).
VARIANT_FIELD = {
    "io_steami_getBoardInfo": "INFO",
    "sensors_steami_apds9960_readData": "DATA_TYPE",
}


def check_key(block, fields):
    """The key of a golden variant in checked_results: its type, and its variant field if any."""
    field = VARIANT_FIELD.get(block)
    return (block, fields[field]) if field else (block, None)


# Blocks that act on a pin kept in a variable, which the pupil sets first with io_steami_pin.
PIN_VARIABLE_BLOCKS = {"io_steami_pinOnOff", "io_steami_pinRead", "io_steami_pinWrite"}

PROGRAM_TIMEOUT_S = 10


@contextmanager
def time_limit(case):
    """Fail the test when a program runs longer than PROGRAM_TIMEOUT_S, instead of looping forever.

    A block that waits for an event nobody simulates (a press, a gesture) loops in Python
    and fills the memory; the fake clock cannot interrupt it, a real timer can.
    """

    def expired(signum, frame):
        pytest.fail(f"{case}: the program did not return within {PROGRAM_TIMEOUT_S} s")

    previous = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, PROGRAM_TIMEOUT_S)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


class ConfigFlashBridge(FakeFlashBridge):
    """FakeFlashBridge with a config zone, for the blocks that read and write it."""

    def __init__(self):
        super().__init__()
        self.config = b"{}"

    def has_config_zone(self):
        return True

    def read_config(self):
        return self.config

    def clear_config(self):
        self.config = b""

    def write_config(self, data, offset=0):
        assert offset == 0
        self.config = bytes(data)


class FakeADC:
    """The part of machine.ADC that the blocks use."""

    def __init__(self, pin):
        self.pin = pin

    def read_u16(self):
        return 32768


class FakePWM:
    """The part of machine.PWM that the blocks use."""

    def __init__(self, pin, *, freq, duty_u16):
        self.pin = pin
        self.freq = freq
        self.duty = duty_u16

    def duty_u16(self, duty):
        self.duty = duty


@pytest.mark.parametrize("release", ["V1a", "V1b", "V1c"])
def test_mock_vittascience_steami_blocks(steami, screen_env, mic, monkeypatch, release):  # noqa: F811 (imported fixtures)
    """Run each program against the same chip mocks as the function API tests."""
    with EXTRACTS.open(encoding="utf-8") as source:
        extracts = json.load(source)
    raw_release = "V1c" if release == "V1c" else "V1a/V1b"
    rig = ButtonsRig(steami, monkeypatch, release=raw_release)
    rig.board.steami.begin(release)

    assert extracts["visible"] == len(extracts["extractions"]) > 0
    monkeypatch.syspath_prepend(str(EXTRACTS.parents[2] / "lib" / "daplink_flash"))
    bridge = rig.board.steami._bridge = ConfigFlashBridge()
    rig.board.steami._config = None
    rig.board.steami._config_tried = False

    pyb = types.ModuleType("pyb")
    pyb.Pin = FakePin
    pyb.Timer = FakeTimer
    monkeypatch.setitem(sys.modules, "pyb", pyb)
    monkeypatch.setattr(sys.modules["machine"], "ADC", FakeADC, raising=False)
    monkeypatch.setattr(sys.modules["machine"], "PWM", FakePWM, raising=False)

    def fresh_air():
        """A new fake clock, BLE and soft timers: each program starts on silent air.

        The Radio blocks need a BLE radio, the MicroPython time functions and soft
        timers, all on the fake clock of the radio tests, which sleep_ms() advances.
        A new air per program keeps the scan of an earlier program's Radio away.
        """
        clock = Rig()
        timer = make_timer(clock)
        monkeypatch.setattr(sys.modules["machine"], "Timer", timer, raising=False)
        monkeypatch.setitem(sys.modules, "bluetooth", fake_bt.module(clock.ble))
        monkeypatch.setattr(time, "ticks_ms", clock.ticks_ms, raising=False)
        monkeypatch.setattr(time, "ticks_add", lambda a, b: a + b, raising=False)
        monkeypatch.setattr(time, "ticks_diff", lambda a, b: a - b, raising=False)
        monkeypatch.setattr(time, "sleep_ms", clock.advance, raising=False)
        # steami.radio bound these names when it was first imported.
        radio = importlib.import_module("steami.radio")
        for name, value in {
            "bluetooth": sys.modules["bluetooth"],
            "Timer": timer,
            "ticks_ms": time.ticks_ms,
            "ticks_add": time.ticks_add,
            "ticks_diff": time.ticks_diff,
            "sleep_ms": time.sleep_ms,
        }.items():
            monkeypatch.setattr(radio, name, value)

    fresh_air()

    assert rig.buttons.begin()
    checked_results = {
        ("io_steami_getPressedButton", None): "A",
        ("io_steami_getBoardInfo", "release_name()"): release,
        ("io_steami_readAnalog16", None): 32768,
        ("io_steami_pinRead", None): 0,
    }
    if release == "V1c":
        checked_results.update(
            {
                ("sensors_steami_apds9960_readData", "gesture"): "NONE",
                ("sensors_steami_apds9960_readData", "ambientLight"): 0,
                ("sensors_steami_getColor", None): 0,
            }
        )

    mm = steami["Distance"]().read()
    checked_results[("sensors_steami_apds9960_readData", "proximity")] = (
        max(0, 255 - mm) if mm >= 0 else 0
    )
    checked_results[("sensors_steami_isNear", None)] = 0 <= mm < 100

    def fail_wait():
        pytest.fail("wait_for_press() did not return after the simulated press")

    seen = set()
    for block, variants in extracts["extractions"].items():
        for variant in variants:
            key = check_key(block, variant["fields"])
            seen.add(key)
            if block == "io_steami_getPressedButton":
                rig.at(100, lambda: rig.press("A"))
                rig.at(1000, fail_wait)
            fresh_air()
            namespace = {}
            case = f"{release}: {block} {variant['fields']}"
            python = variant["python"]
            if block == "io_steami_waitForPress":
                # wait_for_press() returns on a new press edge. The simulated press of
                # io_steami_getPressedButton left A held: a press on a button already down is no
                # edge, so release it first, then press and release again.
                rig.release("A")
                rig.at(100, lambda: rig.press("A"))
                rig.at(150, lambda: rig.release("A"))
            if block == "io_steami_getTicksDiff":
                python = python.replace("ticks_diff(None, None)", "ticks_diff(10, 4)")
            if block in PIN_VARIABLE_BLOCKS:
                variable = re.search(r"(\w+)\.(?:on|off|value)\(", python).group(1)
                namespace[variable] = FakePin("P0", FakePin.OUT)
            try:
                with time_limit(case):
                    exec(compile(python, case, "exec"), namespace)
            except Exception as error:
                raise AssertionError(case) from error
            if block == "io_steami_waitForPress":
                rig.later.clear()
            if block == "io_steami_getPressedButton":
                rig.later.clear()
            if block == "io_steami_getTicksDiff":
                assert namespace["result"] == 6, case
            if key in checked_results:
                assert namespace["result"] == checked_results[key], case
            if block == "io_steami_hasFunction":
                function = variant["fields"]["FUNCTION"].upper()
                unsupported = release == "V1c" and function in {"LIGHT", "COLOR", "GESTURE"}
                assert namespace["result"] is not unsupported, case

    # A checked block missing from the golden (renamed, removed) would go unchecked.
    assert set(checked_results) <= seen, set(checked_results) - seen

    if "io_steami_setBoardName" in extracts["extractions"]:
        assert json.loads(bridge.config)["name"] == "", release

    combined = extracts["combined"]
    assert combined.index("steami_screen.begin()") < combined.index("steami_microphone =")
    exec(compile(combined, f"{release}: screen and microphone", "exec"), {})
