"""Run steami_config/examples/calibrate_temperature.py on fake boards."""

import json
import re
import runpy
from pathlib import Path

import pytest

from tests.test_steami_board_mock import FakeBridge, Setup, board_module  # noqa: F401

TOOL = Path(__file__).parent.parent / "lib/steami_config/examples/calibrate_temperature.py"


class WritableBridge(FakeBridge):
    """A config zone that can also be cleared and written, as save() does.

    present=False stands for a DAPLink bridge that does not answer, and
    who_am_i for the value its WHO_AM_I register gives.
    """

    def __init__(self, zone=True, config="", present=True, who_am_i=0x4C):
        super().__init__(zone, config)
        self.present = present
        self.who_am_i = who_am_i

    def device_id(self):
        if not self.present:
            raise OSError(19)  # ENODEV: no ACK on the bus
        return self.who_am_i

    def clear_config(self):
        self.config = ""

    def write_config(self, data):
        self.config = data


@pytest.fixture(autouse=True)
def tool_bridge(board_module, monkeypatch):  # noqa: F811
    """The tool opens its own DaplinkBridge: give it the bridge of the fake board.

    On the board, the tool and Steami talk to the same DAPLink chip on the
    same bus; here they share the same fake bridge.
    """
    import daplink_bridge

    steami = board_module[0].Steami

    def own_bridge(i2c):
        assert i2c is steami.i2c()  # the internal bus of the board
        return steami._bridge

    monkeypatch.setattr(daplink_bridge, "DaplinkBridge", own_bridge)


def run_tool(board_module, release, config, before=None):  # noqa: F811
    s = Setup(board_module, release=release)
    s.bridge = WritableBridge(True, config)
    s.steami._bridge = s.bridge
    if before is not None:
        before(s.steami)
    runpy.run_path(str(TOOL), run_name="__main__")
    return s, json.loads(s.bridge.config)["tc"]


def test_mock_v1c_uses_the_bme280_as_reference(board_module):  # noqa: F811
    s, tc = run_tool(board_module, "V1c", '{"rev": 131}')
    assert sorted(tc) == ["bme", "ism", "mag"]
    assert tc["bme"] == {"g": 1.0, "o": 0.0}
    ref = s.steami.bme280().temperature()
    for name, key in (("lis2mdl", "mag"), ("ism330dl", "ism")):
        driver = getattr(s.steami, name)()
        assert driver._temp_gain == 1.0
        assert driver.temperature() == pytest.approx(ref, abs=0.01), key


def test_mock_v1ab_uses_the_wsen_hids_and_drops_the_hts_key(board_module):  # noqa: F811
    old = '{"rev": 121, "tc": {"hid": {"g": 1.0, "o": 0.0}, "hts": {"g": 1.0, "o": -3.0}}}'

    def drift(steami):
        steami.wsen_pads().set_temp_offset(4.0)  # a stale correction: reset by the tool

    s, tc = run_tool(board_module, "V1a/V1b", old, before=drift)
    assert sorted(tc) == ["hid", "ism", "mag", "pad"]  # never "hts"
    assert tc["hid"] == {"g": 1.0, "o": 0.0}
    ref = s.steami.wsen_hids().temperature()
    assert s.steami.wsen_pads().temperature() == pytest.approx(ref, abs=0.01)
    assert tc["pad"]["o"] == pytest.approx(ref - 25.0, abs=0.01)  # raw fake reading: 25 C
    # After a reset, steami applies "hid", not the stale legacy correction.
    # The tool saved through its own SteamiConfig: the board reads the zone
    # again at startup.
    s.steami._config_tried = False
    s.steami._config = None
    s.steami._calibration_tried = []
    assert s.steami.calibrate(s.const.Chip.WSEN_HIDS) is True
    assert s.steami.wsen_hids()._temp_offset == 0.0


def test_mock_measures_without_a_previous_calibration(board_module):  # noqa: F811
    s = Setup(board_module, release="V1c")
    s.bridge = WritableBridge(True, '{"rev": 131}')
    s.steami._bridge = s.bridge
    s.steami.lis2mdl().set_temp_offset(5.0)  # applied before the tool runs
    runpy.run_path(str(TOOL), run_name="__main__")
    tc = json.loads(s.bridge.config)["tc"]
    lis = s.steami.lis2mdl()
    lis.set_temp_offset(0.0)
    raw = lis.temperature()
    assert raw + tc["mag"]["o"] == pytest.approx(s.steami.bme280().temperature(), abs=0.01)


def run_stopped(board_module, capsys, missing, zone, config, bridge=None, before=None):  # noqa: F811
    """Run the tool until it stops; return the bridge and what it printed.

    The STeaMi firmware never prints the value of a SystemExit, so the tool
    must print its message itself before a bare `raise SystemExit`.
    """
    s = Setup(board_module, release="V1c", missing=missing)
    s.bridge = bridge if bridge is not None else WritableBridge(zone, config)
    s.steami._bridge = s.bridge
    if before is not None:
        before(s.steami)
    with pytest.raises(SystemExit) as stop:
        runpy.run_path(str(TOOL), run_name="__main__")
    assert stop.value.code is None
    return s.bridge, capsys.readouterr().out


def test_mock_unknown_release_writes_nothing(board_module, capsys):  # noqa: F811
    bridge, out = run_stopped(board_module, capsys, ("BME280",), False, "")
    assert 'Unknown board release: call Steami.begin("V1c") (or "V1b", "V1a").' in out
    assert bridge.config == ""


def test_mock_prints_why_there_is_no_config_zone(board_module, capsys):  # noqa: F811
    bridge, out = run_stopped(board_module, capsys, (), False, "")
    assert "No config zone: update the DAPLink firmware of the board." in out
    assert bridge.config == ""


def test_mock_prints_why_the_reference_is_missing(board_module, capsys):  # noqa: F811
    bridge, out = run_stopped(board_module, capsys, ("BME280",), True, '{"rev": 131}')
    assert "The reference sensor bme280 does not answer." in out
    assert bridge.config == '{"rev": 131}'


def test_mock_prints_why_the_bridge_is_missing(board_module, capsys):  # noqa: F811
    # The message of calibrate_temperature.ino, not the one of an old firmware.
    bridge = WritableBridge(False, "", present=False)
    bridge, out = run_stopped(board_module, capsys, (), False, "", bridge=bridge)
    assert "DAPLink bridge not detected." in out
    assert "update the DAPLink firmware" not in out
    assert bridge.config == ""


def test_mock_a_bridge_with_another_who_am_i_is_not_detected(board_module, capsys):  # noqa: F811
    # bridge.begin() of calibrate_temperature.ino also checks the WHO_AM_I.
    bridge = WritableBridge(True, '{"rev": 131}', who_am_i=0x00)
    bridge, out = run_stopped(board_module, capsys, (), True, "", bridge=bridge)
    assert "DAPLink bridge not detected." in out
    assert bridge.config == '{"rev": 131}'


def test_mock_a_zone_that_is_not_an_object_is_not_a_missing_zone(board_module, capsys):  # noqa: F811
    # Steami.config() gives None for a zone holding valid JSON that is not an
    # object; the firmware has the zone, so updating it would not help.
    bridge, out = run_stopped(board_module, capsys, (), True, "[]")
    assert "The config zone does not hold valid JSON: nothing changed." in out
    assert "update the DAPLink firmware" not in out
    assert bridge.config == "[]"


class StartupFailBridge(WritableBridge):
    """A config zone whose first read fails on the bus, as at a busy startup."""

    def __init__(self, zone, config):
        super().__init__(zone, config)
        self.failed = False

    def read_config(self):
        if not self.failed:
            self.failed = True
            raise OSError(5)  # EIO
        return super().read_config()


def test_mock_calibrates_after_a_failed_read_at_startup(board_module, capsys):  # noqa: F811
    # Steami.config() gives None after a failed read at startup, and keeps
    # it: the tool reads the zone itself instead of blaming the firmware.
    s = Setup(board_module, release="V1c")
    s.bridge = StartupFailBridge(True, '{"rev": 131}')
    s.steami._bridge = s.bridge
    runpy.run_path(str(TOOL), run_name="__main__")
    out = capsys.readouterr().out
    assert s.steami.config() is None
    assert "update the DAPLink firmware" not in out
    assert "Calibration saved." in out
    saved = json.loads(s.bridge.config)
    assert saved["rev"] == 131  # the other settings are kept
    assert sorted(saved["tc"]) == ["bme", "ism", "mag"]


def fail_reading(name):
    """A `before` hook: the temperature reading of `name` fails on the bus."""

    def before(steami):
        def read_failed():
            raise OSError(5)  # EIO

        getattr(steami, name)().temperature = read_failed

    return before


def test_mock_a_failed_reading_saves_nothing(board_module, capsys):  # noqa: F811
    # calibrate_temperature.ino prints the same line when the LIS2MDL gives NAN.
    bridge, out = run_stopped(
        board_module, capsys, (), True, '{"rev": 131}', before=fail_reading("lis2mdl")
    )
    assert "  lis2mdl   : read failed, nothing saved." in out
    assert "Calibration saved." not in out
    assert bridge.config == '{"rev": 131}'


def test_mock_a_failed_reference_reading_saves_nothing(board_module, capsys):  # noqa: F811
    bridge, out = run_stopped(
        board_module, capsys, (), True, '{"rev": 131}', before=fail_reading("bme280")
    )
    assert "The reference sensor bme280 does not answer." in out
    assert bridge.config == '{"rev": 131}'


class FailingBridge(WritableBridge):
    """A config zone whose next `fails` writes fail after the erase."""

    def __init__(self, zone, config, fails):
        super().__init__(zone, config)
        self.fails = fails

    def write_config(self, data):
        if self.fails:
            self.fails -= 1
            raise OSError("DAPLink config write error: 0x02")
        super().write_config(data)


def run_failing(board_module, fails, capsys):  # noqa: F811
    s = Setup(board_module, release="V1c")
    s.bridge = FailingBridge(True, '{"rev": 131}', fails)
    s.steami._bridge = s.bridge
    try:
        runpy.run_path(str(TOOL), run_name="__main__")
    except SystemExit:
        return s, capsys.readouterr().out, True
    return s, capsys.readouterr().out, False


def test_mock_saves_again_after_a_failed_write(board_module, capsys):  # noqa: F811
    s, out, stopped = run_failing(board_module, 1, capsys)
    assert not stopped
    assert "Save failed: the write failed after the erase" in out
    assert "Saving again..." in out
    assert "Calibration saved." in out
    assert sorted(json.loads(s.bridge.config)["tc"]) == ["bme", "ism", "mag"]


def test_mock_says_the_zone_may_be_empty_after_failed_writes(board_module, capsys):  # noqa: F811
    s, out, stopped = run_failing(board_module, 3, capsys)
    assert stopped
    assert out.count("Save failed: the write failed after the erase") == 3
    assert "The config zone may now be empty" in out
    assert "Calibration saved." not in out
    assert s.bridge.config == ""


class FlakyBridge(WritableBridge):
    """Reads of the zone that fail: `empty_reads` reads give an empty zone."""

    def __init__(self, zone, config):
        super().__init__(zone, config)
        self.empty_reads = 0

    def read_config(self):
        if self.empty_reads:
            self.empty_reads -= 1
            return b""
        return super().read_config()


def run_flaky(board_module, empty_reads, config='{"rev": 131}'):  # noqa: F811
    s = Setup(board_module, release="V1c")
    s.bridge = FlakyBridge(True, config)
    s.steami._bridge = s.bridge
    s.steami.config()  # the board reads the zone at startup
    s.bridge.empty_reads = empty_reads
    return s


def test_mock_reads_an_empty_zone_again_then_finds_it(board_module, capsys):  # noqa: F811
    s = run_flaky(board_module, 2)
    runpy.run_path(str(TOOL), run_name="__main__")
    assert "The config zone is empty" not in capsys.readouterr().out
    saved = json.loads(s.bridge.config)
    assert saved["rev"] == 131  # the other settings are kept
    assert "tc" in saved


def test_mock_refuses_a_zone_that_reads_empty_but_held_settings(board_module, capsys):  # noqa: F811
    s = run_flaky(board_module, 3)
    with pytest.raises(SystemExit):
        runpy.run_path(str(TOOL), run_name="__main__")
    out = capsys.readouterr().out
    assert (
        "The config zone reads empty, but the board read it at startup: "
        "nothing changed, reset the board and try again."
    ) in out
    assert s.bridge.config == '{"rev": 131}'


@pytest.mark.parametrize("content", ['{"rev": 131', "garbage"])
def test_mock_refuses_a_zone_that_is_not_valid_json(board_module, capsys, content):  # noqa: F811
    s = Setup(board_module, release="V1c")
    s.bridge = WritableBridge(True, content)
    s.steami._bridge = s.bridge
    with pytest.raises(SystemExit):
        runpy.run_path(str(TOOL), run_name="__main__")
    out = capsys.readouterr().out
    assert "The config zone does not hold valid JSON: nothing changed." in out
    assert s.bridge.config == content  # never erased nor written


def test_mock_prints_the_values_like_the_arduino_sketch(board_module, capsys):  # noqa: F811
    # Serial.print(value, 2) of calibrate_temperature.ino: no padding before
    # the value, "  lis2mdl   : 25.00 C", never "  lis2mdl   :  25.00 C".
    run_tool(board_module, "V1c", '{"rev": 131}')
    out = capsys.readouterr().out
    assert re.search(r"^  lis2mdl   : \d+\.\d\d C -> offset [+-]\d+\.\d\d$", out, re.M)
    verification = out.split("Verification (after reload):")[1]
    lines = verification.strip("\n").split("\n")
    assert len(lines) == 3
    for name, line in zip(("bme280", "lis2mdl", "ism330dl"), lines):
        assert re.fullmatch(r"  {:10s}: \d+\.\d\d C".format(name), line), line


def test_mock_a_missing_sensor_does_not_answer_at_the_verification(board_module, capsys):  # noqa: F811
    # calibrate_temperature.ino lists every sensor at the verification.
    s = Setup(board_module, release="V1c", missing=("ISM330DL",))
    s.bridge = WritableBridge(True, '{"rev": 131}')
    s.steami._bridge = s.bridge
    runpy.run_path(str(TOOL), run_name="__main__")
    out = capsys.readouterr().out
    assert "  ism330dl  : does not answer, skipped\n" in out
    verification = out.split("Verification (after reload):")[1]
    assert "  ism330dl  : does not answer\n" in verification
    assert sorted(json.loads(s.bridge.config)["tc"]) == ["bme", "mag"]


class ReadBackBridge(WritableBridge):
    """A config zone whose reads after the write give `read_back`.

    `read_back` is an exception to raise, a content, or None for the
    content written.
    """

    def __init__(self, zone, config, read_back=None):
        super().__init__(zone, config)
        self.read_back = read_back
        self.written = False

    def write_config(self, data):
        super().write_config(data)
        self.written = True

    def read_config(self):
        if not self.written or self.read_back is None:
            return super().read_config()
        if isinstance(self.read_back, Exception):
            raise self.read_back
        return self.read_back


@pytest.mark.parametrize(
    "read_back",
    [OSError(5), '{"rev": 131'],
    ids=["bus error", "not valid JSON"],
)
def test_mock_says_when_the_zone_cannot_be_read_back(board_module, capsys, read_back):  # noqa: F811
    # The message of calibrate_temperature.ino when load() fails after the save.
    bridge = ReadBackBridge(True, '{"rev": 131}', read_back)
    bridge, out = run_stopped(board_module, capsys, (), True, "", bridge=bridge)
    assert "Calibration saved." in out
    assert "The config zone could not be read back." in out
    assert "Verification (after reload):" not in out
    assert sorted(json.loads(bridge.config)["tc"]) == ["bme", "ism", "mag"]


def test_mock_a_reading_that_fails_at_the_verification_does_not_answer(board_module, capsys):  # noqa: F811
    s = Setup(board_module, release="V1c")
    s.bridge = ReadBackBridge(True, '{"rev": 131}')
    s.steami._bridge = s.bridge
    lis = s.steami.lis2mdl()
    measured = lis.temperature

    def read_after_save():
        if s.bridge.written:
            raise OSError(5)  # EIO
        return measured()

    lis.temperature = read_after_save
    runpy.run_path(str(TOOL), run_name="__main__")
    out = capsys.readouterr().out
    assert "Calibration saved." in out
    verification = out.split("Verification (after reload):")[1]
    assert "  lis2mdl   : does not answer\n" in verification
    assert re.search(r"^  bme280    : \d", verification, re.M)
