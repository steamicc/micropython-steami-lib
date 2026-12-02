"""Address lists of the board_i2c_scan scenario, per release.

The lists are those of test_board_i2c of arduino-steami-lib
(steamicc/arduino-steami-lib#419), so that both libraries give the same verdict
for the same board. The scan scripts run here on a fake bus.
"""

import builtins
import importlib.util
import sys
import types
from pathlib import Path

import pytest
import yaml

from tests import test_scenarios as runner
from tests.fake_machine import micropython_stub
from tests.runner import release

ROOT = Path(__file__).parent.parent

# Must answer / may answer, per release (steamicc/arduino-steami-lib#418).
V1A_REQUIRED = {0x1E, 0x20, 0x29, 0x6B}
V1A_OPTIONAL = {0x28, 0x39, 0x3B, 0x55, 0x5D, 0x5F, 0x76}
V1B_REQUIRED = {0x1E, 0x20, 0x29, 0x39, 0x3B, 0x5D, 0x5F, 0x6B}
V1B_OPTIONAL = {0x55}
V1C_REQUIRED = {0x1E, 0x20, 0x29, 0x3B, 0x6B, 0x76}
V1C_OPTIONAL = {0x55}

LISTS = {
    "V1a": (V1A_REQUIRED, V1A_OPTIONAL),
    "V1b": (V1B_REQUIRED, V1B_OPTIONAL),
    "V1c": (V1C_REQUIRED, V1C_OPTIONAL),
    # A probed V1a or V1b gets the V1a lists, which hold the V1b ones.
    "V1a/V1b": (V1A_REQUIRED, V1A_OPTIONAL),
}


def _scenario():
    with open(runner.SCENARIOS_DIR / "board_i2c_scan.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _running_tests(board):
    """Hardware tests of board_i2c_scan that run on this release."""
    scenario = _scenario()
    return [
        t
        for t in scenario["tests"]
        if "hardware" in t.get("mode", ["mock", "hardware"])
        and release.skip_reason(scenario, t, board) is None
    ]


def _scan_tests(board):
    return [t for t in _running_tests(board) if "i2c.scan()" in t["script"]]


class _FakeI2C:
    def __init__(self, found):
        self._found = list(found)

    def scan(self):
        return list(self._found)


class _FakePin:
    OUT = 1

    def __init__(self, *_args, **_kwargs):
        pass

    def on(self):
        pass


def _run(script, found):
    """Run a scan script on a bus where the addresses ``found`` answer.

    Return the namespace of the script: ``result`` and its address lists.
    """
    fake_machine = types.SimpleNamespace(
        I2C=lambda _bus: _FakeI2C(sorted(found)),
        Pin=_FakePin,
    )
    fake_time = types.SimpleNamespace(sleep_ms=lambda _ms: None)
    fakes = {"machine": fake_machine, "time": fake_time}

    def fake_import(name, *args, **kwargs):
        if name in fakes:
            return fakes[name]
        return builtins.__import__(name, *args, **kwargs)

    namespace = {"__builtins__": {**vars(builtins), "__import__": fake_import}}
    exec(script, namespace)  # noqa: S102 - scenario script on a fake bus
    return namespace


def _failures(board, found):
    """Names of the scan tests that fail on this release with these addresses."""
    return [t["name"] for t in _scan_tests(board) if _run(t["script"], found)["result"] != []]


# --------------------------------------------------
# Address lists
# --------------------------------------------------


@pytest.mark.parametrize("board", ["V1a", "V1b", "V1c", "V1a/V1b"])
def test_lists_match_arduino(board):
    # Every running test must pass: the required devices are those of any test,
    # the accepted ones those every test accepts.
    required = set()
    accepted = None
    for test in _scan_tests(board):
        namespace = _run(test["script"], set())
        required |= set(namespace["required"])
        if "optional" in namespace:
            known = set(namespace["required"]) | set(namespace["optional"])
            accepted = known if accepted is None else accepted & known
    expected_required, expected_optional = LISTS[board]
    assert required == expected_required
    assert accepted == expected_required | expected_optional


@pytest.mark.parametrize("board", ["V1a", "V1b", "V1c", "V1a/V1b"])
def test_full_board_passes(board):
    required, optional = LISTS[board]
    assert _failures(board, required) == []
    assert _failures(board, required | optional) == []


@pytest.mark.parametrize("board", ["V1a", "V1b", "V1c", "V1a/V1b"])
def test_each_missing_required_device_fails(board):
    required, _ = LISTS[board]
    for address in required:
        assert _failures(board, required - {address}) != [], hex(address)


@pytest.mark.parametrize("board", ["V1a", "V1b", "V1c", "V1a/V1b"])
def test_unlisted_device_fails(board):
    required, optional = LISTS[board]
    for address in {0x28, 0x39, 0x3B, 0x5D, 0x5F, 0x76, 0x42} - required - optional:
        assert _failures(board, required | {address}) != [], hex(address)


# --------------------------------------------------
# Cases of steamicc/micropython-steami-lib#600
# --------------------------------------------------


@pytest.mark.parametrize("silent", [0x39, 0x3B])
def test_probed_v1b_with_a_silent_device_passes_as_in_arduino(silent):
    # A V1b without a revision in its config zone is probed as V1a/V1b.
    assert _failures("V1a/V1b", V1B_REQUIRED - {silent}) == []
    # Forcing the release gives the full V1b check.
    assert _failures("V1b", V1B_REQUIRED - {silent}) != []


@pytest.mark.parametrize("board", ["V1a", "V1a/V1b"])
def test_v1a_with_bno055_and_bme280_passes(board):
    assert _failures(board, V1A_REQUIRED | {0x28, 0x76}) == []


@pytest.mark.parametrize("board", ["V1a", "V1a/V1b"])
def test_v1a_without_daplink_bridge_passes(board):
    assert _failures(board, V1A_REQUIRED) == []


def test_v1b_rejects_the_bno055_and_the_bme280():
    assert _failures("V1b", V1B_REQUIRED | {0x28}) != []
    assert _failures("V1b", V1B_REQUIRED | {0x76}) != []


def test_probed_v1ab_skips_the_v1b_chip_ids():
    # The APDS-9960 and the Wurth sensors may be missing on a V1a: their ID is
    # read only on a V1b, where they are required.
    names = [t["name"] for t in _running_tests("V1a/V1b")]
    assert not any(chip in n for n in names for chip in ("APDS9960", "WSEN-PADS", "WSEN-HIDS"))
    v1b = [t["name"] for t in _running_tests("V1b")]
    assert all(any(chip in n for n in v1b) for chip in ("APDS9960", "WSEN-PADS", "WSEN-HIDS"))


# --------------------------------------------------
# Routing
# --------------------------------------------------


def _steami_const(monkeypatch):
    monkeypatch.setitem(sys.modules, "micropython", micropython_stub)
    spec = importlib.util.spec_from_file_location(
        "_steami_const_for_i2c_scan_test", ROOT / "lib/steami/steami/const.py"
    )
    const = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(const)
    return const


@pytest.mark.parametrize("board", ["V1a", "V1b", "V1c", "V1a/V1b"])
def test_routed_chips_are_listed(board, monkeypatch):
    # As test_routed_chips_are_listed of Arduino: every chip that steami routes
    # a function to on this release is accepted at its address.
    const = _steami_const(monkeypatch)
    required, optional = LISTS[board]
    functions = [v for k, v in vars(const.Function).items() if not k.startswith("_")]
    for function in functions:
        for chip in const.route(board, function):
            address = const.ADDRESS.get(chip)
            if address is None:
                continue  # the screens and the microphone are not on the I2C bus
            assert address in required | optional, f"{chip} (0x{address:02X}) on {board}"
