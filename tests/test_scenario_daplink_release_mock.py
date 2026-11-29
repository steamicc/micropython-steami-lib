"""Tests of the minimum DAPLink release of the hardware scenarios.

See tests/runner/daplink_release.py.
"""

import pytest
import yaml

from tests import test_scenarios as runner
from tests.runner import daplink_release

# firmware_version() of a release named 2026-11-29.5, and of the releases
# around it.
RELEASE_4 = (4, 20261128)
RELEASE_5 = (5, 20261129)
RELEASE_6 = (6, 20261130)
LOCAL_BUILD = (0, 0)


class FakeRequest:
    """Stands for the pytest request: the board_release and daplink_version fixtures."""

    def __init__(self, version, board="V1c"):
        self.version = version
        self.board = board
        self.asked = []

    def getfixturevalue(self, name):
        self.asked.append(name)
        if name == "daplink_version":
            return self.version
        assert name == "board_release"
        return self.board


class FakeBridge:
    """Stands for MpremoteBridge: returns a result or raises."""

    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def run_raw_script(self, script, mount_dir=None):
        self.calls.append((script, mount_dir))
        if self.error is not None:
            raise self.error
        return self.result


class FakeMpremoteBridge:
    """Stands for the MpremoteBridge built by the runner for a test that runs."""

    created = []

    def __init__(self, port=None):
        self.port = port
        FakeMpremoteBridge.created.append(self)

    def call_method(self, *args, **kwargs):
        return 0x4C


@pytest.fixture
def board(monkeypatch):
    """Replace the board by FakeMpremoteBridge; return the bridges created."""
    from tests.runner import mpremote_bridge

    FakeMpremoteBridge.created = []
    monkeypatch.setattr(mpremote_bridge, "MpremoteBridge", FakeMpremoteBridge)
    return FakeMpremoteBridge.created


def _scenario(minimum=None, test_minimum=None):
    """A daplink_bridge scenario with one hardware test reading WHO_AM_I."""
    test = {
        "name": "Read WHO_AM_I via method",
        "action": "call",
        "method": "device_id",
        "expect": 0x4C,
        "mode": ["hardware"],
    }
    if test_minimum is not None:
        test["min_daplink_release"] = test_minimum
    scenario = {
        "driver": "daplink_bridge",
        "driver_class": "DaplinkBridge",
        "i2c_address": 0x3B,
        "i2c": {"id": 1},
        "tests": [test],
    }
    if minimum is not None:
        scenario["min_daplink_release"] = minimum
    return scenario, test


# --------------------------------------------------
# YAML values
# --------------------------------------------------


def test_parse_absent_means_every_firmware():
    assert daplink_release.parse_min_release(None) is None


@pytest.mark.parametrize("value", [1, 5, 120])
def test_parse_release_number(value):
    assert daplink_release.parse_min_release(value) == value


@pytest.mark.parametrize("value", [0, -1, True, "5", "2026-11-29.5", 5.0, [5], {}])
def test_parse_rejects_bad_values(value):
    with pytest.raises(ValueError, match="min_daplink_release"):
        daplink_release.parse_min_release(value)


def test_test_value_replaces_scenario_value():
    scenario = {"name": "s", "min_daplink_release": 5}
    assert daplink_release.required_min_release(scenario, {"name": "t"}) == 5
    test = {"name": "t", "min_daplink_release": 7}
    assert daplink_release.required_min_release(scenario, test) == 7
    assert daplink_release.required_min_release({"name": "s"}, {"name": "t"}) is None


def test_bad_value_names_the_test():
    test = {"name": "bad test", "min_daplink_release": "5"}
    with pytest.raises(ValueError, match="'bad test'"):
        daplink_release.required_min_release({"name": "s"}, test)


def test_bad_value_names_the_scenario():
    scenario = {"driver": "daplink_bridge", "min_daplink_release": 0}
    with pytest.raises(ValueError, match="'daplink_bridge'"):
        daplink_release.required_min_release(scenario, {"name": "t"})


def test_every_scenario_min_daplink_release_value_is_valid():
    for yaml_file in sorted(runner.SCENARIOS_DIR.glob("*.yaml")):
        with open(yaml_file, encoding="utf-8") as f:
            scenario = yaml.safe_load(f)
        for test in scenario.get("tests", []):
            # Raises ValueError on a bad value, naming the scenario or the test.
            daplink_release.required_min_release(scenario, test)


# --------------------------------------------------
# Release names
# --------------------------------------------------


@pytest.mark.parametrize(
    ("version", "name"),
    [
        (RELEASE_5, "2026-11-29.5"),
        ((12, 20270105), "2027-01-05.12"),
        (LOCAL_BUILD, "dev"),
    ],
)
def test_release_name_is_that_of_firmware_release_name(version, name):
    assert daplink_release.release_name(version) == name


# --------------------------------------------------
# Filtering
# --------------------------------------------------


def test_skip_when_the_firmware_has_no_version():
    reason = daplink_release.skip_reason(5, None)
    assert reason is not None
    assert "DAPLink release 5 or later" in reason
    assert "does not report its version" in reason


def test_skip_when_the_release_is_lower():
    assert daplink_release.skip_reason(5, RELEASE_4) == (
        "needs DAPLink release 5 or later, this firmware is 2026-11-28.4"
    )


@pytest.mark.parametrize("version", [RELEASE_5, RELEASE_6])
def test_run_when_the_release_is_equal_or_higher(version):
    assert daplink_release.skip_reason(5, version) is None


def test_run_on_a_local_build():
    # Release 0 is a local build of the firmware: recent enough.
    assert daplink_release.skip_reason(5, LOCAL_BUILD) is None
    assert daplink_release.skip_reason(1000, LOCAL_BUILD) is None


def test_no_minimum_runs_on_every_firmware():
    assert daplink_release.skip_reason(None, None) is None
    assert daplink_release.skip_reason(None, RELEASE_4) is None


# --------------------------------------------------
# Detection
# --------------------------------------------------


def test_detect_version_returns_firmware_version(tmp_path):
    bridge = FakeBridge(result=[5, 20261129])
    assert daplink_release.detect_version(bridge, tmp_path) == RELEASE_5
    script, mount_dir = bridge.calls[0]
    assert "firmware_version()" in script
    assert "/remote/daplink_bridge" in script
    assert mount_dir == tmp_path


def test_detect_version_local_build(tmp_path):
    assert daplink_release.detect_version(FakeBridge(result=[0, 0]), tmp_path) == LOCAL_BUILD


@pytest.mark.parametrize("answer", [None, [], [5], [5, 20261129, 1], ["5", 20261129], 5, True])
def test_detect_version_without_a_version_is_none(answer, tmp_path):
    assert daplink_release.detect_version(FakeBridge(result=answer), tmp_path) is None


@pytest.mark.parametrize("error", [RuntimeError("mpremote failed"), OSError("no port")])
def test_detect_version_failure_is_none(error, tmp_path):
    assert daplink_release.detect_version(FakeBridge(error=error), tmp_path) is None


# --------------------------------------------------
# Runner
# --------------------------------------------------


def test_runner_skips_when_the_firmware_has_no_version(board):
    scenario, test = _scenario(minimum=5)
    request = FakeRequest(None)
    with pytest.raises(pytest.skip.Exception, match="does not report its version"):
        runner.test_scenario(scenario, test, "hardware", "/dev/ttyACM0", request)
    assert request.asked == ["daplink_version"]
    assert board == []


def test_runner_skips_when_the_release_is_lower(board):
    scenario, test = _scenario(test_minimum=5)
    request = FakeRequest(RELEASE_4)
    with pytest.raises(pytest.skip.Exception, match=r"this firmware is 2026-11-28\.4"):
        runner.test_scenario(scenario, test, "hardware", "/dev/ttyACM0", request)
    assert board == []


@pytest.mark.parametrize("version", [RELEASE_5, RELEASE_6, LOCAL_BUILD])
def test_runner_runs_when_the_release_is_recent_enough(version, board):
    scenario, test = _scenario(minimum=5)
    request = FakeRequest(version)
    runner.test_scenario(scenario, test, "hardware", "/dev/ttyACM0", request)
    assert request.asked == ["daplink_version"]
    assert len(board) == 1


def test_runner_without_minimum_does_not_read_the_version(board):
    scenario, test = _scenario()
    request = FakeRequest(None)
    runner.test_scenario(scenario, test, "hardware", "/dev/ttyACM0", request)
    assert request.asked == []
    assert len(board) == 1


def test_runner_without_port_skips_before_reading_the_version(board):
    scenario, test = _scenario(minimum=5)
    request = FakeRequest(RELEASE_5)
    with pytest.raises(pytest.skip.Exception, match="no --port"):
        runner.test_scenario(scenario, test, "hardware", None, request)
    assert request.asked == []


def test_runner_mock_tests_ignore_the_minimum(board):
    scenario, test = _scenario(minimum=5)
    test["mode"] = ["mock"]
    scenario["mock_registers"] = {0x01: 0x4C, 0x80: 0x00, 0x81: 0x00}
    request = FakeRequest(None)
    runner.test_scenario(scenario, test, "mock", None, request)
    assert request.asked == []


def test_runner_checks_the_board_release_first(board):
    # A test of another board release is skipped without reading the version.
    scenario, test = _scenario(minimum=5)
    test["releases"] = ["V1a", "V1b"]
    request = FakeRequest(RELEASE_5, board="V1c")
    with pytest.raises(pytest.skip.Exception, match="this board is a V1c"):
        runner.test_scenario(scenario, test, "hardware", "/dev/ttyACM0", request)
    assert request.asked == ["board_release"]


# --------------------------------------------------
# Scenarios
# --------------------------------------------------


class StubDev:
    """Stands for DaplinkBridge in a hardware script: a fixed version and name."""

    def __init__(self, version, name):
        self.version = version
        self.name = name

    def firmware_version(self):
        return self.version

    def firmware_release_name(self):
        return self.name


def _daplink_bridge_test(name):
    with open(runner.SCENARIOS_DIR / "daplink_bridge.yaml", encoding="utf-8") as f:
        scenario = yaml.safe_load(f)
    return scenario, next(t for t in scenario["tests"] if t["name"] == name)


def test_release_name_scenario_needs_the_first_get_version_release():
    scenario, test = _daplink_bridge_test("Firmware release name matches the version")
    assert daplink_release.required_min_release(scenario, test) == 5
    # 2026-11-25.3 and older do not report their version.
    assert daplink_release.skip_reason(5, None) is not None
    assert daplink_release.skip_reason(5, RELEASE_5) is None


@pytest.mark.parametrize(
    ("version", "name", "expected"),
    [
        (RELEASE_5, "2026-11-29.5", True),
        ((12, 20270105), "2027-01-05.12", True),
        (LOCAL_BUILD, "dev", True),
        (RELEASE_5, "2026-11-29.4", False),
        (RELEASE_5, "2026-11-28.5", False),
        (LOCAL_BUILD, "1970-01-01.0", False),
    ],
)
def test_release_name_scenario_script(version, name, expected):
    _, test = _daplink_bridge_test("Firmware release name matches the version")
    ns = {"dev": StubDev(version, name)}
    exec(test["script"], ns)
    assert ns["result"] is expected
