"""steami_config: why save() failed, the unturned magnetometer check, and the
calibrate_accelerometer / calibrate_magnetometer examples on fake hardware.

Same rules and messages as the Arduino steami_config library.
"""

import json
import runpy
import sys
import time
import types
from pathlib import Path

import pytest

from tests.runner.executor import cleanup_driver, load_driver_mock

EXAMPLES = Path(__file__).parent.parent / "lib/steami_config/examples"

ERASE_TEXT = "the erase of the config zone failed, the zone may be partly erased"
WRITE_TEXT = "the write failed after the erase, the config zone is empty or partial"
NO_ZONE_TEXT = "no DAPLink config zone, nothing written"
TOO_LARGE_TEXT = "the settings do not fit in the config zone, nothing written"


class FakeBridge:
    """The config zone of DaplinkBridge, with failures to inject.

    fail_clear / fail_write: how many of the next clear_config() /
    write_config() calls raise OSError. A failed erase still erases.
    """

    def __init__(self, config=b"", zone=True):
        self.zone = zone
        self.config = config
        self.fail_clear = 0
        self.fail_write = 0
        self.clears = 0

    def has_config_zone(self):
        return self.zone

    def read_config(self):
        return self.config

    def clear_config(self):
        self.clears += 1
        self.config = b""
        if self.fail_clear:
            self.fail_clear -= 1
            raise OSError("DAPLink config clear error: 0x01")

    def write_config(self, data, offset=0):
        if isinstance(data, str):
            data = data.encode()
        if offset + len(data) > 1024:
            raise ValueError("data exceeds config zone boundary")
        if self.fail_write:
            self.fail_write -= 1
            raise OSError("DAPLink config write error: 0x02")
        self.config = data


@pytest.fixture
def cfg():
    """The steami_config.device module, loaded with the fake machine modules."""
    device, _ = load_driver_mock("steami_config", None)
    yield device
    cleanup_driver("steami_config")


def stored(bridge):
    return json.loads(bridge.config) if bridge.config else {}


# --------------------------------------------------
# save()
# --------------------------------------------------


def test_mock_save_writes_compact_json(cfg):
    bridge = FakeBridge(b'{"bc":1}')
    config = cfg.SteamiConfig(bridge)
    config.load()
    config.board_name = "STeaMi"
    config.save()
    assert bridge.config == b'{"bc":1,"name":"STeaMi"}'


def test_mock_save_without_config_zone_erases_nothing(cfg):
    bridge = FakeBridge(b'{"bc":1}', zone=False)
    config = cfg.SteamiConfig(bridge)
    config.board_name = "STeaMi"
    with pytest.raises(cfg.SteamiConfigSaveError) as err:
        config.save()
    assert isinstance(err.value, OSError)
    assert err.value.reason == cfg.SteamiConfigSaveError.NO_CONFIG_ZONE
    assert err.value.zone_may_be_empty is False
    assert str(err.value) == NO_ZONE_TEXT
    assert bridge.clears == 0
    assert bridge.config == b'{"bc":1}'


def test_mock_save_too_large_is_refused_before_the_erase(cfg):
    bridge = FakeBridge(b'{"bc":1}')
    config = cfg.SteamiConfig(bridge)
    config.board_name = "n" * 1024
    with pytest.raises(cfg.SteamiConfigSaveError) as err:
        config.save()
    assert err.value.reason == cfg.SteamiConfigSaveError.TOO_LARGE
    assert err.value.zone_may_be_empty is False
    assert str(err.value) == TOO_LARGE_TEXT
    assert bridge.clears == 0
    assert bridge.config == b'{"bc":1}'  # the stored settings are kept


def test_mock_save_reports_a_failed_erase(cfg):
    bridge = FakeBridge(b'{"bc":1}')
    bridge.fail_clear = 1
    config = cfg.SteamiConfig(bridge)
    config.board_name = "STeaMi"
    with pytest.raises(cfg.SteamiConfigSaveError) as err:
        config.save()
    assert err.value.reason == cfg.SteamiConfigSaveError.ERASE_FAILED
    assert err.value.zone_may_be_empty is True
    assert str(err.value) == ERASE_TEXT


def test_mock_save_reports_a_write_that_failed_after_the_erase(cfg):
    bridge = FakeBridge(b'{"bc":1}')
    bridge.fail_write = 1
    config = cfg.SteamiConfig(bridge)
    config.load()
    config.board_name = "STeaMi"
    with pytest.raises(cfg.SteamiConfigSaveError) as err:
        config.save()
    assert err.value.reason == cfg.SteamiConfigSaveError.WRITE_FAILED
    assert err.value.zone_may_be_empty is True
    assert str(err.value) == WRITE_TEXT
    assert bridge.config == b""  # erased, then nothing written
    # The settings are still in memory: saving again restores the zone.
    config.save()
    assert stored(bridge) == {"bc": 1, "name": "STeaMi"}


# --------------------------------------------------
# unturned_magnetometer_axis()
# --------------------------------------------------


def test_mock_unturned_magnetometer_axis_accepts_a_turned_board(cfg):
    sc = cfg.SteamiConfig
    assert sc.MIN_MAGNETOMETER_RANGE_LSB == 200
    assert sc.unturned_magnetometer_axis(310.0, 295.0, 320.0) is None
    # A range of exactly the minimum (scale 100 LSB) is accepted.
    assert sc.unturned_magnetometer_axis(100.0, 100.0, 100.0) is None


def test_mock_unturned_magnetometer_axis_names_the_first_short_axis(cfg):
    sc = cfg.SteamiConfig
    assert sc.unturned_magnetometer_axis(3.0, 2.5, 4.0) == "X"  # left on the table
    assert sc.unturned_magnetometer_axis(300.0, 300.0, 20.0) == "Z"  # turned flat only
    assert sc.unturned_magnetometer_axis(300.0, 99.9, 20.0) == "Y"


def test_mock_unturned_magnetometer_axis_refuses_neutral_and_invalid_scales(cfg):
    sc = cfg.SteamiConfig
    assert sc.unturned_magnetometer_axis(1.0, 1.0, 1.0) == "X"  # an axis that never moved
    assert sc.unturned_magnetometer_axis(300.0, -300.0, 300.0) == "Y"
    assert sc.unturned_magnetometer_axis(300.0, 300.0, float("nan")) == "Z"


# --------------------------------------------------
# Examples, on fake hardware
# --------------------------------------------------


class ISM330DL:
    """Fake ISM330DL: acceleration_g() returns `accel`, in g."""

    accel = (0.0, 0.0, -1.0)

    def __init__(self, i2c):
        self._offset = (0.0, 0.0, 0.0)

    def acceleration_g(self):
        return type(self).accel

    def set_accel_offset(self, ox, oy, oz):
        self._offset = (ox, oy, oz)

    def get_accel_offset(self):
        return self._offset


class LIS2MDL:
    """Fake LIS2MDL: magnetic_field() walks through `fields`, in LSB."""

    fields = [(0, 0, 0)]

    def __init__(self, i2c):
        self._i = 0
        self.x_off = self.y_off = self.z_off = 0.0
        self.x_scale = self.y_scale = self.z_scale = 1.0

    def magnetic_field(self):
        fields = type(self).fields
        field = fields[self._i % len(fields)]
        self._i += 1
        return field

    def heading_flat_only(self):
        return 0.0


class Pin:
    """Fake MENU button: pressed at the first read, released after."""

    IN = 0
    PULL_UP = 1

    def __init__(self, *args):
        self._reads = 0

    def value(self):
        self._reads += 1
        return 0 if self._reads == 1 else 1


class Screen:
    width = 128
    max_chars = 16

    def u(self, value):
        return value

    def text_height(self):
        return 8

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


@pytest.fixture
def hardware(cfg, monkeypatch):
    """Fake machine, bridge, sensors and screen for the examples; returns the bridge."""
    bridge = FakeBridge(b'{"rev":131}')
    machine = types.ModuleType("machine")
    machine.I2C = lambda *args: object()
    machine.Pin = Pin
    daplink = types.ModuleType("daplink_bridge")
    daplink.DaplinkBridge = lambda i2c: bridge
    ism = types.ModuleType("ism330dl")
    ism.ISM330DL = ISM330DL
    lis = types.ModuleType("lis2mdl")
    lis.LIS2MDL = LIS2MDL
    steami = types.ModuleType("steami")
    steami.Screen = Screen
    for name, module in (
        ("machine", machine),
        ("daplink_bridge", daplink),
        ("ism330dl", ism),
        ("lis2mdl", lis),
        ("steami", steami),
    ):
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(time, "sleep_ms", lambda ms: None, raising=False)
    monkeypatch.setattr(ISM330DL, "accel", (0.0, 0.0, -1.0))
    monkeypatch.setattr(LIS2MDL, "fields", [(0, 0, 0)])
    return bridge


def run_example(name):
    runpy.run_path(str(EXAMPLES / name), run_name="__main__")


def test_mock_accelerometer_saves_the_bias_of_a_flat_board(hardware, monkeypatch):
    monkeypatch.setattr(ISM330DL, "accel", (0.02, -0.01, -0.98))
    run_example("calibrate_accelerometer.py")
    ca = stored(hardware)["ca"]
    assert ca["ox"] == pytest.approx(0.02)
    assert ca["oy"] == pytest.approx(-0.01)
    assert ca["oz"] == pytest.approx(0.02)
    assert stored(hardware)["rev"] == 131  # the other settings are kept


@pytest.mark.parametrize(
    ("accel", "screen_down"),
    [
        ((0.0, 0.0, 1.0), True),  # screen down: oz would be 2 g
        ((0.3, 0.0, -0.95), False),  # tilted
        ((0.0, 0.0, -0.8), False),
    ],
)
def test_mock_accelerometer_refuses_a_board_not_flat_screen_up(
    hardware, monkeypatch, capsys, accel, screen_down
):
    monkeypatch.setattr(ISM330DL, "accel", accel)
    with pytest.raises(SystemExit):
        run_example("calibrate_accelerometer.py")
    out = capsys.readouterr().out
    assert "The board is not lying flat, screen up: nothing saved." in out
    assert ("It lies screen down: turn it over." in out) is screen_down
    assert hardware.clears == 0
    assert hardware.config == b'{"rev":131}'


def test_mock_accelerometer_saves_again_after_a_failed_write(hardware, capsys):
    hardware.fail_write = 2
    run_example("calibrate_accelerometer.py")
    out = capsys.readouterr().out
    assert "Save failed: " + WRITE_TEXT + "." in out
    assert out.count("Saving again...") == 2
    assert "Calibration saved to config zone." in out
    assert stored(hardware)["rev"] == 131
    assert "ca" in stored(hardware)


def test_mock_accelerometer_says_the_zone_may_be_empty(hardware, capsys):
    hardware.fail_write = 3
    with pytest.raises(SystemExit):
        run_example("calibrate_accelerometer.py")
    out = capsys.readouterr().out
    assert out.count("Save failed: " + WRITE_TEXT + ".") == 3
    assert "The config zone may now be empty" in out
    assert "Calibration saved" not in out


def test_mock_accelerometer_untouched_zone_is_not_saved_again(hardware, capsys):
    hardware.zone = False
    with pytest.raises(SystemExit):
        run_example("calibrate_accelerometer.py")
    out = capsys.readouterr().out
    assert "Save failed: " + NO_ZONE_TEXT + "." in out
    assert "The config zone was not changed: nothing saved." in out
    assert "Saving again..." not in out
    assert hardware.config == b'{"rev":131}'


def turned_fields():
    """Readings of a board turned in every direction: +/-300 LSB on each axis."""
    return [
        (300 + 40, 10, -20),
        (-300 + 40, -10, 20),
        (40, 300, 0),
        (40, -300, 0),
        (40, 0, 300 - 60),
        (40, 0, -300 - 60),
    ]


def test_mock_magnetometer_saves_the_calibration_of_a_turned_board(hardware, monkeypatch):
    monkeypatch.setattr(LIS2MDL, "fields", turned_fields())
    run_example("calibrate_magnetometer.py")
    cm = stored(hardware)["cm"]
    assert (cm["hx"], cm["hy"], cm["hz"]) == (40, 0, -60)
    assert (cm["sx"], cm["sy"], cm["sz"]) == (300, 300, 300)
    assert stored(hardware)["rev"] == 131


@pytest.mark.parametrize(
    ("fields", "axis"),
    [
        ([(100, -50, 400), (102, -49, 401), (99, -51, 399)], "X"),  # left on the table
        ([(300, 0, 400), (-300, 0, 402), (0, 300, 401), (0, -300, 399)], "Z"),  # flat only
    ],
)
def test_mock_magnetometer_refuses_an_unturned_board(
    hardware, monkeypatch, capsys, fields, axis
):
    monkeypatch.setattr(LIS2MDL, "fields", fields)
    with pytest.raises(SystemExit):
        run_example("calibrate_magnetometer.py")
    out = capsys.readouterr().out
    assert (
        "The board was not turned enough on axis "
        + axis
        + ": nothing saved, turn it in every direction."
    ) in out
    assert "Calibration complete!" not in out
    assert hardware.clears == 0
    assert hardware.config == b'{"rev":131}'


def test_mock_magnetometer_says_the_zone_may_be_empty(hardware, monkeypatch, capsys):
    monkeypatch.setattr(LIS2MDL, "fields", turned_fields())
    hardware.fail_clear = 3
    with pytest.raises(SystemExit):
        run_example("calibrate_magnetometer.py")
    out = capsys.readouterr().out
    assert out.count("Save failed: " + ERASE_TEXT + ".") == 3
    assert "The config zone may now be empty" in out


def test_mock_readme_examples_table_lists_every_example():
    # The examples table must stay one block of rows under its header: a
    # paragraph inserted between two rows turns the rows after it into text.
    readme = (EXAMPLES.parent / "README.md").read_text(encoding="utf-8")
    lines = readme.split("# Examples", 1)[1].splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("| Example |"))
    rows = []
    for line in lines[start + 2 :]:
        if not line.startswith("|"):
            break
        rows.append(line.split("`")[1])
    assert sorted(rows) == sorted(p.name for p in EXAMPLES.glob("*.py"))
