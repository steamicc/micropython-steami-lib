"""Mock tests of steami.Microphone, the microphone function class (spec section 7).

The class runs over the real im34dt05 driver of lib/, itself over the fake
_im34dt05 C module of tests/fake_machine/im34dt05_cmod.py. time.sleep_ms is
replaced by a fake clock: each call advances the fake module by that many
ms and lets it publish its next level window.
"""

import math
import struct
import sys
import time
import types
from array import array
from pathlib import Path

import pytest

from tests.fake_machine.im34dt05_cmod import FakeIm34dt05
from tests.test_steami_board_mock import (  # noqa: F401 (board_module is a fixture)
    Setup,
    board_module,
)

ROOT = Path(__file__).parent.parent

# Golden line "sine1k_a0.1 vol=5 win=100" of lib/im34dt05/tests/host/golden.txt.
RMS0 = struct.unpack("<f", struct.pack("<I", 0x46B1FD3A))[0]
PEAK0 = 32188
SPL0 = 99.853
TOL_DB = 0.01
HZ = 440.0

E10 = (
    "[STeaMi] Microphone: the IMP34DT05 microphone (PDM, MIC_CLK PA3 / MIC_IN PA10) "
    "sent no sound. Check the board or try another one. (E10)"
)
E31 = (
    "[STeaMi] Microphone: not enough RAM for the microphone (about 7300 bytes). "
    "Create the Screen before the microphone in the program. (E31)"
)


def _forget_im34dt05():
    for name in list(sys.modules):
        if name == "im34dt05" or name.startswith("im34dt05."):
            del sys.modules[name]


@pytest.fixture
def mic(board_module, monkeypatch):  # noqa: F811 (the imported fixture)
    """A V1c found by probing, the fake C module and the Microphone class."""
    fake = FakeIm34dt05()
    monkeypatch.setitem(sys.modules, "_im34dt05", fake)
    monkeypatch.syspath_prepend(str(ROOT / "lib" / "im34dt05"))
    _forget_im34dt05()
    from steami.microphone import Microphone

    s = Setup(board_module, "V1c", config="", zone=False)
    s.board_module = board_module
    s.fake = fake
    s.Microphone = Microphone
    s.sleeps = []

    def sleep_ms(ms):
        s.sleeps.append(ms)
        fake.tick(ms)
        fake.publish()

    monkeypatch.setattr(time, "sleep_ms", sleep_ms)
    yield s
    s.steami.end()
    _forget_im34dt05()


def publish(s, *windows):
    s.fake.windows.extend(windows)
    for _ in windows:
        assert s.fake.publish()


def window_for_db_spl(db_spl, volume=5):
    """The mean square whose level reads db_spl at this volume (no offset)."""
    dbfs = db_spl + 20 * math.log10(2 * volume) - 120
    rms = 32768 * 10 ** (dbfs / 20) / math.sqrt(2)
    return rms * rms


def unknown(s):
    """The same board with nothing answering the probing: the release stays unknown."""
    board = Setup(s.board_module, "V1c", missing=("BME280",), config="", zone=False)
    assert board.steami.begin() == ""
    return board


def started(s):
    m = s.Microphone()
    assert m.begin()
    return m


def coded(s):
    return [line for line in s.lines if not line.startswith("[STeaMi] Board")]


# --------------------------------------------------
# Routing
# --------------------------------------------------


@pytest.mark.parametrize("release", ["V1a", "V1b", "V1c", "unknown"])
def test_mock_has_microphone(mic, release):
    if release == "unknown":
        s = unknown(mic)
    else:
        s = mic
        s.steami.begin(release)
    assert s.steami.has(s.const.Function.MICROPHONE)


def test_mock_microphone_works_on_an_unknown_release(mic):
    unknown(mic)
    m = mic.Microphone()
    assert m.begin()
    assert m.chip() == "IMP34DT05"


def test_mock_print_info_has_no_microphone(mic):
    started(mic)
    mic.steami.print_info()
    assert mic.lines
    assert not [line for line in mic.lines if "IMP34DT05" in line]


def test_mock_chip_and_status(mic):
    m = mic.Microphone()
    assert m.chip() == ""
    assert m.status() == mic.const.Status.NOT_STARTED
    assert m.begin()
    assert m.chip() == "IMP34DT05"
    assert m.is_available()
    assert m.error() == ""
    assert coded(mic) == []


# --------------------------------------------------
# Level
# --------------------------------------------------


def test_mock_read_golden_spl(mic):
    m = started(mic)
    publish(mic, (RMS0 * RMS0, PEAK0))
    assert abs(m.read() - SPL0) <= TOL_DB
    m.set_offset(3)
    assert m.offset() == 3
    assert isinstance(m.offset(), float)
    assert abs(m.read() - (SPL0 + 3)) <= TOL_DB
    assert abs(m.dbfs() - (SPL0 - 100)) <= TOL_DB
    assert m.peak() == PEAK0


def test_mock_read_waits_for_first_window(mic):
    mic.fake.publish_delay_ms = 30
    m = started(mic)
    mic.fake.windows.append((RMS0 * RMS0, PEAK0))
    assert abs(m.read() - SPL0) <= TOL_DB
    assert sum(mic.sleeps) == 30
    assert set(mic.sleeps) == {1}


def test_mock_read_nan_when_no_window_in_time(mic):
    m = started(mic)
    assert math.isnan(m.read())
    assert sum(mic.sleeps) == m.window() + 20
    # The first wait is over: the next read returns at once.
    mic.sleeps.clear()
    assert math.isnan(m.read())
    assert mic.sleeps == []


def test_mock_read_does_not_block_after_first(mic):
    m = started(mic)
    publish(mic, (RMS0 * RMS0, PEAK0))
    m.read()
    mic.sleeps.clear()
    for _ in range(3):
        assert not math.isnan(m.read())
        m.dbfs()
        m.peak()
        m.is_loud()
    assert mic.sleeps == []


def test_mock_read_repeats_last_window(mic):
    m = started(mic)
    publish(mic, (RMS0 * RMS0, PEAK0))
    first = m.read()
    assert not m.level_ready()
    assert m.read() == first
    publish(mic, (window_for_db_spl(60), 100))
    assert abs(m.read() - 60) <= TOL_DB
    assert abs(m.read() - 60) <= TOL_DB


def test_mock_level_ready_shared(mic):
    m1 = started(mic)
    m2 = started(mic)
    driver = mic.steami.imp34dt05()
    assert not m1.level_ready()
    publish(mic, (RMS0 * RMS0, PEAK0))
    # level_ready() does not consume.
    assert m1.level_ready()
    assert m1.level_ready()
    assert m2.level_ready()
    assert driver.level_ready()
    m2.read()
    assert not m1.level_ready()
    assert not m2.level_ready()
    assert not driver.level_ready()
    for name in ("dbfs", "peak", "is_loud"):
        publish(mic, (RMS0 * RMS0, PEAK0))
        assert m2.level_ready()
        getattr(m1, name)()
        assert not m2.level_ready()
        assert not driver.level_ready()
    publish(mic, (RMS0 * RMS0, PEAK0))
    driver.level()
    assert not m1.level_ready()


def test_mock_set_window_while_running(mic):
    m = started(mic)
    assert m.window() == 100
    publish(mic, (RMS0 * RMS0, PEAK0))
    before = m.read()
    m.set_window(200)
    assert m.window() == 200
    assert mic.fake.window_value == 200 * 16
    # The previous window until the module publishes one of the new length.
    assert m.read() == before
    assert mic.sleeps == []
    publish(mic, (window_for_db_spl(60), 100))
    assert abs(m.read() - 60) <= TOL_DB


def test_mock_set_window_is_clamped(mic):
    m = started(mic)
    m.set_window(0)
    assert m.window() == 1
    m.set_window(10000)
    assert m.window() == 4000


def test_mock_volume(mic):
    m = started(mic)
    assert m.volume() == 5
    assert m.set_volume(1)
    assert m.volume() == 1
    assert not m.set_volume(7)
    assert m.volume() == 1


def test_mock_volume_zero(mic):
    m = started(mic)
    assert m.set_volume(0)
    # The filter gain is 0: the module publishes silent windows.
    publish(mic, (0.0, 0))
    assert math.isnan(m.read())
    publish(mic, (0.0, 0))
    assert m.dbfs() == -120
    publish(mic, (0.0, 0))
    assert m.peak() == 0
    publish(mic, (0.0, 0))
    assert m.is_loud() is False
    assert math.isnan(m.frequency())
    assert mic.fake.called("frequency") == []
    assert coded(mic) == []


def test_mock_volume_change_keeps_the_last_window_at_its_volume(mic):
    # The last window was measured at volume 5: a new volume does not rescale it.
    m = started(mic)
    publish(mic, (window_for_db_spl(60), 100))
    assert m.set_volume(1)
    assert abs(m.read() - 60) <= TOL_DB
    # The next window is measured at volume 1 (gain 2 instead of 10): the same
    # samples read 14 dB louder in dB SPL.
    publish(mic, (window_for_db_spl(60), 100))
    assert abs(m.read() - (60 + 20 * math.log10(5))) <= TOL_DB


def test_mock_settings_do_not_start_the_microphone(mic):
    m = mic.Microphone()
    m.set_window(200)
    assert m.window() == 200
    assert m.set_volume(3) is True
    assert m.volume() == 3
    assert mic.fake.called("start") == []
    assert m.status() == mic.const.Status.NOT_STARTED
    # The first reading starts it, with the settings.
    assert m.level_ready() is False
    assert mic.fake.called("start") == [(0xFF,)]
    assert mic.fake.window_value == 200 * 16
    assert mic.fake.volume_value == 3
    assert m.status() == mic.const.Status.OK


def test_mock_settings_after_end_do_not_start_again(mic):
    m = started(mic)
    m.end()
    m.set_window(300)
    assert m.window() == 300
    assert m.set_volume(2)
    assert m.volume() == 2
    assert len(mic.fake.called("start")) == 1
    assert not mic.fake.is_running


def test_mock_settings_without_microphone(mic):
    # Arduino SteamiMicrophone does the same: False, nothing changed.
    mic.fake.start_error = OSError(19)
    m = mic.Microphone()
    assert m.set_volume(3) is True  # not tried yet: kept for the start
    assert m.set_volume(5) is True
    assert m.begin() is False
    assert m.set_volume(3) is False
    assert m.volume() == 5
    m.set_window(300)
    assert m.window() == 100
    other = mic.Microphone()
    assert other.set_volume(3) is False
    assert len(mic.fake.called("start")) == 1


def test_mock_window_and_slot_survive_steami_end(mic):
    m = started(mic)
    m.set_window(1000)
    assert mic.steami.imp34dt05().set_slot(1)
    mic.steami.end()
    mic.steami._i2c = mic.bus
    mic.steami._bridge = mic.bridge
    mic.steami.set_logger(mic.lines.append)
    assert m.begin() is True
    # The module kept its window and slot; the new driver says the same.
    assert m.window() == 1000
    assert mic.Microphone().window() == 1000
    assert mic.fake.window_value == 1000 * 16
    assert mic.fake.called("start")[-1] == (1,)
    # The first read waits for the first window of 1000 ms.
    mic.fake.publish_delay_ms = 900
    mic.fake.windows.append((window_for_db_spl(60), 100))
    assert abs(m.read() - 60) <= TOL_DB
    assert sum(mic.sleeps) == 900


# --------------------------------------------------
# Frequency and samples
# --------------------------------------------------


def test_mock_frequency(mic):
    m = started(mic)
    mic.fake.frequency_value = (HZ, window_for_db_spl(70))
    assert m.frequency() == HZ
    assert math.isnan(m.frequency(min_db=80))
    mic.fake.frequency_value = (float("nan"), window_for_db_spl(70))
    assert math.isnan(m.frequency())


def test_mock_frequency_threshold_includes_offset(mic):
    m = started(mic)
    mic.fake.frequency_value = (HZ, window_for_db_spl(49))
    assert math.isnan(m.frequency(min_db=50))
    m.set_offset(2)
    assert m.frequency(min_db=50) == HZ


def _frequency_collect(s, monkeypatch, error_after=None):
    """Replace gc.collect() of the driver: note how many frequency calls came
    before it, then set what the next one raises (None: nothing)."""
    collects = []

    def collect():
        collects.append(len(s.fake.called("frequency")))
        s.fake.errors["frequency"] = error_after

    device = sys.modules["im34dt05.device"]
    monkeypatch.setattr(device, "gc", types.SimpleNamespace(collect=collect), raising=False)
    return collects


def test_mock_frequency_collects_and_measures_again_after_memory_error(mic, monkeypatch):
    # Heap path (a call with too little C stack left): when the arrays do
    # not fit, the driver collects the heap and measures again; the program
    # goes on. On the V1c with the Screen running, the collect alone did not
    # help: the fix there is the stack path (#565).
    m = started(mic)
    mic.fake.frequency_value = (HZ, window_for_db_spl(70))
    collects = _frequency_collect(mic, monkeypatch)
    mic.fake.errors["frequency"] = MemoryError()
    assert m.frequency() == HZ
    assert collects == [1]  # after the call that failed, before the next one
    assert len(mic.fake.called("frequency")) == 2
    assert m.status() == mic.const.Status.OK
    assert coded(mic) == []


def test_mock_frequency_memory_error_twice_propagates(mic, monkeypatch):
    # On the heap path, the FFT arrays are borrowed per call, not the stream
    # buffers: no E31, the stream keeps running and the next frequency()
    # tries again.
    m = started(mic)
    mic.fake.frequency_value = (HZ, window_for_db_spl(70))
    collects = _frequency_collect(mic, monkeypatch, error_after=MemoryError())
    mic.fake.errors["frequency"] = MemoryError()
    with pytest.raises(MemoryError):
        m.frequency()
    assert collects == [1]
    assert len(mic.fake.called("frequency")) == 2
    assert m.status() == mic.const.Status.OK
    assert coded(mic) == []
    mic.fake.errors["frequency"] = None
    assert m.frequency() == HZ


def test_mock_frequency_does_not_collect_when_the_arrays_fit(mic, monkeypatch):
    m = started(mic)
    mic.fake.frequency_value = (HZ, window_for_db_spl(70))
    collects = _frequency_collect(mic, monkeypatch)
    assert m.frequency() == HZ
    assert collects == []


def test_mock_readinto_types(mic):
    m = started(mic)
    mic.fake.samples = [1, -2, 3]
    buf = array("h", [0] * 4)
    assert m.readinto(buf) == 4
    # The waiting samples were dropped: only new ones are copied.
    assert list(buf) == [0, 0, 0, 0]
    calls = [c for c in mic.fake.calls if c[0] in ("clear", "readinto")]
    assert calls == [("clear", ()), ("readinto", (4, True))]
    with pytest.raises(TypeError):
        m.readinto(bytearray(4))
    with pytest.raises(TypeError):
        m.readinto(array("b", [0] * 4))


def test_mock_readinto_zero_when_unavailable(mic):
    mic.fake.start_error = OSError(19)
    m = mic.Microphone()
    assert m.readinto(array("h", [0] * 4)) == 0


def test_mock_set_slot_semantics(mic):
    driver = mic.steami.imp34dt05()
    assert driver is not None
    assert driver.set_slot(0) is True
    assert driver.set_slot(1) is True
    assert driver.set_slot(0xFF) is True
    assert driver.set_slot(2) is False


def test_mock_accessor_is_the_shared_driver(mic):
    m = started(mic)
    assert mic.steami.imp34dt05() is mic.steami.imp34dt05()
    assert m._driver() is mic.steami.imp34dt05()
    assert len(mic.fake.called("start")) == 1


# --------------------------------------------------
# Restarts
# --------------------------------------------------


def test_mock_relaunch_when_not_alive(mic):
    fake = mic.fake
    m = started(mic)
    for i in range(5):
        publish(mic, (window_for_db_spl(50 + i), 100))
        m.read()
    assert fake.seq == 5
    fake.alive_value = False
    start = fake.start

    def restart(slot=0xFF):
        fake.alive_value = True
        return start(slot)

    fake.start = restart
    fake.publish_delay_ms = 30
    fake.windows.append((RMS0 * RMS0, PEAK0))
    value = m.read()
    assert abs(value - SPL0) <= TOL_DB
    assert len(fake.called("stop")) == 1
    assert len(fake.called("start")) == 2
    assert sum(mic.sleeps) == 30
    assert m.is_available()
    assert coded(mic) == []


def test_mock_relaunch_that_fails_gives_e10(mic):
    fake = mic.fake
    m = started(mic)
    publish(mic, (RMS0 * RMS0, PEAK0))
    m.read()
    fake.alive_value = False
    fake.start_error = OSError(19)
    assert math.isnan(m.read())
    assert math.isnan(m.read())
    assert m.peak() == 0
    assert m.is_loud() is False
    assert coded(mic) == [E10]
    assert m.status() == mic.const.Status.NOT_RESPONDING
    assert len(fake.called("stop")) == 1


def test_mock_no_relaunch_after_power_off(mic):
    m = started(mic)
    publish(mic, (RMS0 * RMS0, PEAK0))
    m.read()
    mic.steami.imp34dt05().power_off()
    assert math.isnan(m.read())
    assert math.isnan(m.dbfs())
    assert m.peak() == 0
    assert m.is_loud() is False
    assert m.level_ready() is False
    assert math.isnan(m.frequency())
    assert m.readinto(array("h", [0] * 4)) == 0
    assert len(mic.fake.called("start")) == 1
    assert mic.fake.called("power") == [(False,)]
    assert coded(mic) == []


def test_mock_begin_after_accessor_power_off(mic):
    fake = mic.fake
    old = started(mic)
    mic.steami.imp34dt05().power_off()
    m = mic.Microphone()
    assert m.begin()
    assert len(fake.called("start")) == 2
    assert fake.allocations == 1
    assert fake.is_running
    publish(mic, (RMS0 * RMS0, PEAK0))
    assert not math.isnan(m.read())
    assert not math.isnan(old.dbfs())


def test_mock_begin_again_after_its_own_power_off(mic):
    m = started(mic)
    mic.steami.imp34dt05().power_off()
    assert math.isnan(m.read())
    assert m.begin()
    assert mic.fake.is_running
    assert mic.fake.allocations == 1


def test_mock_memory_error_gives_no_memory(mic):
    mic.fake.start_error = MemoryError()
    m = mic.Microphone()
    assert m.begin() is False
    assert m.status() == mic.const.Status.NO_MEMORY
    assert m.error() == "no memory"
    assert not m.is_available()
    assert m.begin() is False
    assert coded(mic) == [E31]
    assert math.isnan(m.read())
    mic.fake.start_error = None
    assert m.begin() is True
    assert m.status() == mic.const.Status.OK
    assert mic.steami.imp34dt05() is not None
    assert coded(mic) == [E31]


def test_mock_steami_end_stops_microphone(mic):
    m = started(mic)
    publish(mic, (RMS0 * RMS0, PEAK0))
    m.read()
    mic.steami.end()
    assert len(mic.fake.called("stop")) == 1
    assert not mic.fake.is_running
    assert math.isnan(m.read())
    assert len(mic.fake.called("start")) == 1
    # Steami.end() forgot the bus and the logger: give them back.
    mic.steami._i2c = mic.bus
    mic.steami._bridge = mic.bridge
    mic.steami.set_logger(mic.lines.append)
    assert m.begin() is True
    assert mic.fake.is_running
    assert len(mic.fake.called("start")) == 2


def test_mock_restart_after_steami_end_collects_instead_of_e31(mic, monkeypatch):
    # H2B on the V1c (screen running): Steami.end(), then a new Microphone
    # whose first start found no hole for its last block (MemoryError with
    # 50 KB free). The driver collects the heap and starts again: no E31.
    started(mic)
    mic.steami.end()
    mic.steami._i2c = mic.bus
    mic.steami._bridge = mic.bridge
    mic.steami.set_logger(mic.lines.append)
    collects = []

    def collect():
        collects.append(len(mic.fake.called("start")))
        mic.fake.start_error = None

    device = sys.modules["im34dt05.device"]
    monkeypatch.setattr(device, "gc", types.SimpleNamespace(collect=collect), raising=False)
    mic.fake.start_error = MemoryError()
    m = mic.Microphone()
    assert m.begin() is True
    assert m.status() == mic.const.Status.OK
    assert collects == [2]  # after the start that failed, before the next one
    assert len(mic.fake.called("start")) == 3
    assert mic.fake.is_running
    assert coded(mic) == []


def test_mock_steami_end_without_microphone(mic):
    mic.steami.end()
    assert mic.fake.called("stop") == []


def test_mock_end_then_begin_restarts(mic):
    fake = mic.fake
    m = started(mic)
    publish(mic, (RMS0 * RMS0, PEAK0))
    m.read()
    m.end()
    assert m.status() == mic.const.Status.NOT_STARTED
    assert not fake.is_running
    assert len(fake.called("stop")) == 1
    assert m.begin()
    assert len(fake.called("start")) == 2
    assert fake.seq == 0
    assert not m.level_ready()
    # The first read after the restart waits for the new first window.
    fake.publish_delay_ms = 30
    fake.windows.append((window_for_db_spl(60), 100))
    assert abs(m.read() - 60) <= TOL_DB
    assert sum(mic.sleeps) == 30


@pytest.mark.parametrize("first_use", ["read", "level_ready"])
def test_mock_read_after_end_starts_again(mic, first_use):
    # end() leaves the status at NOT_STARTED: the next use starts the
    # microphone again, as for every class, and allocates its buffers again.
    fake = mic.fake
    m = started(mic)
    publish(mic, (RMS0 * RMS0, PEAK0))
    m.read()
    m.end()
    assert fake.allocated is False
    fake.publish_delay_ms = 30
    fake.windows.append((window_for_db_spl(60), 100))
    if first_use == "read":
        assert abs(m.read() - 60) <= TOL_DB
    else:
        assert m.level_ready() is False
        assert abs(m.read() - 60) <= TOL_DB
    assert m.status() == mic.const.Status.OK
    assert fake.is_running
    assert len(fake.called("stop")) == 1
    assert len(fake.called("start")) == 2
    # The stop freed the first buffers: one live allocation, never two.
    assert fake.allocated is True
    assert fake.allocations == 2
    assert coded(mic) == []


def test_mock_other_object_after_end(mic):
    # Another object, still OK, reads nan while the stream is stopped and
    # reads again once the ended object starts it at its next use.
    fake = mic.fake
    m = started(mic)
    other = started(mic)
    m.end()
    assert math.isnan(other.read())
    assert other.level_ready() is False
    assert len(fake.called("start")) == 1
    fake.windows.append((window_for_db_spl(60), 100))
    assert abs(m.read() - 60) <= TOL_DB
    publish(mic, (window_for_db_spl(70), 100))
    assert abs(other.read() - 70) <= TOL_DB
    assert len(fake.called("start")) == 2


def test_mock_failure_kept_until_end_or_begin(mic):
    # A microphone that did not answer is not probed again by the other
    # objects nor by the accessor, as Arduino SteamiMicrophone.
    mic.fake.start_error = OSError(19)
    m = mic.Microphone()
    assert m.begin() is False
    other = mic.Microphone()
    assert math.isnan(other.read())
    assert other.level_ready() is False
    assert other.status() == mic.const.Status.NOT_RESPONDING
    assert mic.steami.imp34dt05() is None
    assert len(mic.fake.called("start")) == 1
    assert coded(mic) == [E10]
    # An explicit begin() probes again.
    mic.fake.start_error = None
    assert other.begin() is True
    assert len(mic.fake.called("start")) == 2
    assert mic.steami.imp34dt05() is not None


def test_mock_end_forgets_the_failure(mic):
    mic.fake.start_error = OSError(19)
    m = mic.Microphone()
    assert m.begin() is False
    m.end()
    mic.fake.start_error = None
    other = mic.Microphone()
    publish_later = (window_for_db_spl(60), 100)
    mic.fake.windows.append(publish_later)
    assert abs(other.read() - 60) <= TOL_DB
    assert len(mic.fake.called("start")) == 2


def test_mock_failed_restart_is_kept(mic):
    fake = mic.fake
    m = started(mic)
    fake.alive_value = False
    fake.start_error = OSError(19)
    assert math.isnan(m.read())
    starts = len(fake.called("start"))
    other = mic.Microphone()
    assert math.isnan(other.read())
    assert mic.steami.imp34dt05() is None
    assert len(fake.called("start")) == starts


def _fail_restart_after_power_off(s):
    # The microphone sleeps (buffers kept), then its restart fails: the
    # failure is kept in the cache, the buffers are still allocated.
    m = started(s)
    s.steami.imp34dt05().power_off()
    s.fake.start_error = OSError(19)
    assert s.steami.imp34dt05() is None
    assert s.fake.allocated
    return m


def test_mock_steami_end_frees_after_a_failed_restart(mic):
    _fail_restart_after_power_off(mic)
    mic.steami.end()
    assert len(mic.fake.called("stop")) == 1
    assert mic.fake.allocated is False


def test_mock_end_frees_after_a_failed_restart(mic):
    _fail_restart_after_power_off(mic)
    other = mic.Microphone()
    assert other.begin() is False
    assert mic.fake.allocated
    other.end()
    assert len(mic.fake.called("stop")) == 1
    assert mic.fake.allocated is False


def test_mock_accessor_restarts_after_end(mic):
    # As Arduino steamiImp34dt05(): the accessor returns a running driver.
    m = started(mic)
    m.end()
    driver = mic.steami.imp34dt05()
    assert driver is not None
    assert driver.is_running()
    assert len(mic.fake.called("start")) == 2


def test_mock_start_twice_idempotent(mic):
    started(mic)
    m2 = started(mic)
    assert m2.begin()
    assert len(mic.fake.called("start")) == 1
    assert mic.fake.allocations == 1


def test_mock_e10_text(mic):
    mic.fake.start_error = OSError(19)
    m = mic.Microphone()
    assert m.begin() is False
    assert m.status() == mic.const.Status.NOT_RESPONDING
    assert m.error() == "no answer"
    assert coded(mic) == [E10]
    assert math.isnan(m.read())


def test_mock_accessor_none_when_silent(mic):
    mic.fake.start_error = OSError(19)
    assert mic.steami.imp34dt05() is None


def test_mock_memory_error_on_restart_gives_no_memory(mic):
    m = started(mic)
    m.end()
    mic.fake.start_error = MemoryError()
    assert m.begin() is False
    assert m.status() == mic.const.Status.NO_MEMORY
    assert coded(mic) == [E31]
    mic.fake.start_error = None
    assert m.begin() is True
    assert mic.fake.is_running
