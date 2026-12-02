"""Mock tests of the persistent dB SPL offset of the microphone (spec decision D4).

steami_config stores it under the "mi" key as {"o": <dB>}, the format of the
Arduino SteamiConfig. Steami.calibrate(Chip.IMP34DT05) applies it once to the
shared IMP34DT05 driver (set_level_offset()), for every Microphone object and
for Steami.imp34dt05(); the offset of Microphone.set_offset() adds on top.
"""

import json
import math
import runpy
from pathlib import Path

import pytest

from tests.test_steami_board_mock import board_module  # noqa: F401 (a fixture)
from tests.test_steami_config_calibration_mock import FakeBridge as ZoneBridge
from tests.test_steami_config_calibration_mock import cfg, stored  # noqa: F401 (cfg is a fixture)
from tests.test_steami_microphone_mock import (  # noqa: F401 (mic is a fixture)
    HZ,
    PEAK0,
    RMS0,
    SPL0,
    TOL_DB,
    mic,
    publish,
    window_for_db_spl,
)

EXAMPLE = Path(__file__).parent.parent / "lib/steami_config/examples/calibrate_microphone.py"

GOLDEN = (RMS0 * RMS0, PEAK0)  # reads SPL0 dB SPL at volume 5, without offset

STORED = 2.5  # dB, the offset of MI_ZONE
MI_ZONE = '{"mi": {"o": 2.5}}'

MALFORMED = ['{"mi": {"o": "x"}}', '{"mi": {}}', '{"mi": 3}', '{"mi": {"o": true}}']


@pytest.fixture
def board(mic):  # noqa: F811 (the imported fixture)
    """The V1c and microphone of the mic fixture, with a config zone (empty)."""
    mic.bridge = ZoneBridge()
    mic.steami._bridge = mic.bridge
    return mic


def zone(s, text):
    s.bridge.config = text.encode()


def started(s):
    m = s.Microphone()
    assert m.begin()
    return m


class LevelDriver:
    """Stands for the IMP34DT05 driver: only its level offset."""

    def __init__(self):
        self.offsets = []

    def set_level_offset(self, db):
        self.offsets.append(db)


# --------------------------------------------------
# steami_config
# --------------------------------------------------


def test_mock_mi_round_trip(cfg):  # noqa: F811 (the imported fixture)
    bridge = ZoneBridge()
    config = cfg.SteamiConfig(bridge)
    config.set_microphone_calibration(3)
    config.save()
    assert bridge.config == b'{"mi":{"o":3.0}}'
    assert stored(bridge) == {"mi": {"o": 3.0}}

    reloaded = cfg.SteamiConfig(bridge)
    reloaded.load()
    cal = reloaded.get_microphone_calibration()
    assert cal == {"offset": 3.0}
    assert isinstance(cal["offset"], float)


def test_mock_mi_default_offset_is_zero(cfg):  # noqa: F811
    config = cfg.SteamiConfig(ZoneBridge())
    config.set_microphone_calibration()
    assert config.get_microphone_calibration() == {"offset": 0.0}


def test_mock_mi_reads_the_arduino_json(cfg):  # noqa: F811
    # The Arduino SteamiConfig writes a whole offset without a decimal point.
    config = cfg.SteamiConfig(ZoneBridge(b'{"mi":{"o":3}}'))
    config.load()
    cal = config.get_microphone_calibration()
    assert cal == {"offset": 3.0}
    assert isinstance(cal["offset"], float)


def test_mock_mi_clear(cfg):  # noqa: F811
    config = cfg.SteamiConfig(ZoneBridge())
    config.clear_microphone_calibration()  # nothing stored: no error
    config.set_microphone_calibration(-2.5)
    config.clear_microphone_calibration()
    assert config.get_microphone_calibration() is None
    assert config.is_empty()


def test_mock_mi_absent_is_none(cfg):  # noqa: F811
    config = cfg.SteamiConfig(ZoneBridge(b'{"rev":131}'))
    config.load()
    driver = LevelDriver()
    assert config.get_microphone_calibration() is None
    assert config.apply_microphone_calibration(driver) is False
    assert driver.offsets == []


def test_mock_apply_microphone_calibration(cfg):  # noqa: F811
    config = cfg.SteamiConfig(ZoneBridge(b'{"mi":{"o":-1.5}}'))
    config.load()
    driver = LevelDriver()
    assert config.apply_microphone_calibration(driver) is True
    assert driver.offsets == [-1.5]


@pytest.mark.parametrize("text", MALFORMED)
def test_mock_mi_malformed_get_is_none(cfg, text):  # noqa: F811
    config = cfg.SteamiConfig(ZoneBridge(text.encode()))
    config.load()
    driver = LevelDriver()
    assert config.get_microphone_calibration() is None
    assert config.apply_microphone_calibration(driver) is False
    assert driver.offsets == []


def test_mock_other_keys_untouched(cfg):  # noqa: F811
    others = {
        "rev": 131,
        "tc": {"bme": {"g": 1.0, "o": -0.5}},
        "cm": {"hx": 12.3, "hy": -5.1, "hz": 0.8, "sx": 1.01, "sy": 0.98, "sz": 1.0},
        "ca": {"ox": 0.01, "oy": -0.02, "oz": 0.03},
    }
    bridge = ZoneBridge(json.dumps(others).encode())
    config = cfg.SteamiConfig(bridge)
    config.load()
    config.set_microphone_calibration(4.0)
    config.save()
    assert stored(bridge) == dict(others, mi={"o": 4.0})

    config.load()
    config.clear_microphone_calibration()
    config.save()
    assert stored(bridge) == others


# --------------------------------------------------
# Steami.calibrate(Chip.IMP34DT05)
# --------------------------------------------------


def test_mock_calibrate_applies_mi(board):
    zone(board, MI_ZONE)
    m = started(board)
    publish(board, GOLDEN)
    assert abs(m.read() - (SPL0 + STORED)) <= TOL_DB
    assert board.steami.calibrated(board.const.Chip.IMP34DT05)
    assert board.steami.imp34dt05().level_offset() == STORED
    assert m.offset() == 0.0  # the stored offset is the driver's, not this object's


def test_mock_offset_adds_to_calibration(board):
    zone(board, MI_ZONE)
    m = started(board)
    m.set_offset(1)
    publish(board, GOLDEN)
    assert abs(m.read() - (SPL0 + STORED + 1)) <= TOL_DB


def test_mock_every_microphone_object_gets_the_calibration(board):
    zone(board, MI_ZONE)
    first = started(board)
    second = started(board)
    publish(board, GOLDEN)
    assert abs(first.read() - (SPL0 + STORED)) <= TOL_DB
    assert abs(second.read() - (SPL0 + STORED)) <= TOL_DB


def test_mock_accessor_applies_calibration(board):
    zone(board, MI_ZONE)
    driver = board.steami.imp34dt05()  # no Microphone object
    assert driver.level_offset() == STORED
    assert board.steami.calibrated(board.const.Chip.IMP34DT05)


def test_mock_calibrate_once(board):
    zone(board, MI_ZONE)
    chip = board.const.Chip.IMP34DT05
    assert board.steami.calibrate(chip) is True
    driver = board.steami.imp34dt05()
    driver.set_level_offset(0.0)  # as the calibration example does
    assert board.steami.calibrate(chip) is True  # tried already: not applied again
    assert driver.level_offset() == 0.0


def test_mock_calibrate_without_mi(board):
    zone(board, '{"rev": 131}')
    m = started(board)
    publish(board, GOLDEN)
    assert abs(m.read() - SPL0) <= TOL_DB
    assert board.steami.calibrate(board.const.Chip.IMP34DT05) is False
    assert not board.steami.calibrated(board.const.Chip.IMP34DT05)


@pytest.mark.parametrize("text", MALFORMED)
def test_mock_mi_malformed(board, text):
    zone(board, text)
    m = started(board)
    chip = board.const.Chip.IMP34DT05
    assert board.steami.config().get_microphone_calibration() is None
    assert board.steami.calibrate(chip) is False
    assert not board.steami.calibrated(chip)
    assert board.steami.imp34dt05().level_offset() == 0
    publish(board, GOLDEN)
    assert abs(m.read() - SPL0) <= TOL_DB


def test_mock_frequency_threshold_includes_the_stored_offset(board):
    # The threshold of frequency() compares the dB SPL with the stored "mi"
    # offset of the driver, as read() gives it.
    zone(board, MI_ZONE)
    m = started(board)
    board.fake.frequency_value = (HZ, window_for_db_spl(48))  # 50.5 with the offset
    assert m.frequency(min_db=50) == HZ
    assert math.isnan(m.frequency(min_db=51))


def runs_at_each_read(s):
    """Whether the stream ran at each read of the config zone, in order."""
    runs = []
    read_config = s.bridge.read_config

    def read():
        runs.append(s.fake.is_running)
        return read_config()

    s.bridge.read_config = read
    return runs


# The config zone comes through the DAPLink bridge (about 0.5 s on a board
# whose zone is written), far longer than the ring holds (64 ms): read while
# the stream runs, it would hand the program a full ring and thousands of
# overruns(). A forced release reads no config to detect the board.
@pytest.mark.parametrize("forced", [False, True])
def test_mock_accessor_reads_the_zone_before_the_stream(board, forced):
    zone(board, '{"rev": 131, "mi": {"o": 2.5}}')
    runs = runs_at_each_read(board)
    if forced:
        board.steami.begin("V1c")
    driver = board.steami.imp34dt05()
    assert driver.level_offset() == STORED
    assert runs == [False]


@pytest.mark.parametrize("forced", [False, True])
def test_mock_begin_reads_the_zone_before_the_stream(board, forced):
    zone(board, '{"rev": 131, "mi": {"o": 2.5}}')
    runs = runs_at_each_read(board)
    if forced:
        board.steami.begin("V1c")
    started(board)
    assert board.steami.calibrated(board.const.Chip.IMP34DT05)
    assert runs == [False]


def test_mock_steami_end_forgets_the_stored_offset(board):
    # The settings of the driver outlive Steami.end(); its calibration does
    # not, as under Arduino.
    zone(board, MI_ZONE)
    driver = board.steami.imp34dt05()
    assert driver.level_offset() == STORED
    board.steami.end()
    assert driver.level_offset() == 0.0


def test_mock_steami_end_forgets_the_stored_offset_after_a_failed_restart(board):
    # The failed restart keeps None as the driver until Steami.end(): the
    # calibration offset is forgotten all the same.
    zone(board, MI_ZONE)
    driver = board.steami.imp34dt05()
    assert driver.level_offset() == STORED
    driver.power_off()
    board.fake.start_error = OSError(19)
    assert board.steami.imp34dt05() is None
    board.steami.end()
    assert driver.level_offset() == 0.0
    assert board.fake.allocated is False


# --------------------------------------------------
# Example calibrate_microphone.py
# --------------------------------------------------


def test_mock_example_saves_the_offset(board, capsys):
    # A previous calibration is in the zone: the example measures without it.
    zone(board, '{"rev":131,"name":"STeaMi-01","mi":{"o":5.0}}')
    board.fake.windows.extend([GOLDEN] * 60)
    runpy.run_path(str(EXAMPLE), run_name="__main__")
    out = capsys.readouterr().out
    offset = stored(board.bridge)["mi"]["o"]
    assert offset == pytest.approx(70.0 - SPL0, abs=TOL_DB)
    assert stored(board.bridge)["rev"] == 131  # the other settings are kept
    assert stored(board.bridge)["name"] == "STeaMi-01"
    assert "Calibration saved." in out
    assert "  before: {:.1f} dB SPL -> offset {:+.1f} dB".format(SPL0, 70.0 - SPL0) in out
    assert "  after: 70.0 dB SPL" in out
    assert board.steami.imp34dt05().level_offset() == pytest.approx(offset)


def test_mock_example_saves_nothing_without_a_level(board, capsys):
    zone(board, '{"rev":131}')
    board.fake.windows.extend([(math.nan, 0)] * 60)
    with pytest.raises(SystemExit):
        runpy.run_path(str(EXAMPLE), run_name="__main__")
    assert "No level measured: nothing saved." in capsys.readouterr().out
    assert board.bridge.clears == 0
    assert board.bridge.config == b'{"rev":131}'
