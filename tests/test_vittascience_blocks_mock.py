"""Run MicroPython extracted from the Vittascience STeaMi Blockly generators."""

import importlib
import json
import sys
import time
import types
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
    checked_results = {"io_steami_waitForButton": "A", "io_steami_release": release}
    if release == "V1c":
        checked_results.update(
            sensors_steami_gesture="NONE",
            sensors_steami_light=0,
            sensors_steami_color=0,
        )

    mm = steami["Distance"]().read()
    checked_results["sensors_steami_proximity"] = max(0, 255 - mm) if mm >= 0 else 0
    checked_results["sensors_steami_isNear"] = 0 <= mm < 100

    def fail_wait():
        pytest.fail("wait_for_press() did not return after the simulated press")

    for block, variants in extracts["extractions"].items():
        for variant in variants:
            if block == "io_steami_waitForButton":
                rig.at(100, lambda: rig.press("A"))
                rig.at(1000, fail_wait)
            fresh_air()
            namespace = {}
            case = f"{release}: {block} {variant['fields']}"
            try:
                exec(compile(variant["python"], case, "exec"), namespace)
            except Exception as error:
                raise AssertionError(case) from error
            if block == "io_steami_waitForButton":
                rig.later.clear()
            if block in checked_results:
                assert namespace["result"] == checked_results[block], case
            if block == "io_steami_hasFunction":
                function = variant["fields"]["FUNCTION"]
                unsupported = release == "V1c" and function in {"LIGHT", "COLOR", "GESTURE"}
                assert namespace["result"] is not unsupported, case

    if "io_steami_setBoardName" in extracts["extractions"]:
        assert json.loads(bridge.config)["name"] == "", release

    combined = extracts["combined"]
    assert combined.index("steami_screen.begin()") < combined.index("steami_microphone =")
    exec(compile(combined, f"{release}: screen and microphone", "exec"), {})
