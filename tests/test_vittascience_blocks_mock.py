"""Run MicroPython extracted from the Vittascience STeaMi Blockly generators."""

import importlib
import json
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


# Block types this test names, as the Vittascience beta calls them (STEAMI_PROJECT_BLOCKS of its
# steamiProjects.js). The golden of the editor uses the old or the new name, during the transition.
RENAMED = {
    "io_steami_waitForButton": "io_steami_getPressedButton",
    "io_steami_release": "io_steami_getBoardInfo",
    "sensors_steami_proximity": "sensors_steami_apds9960_readData",
    "sensors_steami_light": "sensors_steami_apds9960_readData",
    "sensors_steami_gesture": "sensors_steami_apds9960_readData",
    "sensors_steami_color": "sensors_steami_getColor",
}
# Several old types share one new type: the beta tells them apart by a fixed field.
RENAMED_FIELDS = {
    "io_steami_release": {"INFO": "release_name()"},
    "sensors_steami_proximity": {"DATA_TYPE": "proximity"},
    "sensors_steami_light": {"DATA_TYPE": "ambientLight"},
    "sensors_steami_gesture": {"DATA_TYPE": "gesture"},
}
# sensors_steami_isNear and io_steami_setBoardName have no entry in the
# beta table: they are looked up under their current name only.


def old_name(block, fields):
    """The name this test knows a golden block by: an old type, whatever the golden calls it."""
    candidates = [
        old
        for old, new in RENAMED.items()
        if new == block and RENAMED_FIELDS.get(old, {}).items() <= fields.items()
    ]
    return candidates[0] if len(candidates) == 1 else block


# The golden as the Vittascience beta names its blocks: old type -> (new type, fixed fields).
# Written out by hand here, on purpose: it feeds the test with a golden of the beta.
BETA_GOLDEN = {
    "io_steami_waitForButton": ("io_steami_getPressedButton", {}),
    "io_steami_release": ("io_steami_getBoardInfo", {"INFO": "release_name()"}),
    "sensors_steami_proximity": ("sensors_steami_apds9960_readData", {"DATA_TYPE": "proximity"}),
    "sensors_steami_light": ("sensors_steami_apds9960_readData", {"DATA_TYPE": "ambientLight"}),
    "sensors_steami_gesture": ("sensors_steami_apds9960_readData", {"DATA_TYPE": "gesture"}),
    "sensors_steami_color": ("sensors_steami_getColor", {}),
}


@pytest.fixture(params=["current", "beta"])
def golden(request, tmp_path):
    """The golden of the editor, as is, then with the block names of the beta."""
    if request.param == "current":
        return EXTRACTS
    with EXTRACTS.open(encoding="utf-8") as source:
        extracts = json.load(source)
    renamed = {}
    for block, variants in extracts["extractions"].items():
        new_type, fixed = BETA_GOLDEN.get(block, (block, {}))
        renamed.setdefault(new_type, []).extend(
            {**variant, "fields": {**variant["fields"], **fixed}} for variant in variants
        )
    path = tmp_path / "beta.json"
    path.write_text(
        json.dumps({**extracts, "visible": len(renamed), "extractions": renamed}), encoding="utf-8"
    )
    return path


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


@pytest.mark.parametrize("release", ["V1a", "V1b", "V1c"])
def test_mock_vittascience_steami_blocks(steami, screen_env, mic, monkeypatch, release, golden):  # noqa: F811 (imported fixtures)
    """Run each program against the same chip mocks as the function API tests."""
    with golden.open(encoding="utf-8") as source:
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

    seen = set()
    for golden_block, variants in extracts["extractions"].items():
        for variant in variants:
            block = old_name(golden_block, variant["fields"])
            seen.add(block)
            if block == "io_steami_waitForButton":
                rig.at(100, lambda: rig.press("A"))
                rig.at(1000, fail_wait)
            fresh_air()
            namespace = {}
            case = f"{release}: {golden_block} {variant['fields']}"
            python = variant["python"]
            if block == "io_steami_waitForPress":
                # wait_for_press() returns on a new press edge. The simulated press of
                # io_steami_waitForButton left A held: a press on a button already down is no
                # edge, so release it first, then press and release again.
                rig.release("A")
                rig.at(100, lambda: rig.press("A"))
                rig.at(150, lambda: rig.release("A"))
            if block == "io_steami_getTicksDiff":
                python = python.replace("ticks_diff(None, None)", "ticks_diff(10, 4)")
            try:
                with time_limit(case):
                    exec(compile(python, case, "exec"), namespace)
            except Exception as error:
                raise AssertionError(case) from error
            if block == "io_steami_waitForPress":
                rig.later.clear()
            if block == "io_steami_waitForButton":
                rig.later.clear()
            if block == "io_steami_getTicksDiff":
                assert namespace["result"] == 6, case
            if block in checked_results:
                assert namespace["result"] == checked_results[block], case
            if block == "io_steami_hasFunction":
                function = variant["fields"]["FUNCTION"].upper()
                unsupported = release == "V1c" and function in {"LIGHT", "COLOR", "GESTURE"}
                assert namespace["result"] is not unsupported, case

    # A block that is only found under a name this test does not know would go unchecked.
    assert set(checked_results) <= seen, set(checked_results) - seen

    if "io_steami_setBoardName" in extracts["extractions"]:
        assert json.loads(bridge.config)["name"] == "", release

    combined = extracts["combined"]
    assert combined.index("steami_screen.begin()") < combined.index("steami_microphone =")
    exec(compile(combined, f"{release}: screen and microphone", "exec"), {})
