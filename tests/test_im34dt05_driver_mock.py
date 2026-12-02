"""Mock tests of the im34dt05 Python driver (IMP34DT05 PDM microphone).

The driver runs over the private C module _im34dt05, replaced here by the
fake of tests/fake_machine/im34dt05_cmod.py. The dB formulas are checked
against the 54 level lines of the golden vectors (spec annex A.2), produced
by the Arduino driver: dbfs0 and spl0 within 0.01 dB.
"""

import importlib
import math
import re
import struct
import sys
import types
from array import array
from pathlib import Path

import pytest

from tests.fake_machine.im34dt05_cmod import FakeIm34dt05
from tests.runner.executor import cleanup_driver, load_driver_mock

GOLDEN = Path(__file__).parent.parent / "lib" / "im34dt05" / "tests" / "host" / "golden.txt"

_LEVEL_LINE = re.compile(
    r"^(\S+)\s+vol=(\d)\s+win=(\d+)\s.*rms0=([0-9a-f]{8})\(.*"
    r"dbfs0=(-?[0-9.]+)\s+spl0=(-?[0-9.]+)"
)


def _golden_levels():
    cases = []
    for line in GOLDEN.read_text(encoding="utf-8").splitlines():
        m = _LEVEL_LINE.match(line)
        if m:
            name, vol, win, bits, dbfs0, spl0 = m.groups()
            rms0 = struct.unpack("<f", struct.pack("<I", int(bits, 16)))[0]
            cases.append(
                pytest.param(rms0, int(vol), float(dbfs0), float(spl0), id=f"{name}-v{vol}-w{win}")
            )
    return cases


GOLDEN_LEVELS = _golden_levels()

TOL_DB = 0.01  # MicroPython against Arduino, spec annex A.2
TOL = 0.001
OFFSET_DB = 2.5


@pytest.fixture
def load(monkeypatch):
    """Import the driver over a new fake module; return (im34dt05, fake)."""

    def _load(has_diag=False):
        fake = FakeIm34dt05(has_diag=has_diag)
        monkeypatch.setitem(sys.modules, "_im34dt05", fake)
        load_driver_mock("im34dt05", None)
        return importlib.import_module("im34dt05"), fake

    yield _load
    cleanup_driver("im34dt05")


@pytest.fixture
def mic(load):
    """A driver object and the fake module under it."""
    im34dt05, fake = load()
    return im34dt05.IMP34DT05(), fake


def _publish(fake, *windows):
    fake.windows.extend(windows)
    for _ in windows:
        assert fake.publish()


# --- Module functions --------------------------------------------------------


def test_mock_golden_has_the_54_level_lines():
    assert len(GOLDEN_LEVELS) == 54


@pytest.mark.parametrize(("rms0", "vol", "dbfs0", "spl0"), GOLDEN_LEVELS)
def test_mock_db_golden(load, rms0, vol, dbfs0, spl0):
    im34dt05, _ = load()
    dbfs = im34dt05.rms_to_dbfs(rms0)
    assert abs(dbfs - dbfs0) <= TOL_DB
    assert abs(im34dt05.db_spl_from_dbfs(dbfs, vol) - spl0) <= TOL_DB
    assert abs(im34dt05.db_spl_from_dbfs(dbfs, vol, 3) - (spl0 + 3)) <= TOL_DB


def test_mock_rms_to_dbfs_floor(load):
    im34dt05, _ = load()
    assert im34dt05.rms_to_dbfs(0) == -120
    assert im34dt05.rms_to_dbfs(1e-9) == -120
    assert math.isnan(im34dt05.rms_to_dbfs(float("nan")))


def test_mock_db_spl_volume_zero_is_nan(load):
    im34dt05, _ = load()
    assert math.isnan(im34dt05.db_spl_from_dbfs(-10, 0))


def test_mock_level_at_volume_zero(mic):
    dev, fake = mic
    assert dev.set_volume(0)
    assert dev.begin()
    _publish(fake, (1.0e6, 1000))
    rms, peak, dbfs, db_spl = dev.level()
    assert rms == 1000
    assert peak == 1000
    assert not math.isnan(dbfs)
    assert math.isnan(db_spl)


def test_mock_compute_rms(load):
    im34dt05, _ = load()
    assert abs(im34dt05.compute_rms(array("h", [1000, -1000, 1000, -1000])) - 1000) <= TOL_DB
    assert im34dt05.compute_rms(array("h")) == 0


# --- Lifecycle ---------------------------------------------------------------


def test_mock_constructor_touches_no_hardware(mic):
    _, fake = mic
    assert fake.calls == []


def test_mock_begin_rejects_sample_rate(mic):
    dev, fake = mic
    assert dev.begin(8000) is False
    assert fake.called("start") == []


def test_mock_begin_false_on_oserror(mic):
    dev, fake = mic
    fake.start_error = OSError(19)
    assert dev.begin() is False
    assert dev.is_running() is False


def test_mock_begin_memory_error_propagates(mic):
    dev, fake = mic
    fake.start_error = MemoryError()
    with pytest.raises(MemoryError):
        dev.begin()


def _collect_frees(monkeypatch, fake, error_after=None):
    """Replace gc.collect() of the driver: log it, then let start() succeed.

    error_after: what start() raises after the collect (None: nothing).
    """
    device = sys.modules["im34dt05.device"]

    def collect():
        fake.calls.append(("gc.collect", ()))
        fake.start_error = error_after

    monkeypatch.setattr(device, "gc", types.SimpleNamespace(collect=collect), raising=False)


def _names(fake):
    return [name for name, _ in fake.calls if name in ("start", "gc.collect")]


def test_mock_begin_collects_and_starts_again_after_memory_error(mic, monkeypatch):
    # H2B on the V1c: the screen running, Steami.end(), then begin() raised
    # MemoryError with 50 KB free. The heap is collected only when a block
    # does not fit; a second start, on the collected heap, gets its blocks.
    dev, fake = mic
    _collect_frees(monkeypatch, fake)
    fake.start_error = MemoryError()
    assert dev.begin() is True
    assert _names(fake) == ["start", "gc.collect", "start"]
    assert dev.is_running()
    assert fake.allocations == 1


def test_mock_begin_memory_error_twice_propagates(mic, monkeypatch):
    dev, fake = mic
    _collect_frees(monkeypatch, fake, error_after=MemoryError())
    fake.start_error = MemoryError()
    with pytest.raises(MemoryError):
        dev.begin()
    assert _names(fake) == ["start", "gc.collect", "start"]
    assert dev.is_running() is False


def test_mock_begin_oserror_after_the_collect_is_false(mic, monkeypatch):
    dev, fake = mic
    _collect_frees(monkeypatch, fake, error_after=OSError(19))
    fake.start_error = MemoryError()
    assert dev.begin() is False
    assert _names(fake) == ["start", "gc.collect", "start"]


def test_mock_begin_does_not_collect_when_the_buffers_fit(mic, monkeypatch):
    dev, fake = mic
    _collect_frees(monkeypatch, fake)
    assert dev.begin() is True
    assert _names(fake) == ["start"]


def test_mock_begin_on_oserror_does_not_collect(mic, monkeypatch):
    dev, fake = mic
    _collect_frees(monkeypatch, fake)
    fake.start_error = OSError(19)
    assert dev.begin() is False
    assert _names(fake) == ["start"]


def test_mock_begin_twice_keeps_stream(mic):
    dev, fake = mic
    assert dev.begin() is True
    assert dev.begin() is True
    assert fake.called("stop") == []
    assert fake.allocations == 1
    assert dev.is_running()


def test_mock_begin_on_running_stream_keeps_consumed_seq(mic):
    dev, fake = mic
    assert dev.begin()
    _publish(fake, (1.0, 1))
    dev.level()
    assert dev.begin()
    assert dev.level_ready() is False


def test_mock_settings_before_begin(mic):
    dev, fake = mic
    assert dev.set_volume(2)
    dev.set_level_window_ms(10)
    assert dev.set_slot(1)
    assert dev.begin()
    assert fake.volume_value == 2
    assert fake.window_value == 160
    assert fake.called("start") == [(1,)]
    assert dev.slot() == 1


def test_mock_begin_after_power_off(mic):
    dev, fake = mic
    assert dev.begin()
    dev.power_off()
    assert dev.is_running() is False
    assert dev.begin() is True
    assert fake.allocations == 1
    assert dev.is_running() is True


def test_mock_power_on_restarts_a_powered_off_stream(mic):
    dev, fake = mic
    assert dev.begin()
    dev.power_off()
    dev.power_on()
    assert dev.is_running()
    assert fake.allocations == 1
    assert fake.called("power") == [(False,), (True,)]


def test_mock_power_on_oserror_does_not_raise(mic):
    dev, fake = mic
    assert dev.begin()
    dev.power_off()
    fake.errors["power"] = OSError(110)
    dev.power_on()


def test_mock_end_stops_the_module(mic):
    dev, fake = mic
    assert dev.begin()
    dev.end()
    assert fake.called("stop") == [()]
    assert dev.is_running() is False


def test_mock_is_alive_follows_the_module(mic):
    dev, fake = mic
    assert dev.is_alive() is False
    assert dev.begin()
    assert dev.is_alive() is True
    fake.alive_value = False
    assert dev.is_alive() is False
    assert dev.is_running() is True


def test_mock_sample_rate(mic):
    dev, _ = mic
    assert dev.sample_rate() == 16000


# --- Level -------------------------------------------------------------------


READERS = ["rms", "peak", "level_dbfs", "level_db_spl", "level"]


@pytest.mark.parametrize("reader", READERS)
def test_mock_level_ready_consumed(mic, reader):
    dev, fake = mic
    assert dev.begin()
    assert dev.level_ready() is False
    _publish(fake, (1.0e6, 1234))
    assert dev.level_ready() is True
    getattr(dev, reader)()
    assert dev.level_ready() is False


def test_mock_level_ready_does_not_consume(mic):
    dev, fake = mic
    assert dev.begin()
    _publish(fake, (1.0e6, 1234))
    assert dev.level_ready() is True
    assert dev.level_ready() is True


def test_mock_level_before_first_window(mic):
    dev, _ = mic
    assert dev.begin()
    assert math.isnan(dev.rms())
    assert dev.peak() == 0
    assert math.isnan(dev.level_dbfs())
    assert math.isnan(dev.level_db_spl())
    rms, peak, dbfs, db_spl = dev.level()
    assert math.isnan(rms)
    assert peak == 0
    assert math.isnan(dbfs)
    assert math.isnan(db_spl)


def test_mock_level_ready_stays_false_after_end(mic):
    # The real module frees its level at stop(): seq goes back to 0, which
    # the driver must not take for a new window.
    drv, fake = mic
    assert drv.begin()
    _publish(fake, (1.0e6, 1000), (1.0e6, 1000))
    drv.level()
    drv.end()
    assert fake.level()[2] == 0
    assert drv.level_ready() is False
    assert math.isnan(drv.level()[0])
    assert drv.readinto(array("h", [0] * 4), True) == 0


def test_mock_level_uses_the_volume_of_its_window(mic):
    # A volume set after a window does not rescale it: its dB SPL stays.
    drv, fake = mic
    assert drv.begin()
    _publish(fake, (1.0e6, 1000))
    before = drv.level_db_spl()
    assert drv.set_volume(1)
    assert abs(drv.level_db_spl() - before) <= TOL
    # The next window is measured at gain 2 instead of 10.
    _publish(fake, (1.0e6, 1000))
    assert abs(drv.level_db_spl() - (before + 20 * math.log10(5))) <= TOL


def test_mock_settings_shared_by_every_driver(load):
    im34dt05, fake = load()
    first = im34dt05.IMP34DT05()
    first.set_level_window_ms(500)
    first.set_level_offset(OFFSET_DB)
    assert first.set_slot(1)
    second = im34dt05.IMP34DT05()
    assert second.level_window_ms() == 500
    assert second.level_offset() == OFFSET_DB
    assert second.begin()
    assert fake.called("start") == [(1,)]
    assert fake.window_value == 500 * 16


def test_mock_level_values(load):
    im34dt05, fake = load()
    dev = im34dt05.IMP34DT05()
    assert dev.begin()
    _publish(fake, (1.0e6, 1234))
    rms, peak, dbfs, db_spl = dev.level()
    assert rms == 1000
    assert peak == 1234
    assert dbfs == im34dt05.rms_to_dbfs(1000)
    assert abs(db_spl - (dbfs + 100)) <= TOL  # volume 5


def test_mock_restart_resets_consumed_seq(mic):
    dev, fake = mic
    assert dev.begin()
    for _ in range(5):
        _publish(fake, (1.0e6, 1))
        dev.level()
    assert fake.seq == 5
    dev.end()
    assert dev.begin()
    assert fake.seq == 0
    assert dev.level_ready() is False
    _publish(fake, (1.0e6, 1))
    assert fake.seq == 1
    assert dev.level_ready() is True
    # Not read since the restart: seq 5 is a new window, not the one read.
    _publish(fake, *[(1.0e6, 1)] * 4)
    assert fake.seq == 5
    assert dev.level_ready() is True


def test_mock_power_on_resets_consumed_seq(mic):
    # power(True) restarts the module seq at 0 too, so power_on() forgets
    # the consumed seq as begin() does.
    dev, fake = mic
    assert dev.begin()
    for _ in range(3):
        _publish(fake, (1.0e6, 1))
        dev.level()
    dev.power_off()
    dev.power_on()
    assert fake.seq == 0
    assert dev.level_ready() is False
    _publish(fake, (1.0e6, 1))
    assert dev.level_ready() is True
    _publish(fake, (1.0e6, 1), (1.0e6, 1))
    assert fake.seq == 3
    assert dev.level_ready() is True


def test_mock_first_window_waits_for_publish_delay(mic):
    dev, fake = mic
    fake.publish_delay_ms = 100
    assert dev.begin()
    fake.windows.append((1.0e6, 1))
    assert fake.publish() is False
    assert dev.level_ready() is False
    fake.tick(100)
    assert fake.publish() is True
    assert dev.level_ready() is True


def test_mock_window_clamps(mic):
    dev, fake = mic
    assert dev.level_window_ms() == 100
    dev.set_level_window_ms(0)
    assert dev.level_window_ms() == 1
    assert fake.window_value == 16
    dev.set_level_window_ms(5000)
    assert dev.level_window_ms() == 4000
    assert fake.window_value == 64000


def test_mock_set_volume_range(mic):
    dev, fake = mic
    assert dev.volume() == 5
    assert dev.set_volume(7) is False
    assert dev.set_volume(-1) is False
    assert dev.volume() == 5
    for v in range(7):
        assert dev.set_volume(v) is True
        assert dev.volume() == v
    assert fake.called("set_volume") == [(v,) for v in range(7)]


def test_mock_set_slot_values(load):
    im34dt05, fake = load()
    dev = im34dt05.IMP34DT05()
    assert im34dt05.SLOT_AUTO == 0xFF
    assert dev.set_slot(0) is True
    assert dev.set_slot(1) is True
    assert dev.set_slot(im34dt05.SLOT_AUTO) is True
    assert dev.set_slot(2) is False
    assert fake.called("set_slot") == [(0,), (1,), (0xFF,)]


def test_mock_level_offset(mic):
    dev, fake = mic
    assert dev.level_offset() == 0
    dev.set_level_offset(3)
    assert dev.level_offset() == 3
    assert dev.begin()
    _publish(fake, (1.0e6, 1), (1.0e6, 1))
    plain = dev.level_dbfs() + 100  # volume 5, no offset
    assert abs(dev.level_db_spl() - (plain + 3)) <= TOL


# --- Samples -----------------------------------------------------------------


def test_mock_readinto_types(mic):
    dev, fake = mic
    assert dev.begin()
    fake.samples = list(range(20))
    buf = array("h", [0] * 16)
    assert dev.readinto(buf) == 16
    assert list(buf) == list(range(16))
    assert isinstance(dev.readinto(memoryview(array("h", [0] * 4))), int)
    with pytest.raises(TypeError):
        dev.readinto(bytearray(32))
    with pytest.raises(TypeError):
        dev.readinto(array("b", [0] * 16))


def test_mock_readinto_block_keyword(mic):
    dev, fake = mic
    assert dev.begin()
    assert dev.readinto(array("h", [0] * 8), block=True) == 8
    assert fake.called("readinto")[-1] == (8, True)


def test_mock_readinto_oserror_returns_zero(mic):
    dev, fake = mic
    assert dev.begin()
    fake.errors["readinto"] = OSError(110)
    assert dev.readinto(array("h", [0] * 8), block=True) == 0


def test_mock_samples_pass_through(mic):
    dev, fake = mic
    assert dev.begin()
    assert dev.data_ready() is False
    fake.samples = [1, 2, 3]
    assert dev.available() == 3
    assert dev.data_ready() is True
    dev.clear()
    assert dev.available() == 0
    fake.overrun_count, fake.dropped_count = 4, 2
    assert dev.overruns() == 4
    assert dev.dropped() == 2


# --- Frequency ---------------------------------------------------------------


def test_mock_frequency_nan_when_stopped(mic):
    dev, fake = mic
    assert math.isnan(dev.dominant_frequency_hz())
    assert math.isnan(dev.frequency_level()[0])
    assert dev.begin()
    fake.frequency_value = (440.0, 2.5e5)
    assert dev.dominant_frequency_hz() == fake.frequency_value[0]
    assert dev.frequency_level() == fake.frequency_value
    dev.end()
    assert math.isnan(dev.dominant_frequency_hz())


def test_mock_frequency_oserror_is_nan(mic):
    dev, fake = mic
    assert dev.begin()
    fake.errors["frequency"] = OSError(110)
    assert math.isnan(dev.dominant_frequency_hz())
    hz, mean_square = dev.frequency_level()
    assert math.isnan(hz)
    assert math.isnan(mean_square)


def _collect_clears(monkeypatch, fake, name, error_after=None):
    """Replace gc.collect() of the driver: log it, then set what `name` raises.

    error_after: what the call `name` raises after the collect (None: nothing).
    """
    device = sys.modules["im34dt05.device"]

    def collect():
        fake.calls.append(("gc.collect", ()))
        fake.errors[name] = error_after

    monkeypatch.setattr(device, "gc", types.SimpleNamespace(collect=collect), raising=False)


def _calls_of(fake, name):
    return [call for call, _ in fake.calls if call in (name, "gc.collect")]


def test_mock_frequency_collects_and_measures_again_after_memory_error(mic, monkeypatch):
    # Heap path (a call with too little C stack left): the 1 KB of samples
    # may take the only hole the 4 KB of floats fit in, so the driver
    # collects the heap and measures once more. On the V1c with the Screen
    # running, the heap had no free 4 KB block even after a collect: the
    # fix there is the stack path (#565).
    dev, fake = mic
    assert dev.begin()
    _collect_clears(monkeypatch, fake, "frequency")
    fake.frequency_value = (440.0, 2.5e5)
    fake.errors["frequency"] = MemoryError()
    assert dev.frequency_level() == (440.0, 2.5e5)
    assert _calls_of(fake, "frequency") == ["frequency", "gc.collect", "frequency"]
    fake.errors["frequency"] = MemoryError()
    assert dev.dominant_frequency_hz() == fake.frequency_value[0]


def test_mock_frequency_memory_error_twice_propagates(mic, monkeypatch):
    dev, fake = mic
    assert dev.begin()
    _collect_clears(monkeypatch, fake, "frequency", error_after=MemoryError())
    fake.errors["frequency"] = MemoryError()
    with pytest.raises(MemoryError):
        dev.frequency_level()
    assert _calls_of(fake, "frequency") == ["frequency", "gc.collect", "frequency"]
    assert dev.is_running()


def test_mock_frequency_oserror_after_the_collect_is_nan(mic, monkeypatch):
    dev, fake = mic
    assert dev.begin()
    _collect_clears(monkeypatch, fake, "frequency", error_after=OSError(110))
    fake.errors["frequency"] = MemoryError()
    hz, mean_square = dev.frequency_level()
    assert math.isnan(hz)
    assert math.isnan(mean_square)
    assert _calls_of(fake, "frequency") == ["frequency", "gc.collect", "frequency"]


def test_mock_frequency_does_not_collect_when_the_arrays_fit(mic, monkeypatch):
    dev, fake = mic
    assert dev.begin()
    _collect_clears(monkeypatch, fake, "frequency")
    fake.frequency_value = (440.0, 2.5e5)
    assert dev.frequency_level() == (440.0, 2.5e5)
    fake.errors["frequency"] = OSError(110)
    assert math.isnan(dev.dominant_frequency_hz())
    assert _calls_of(fake, "frequency") == ["frequency", "frequency"]


# --- Diag functions ----------------------------------------------------------


def test_mock_diag_absent(load):
    im34dt05, _ = load(has_diag=False)
    assert not hasattr(im34dt05.IMP34DT05(), "conversion_stats")
    assert not hasattr(im34dt05.IMP34DT05(), "reset_conversion_stats")
    assert not hasattr(im34dt05, "compute_dominant_frequency")
    im34dt05, fake = load(has_diag=True)
    dev = im34dt05.IMP34DT05()
    fake.stats_value = (10, 2000, 3000)
    assert dev.conversion_stats() == (10, 2000, 3000)
    dev.reset_conversion_stats()
    assert dev.conversion_stats() == (0, 0, 0)
    hz = im34dt05.compute_dominant_frequency(array("h", [0] * 512), 16000)
    assert hz == fake.frequency_value[0]
    assert fake.called("dominant") == [(512, 16000)]


def test_mock_compute_dominant_frequency_collects_and_tries_again(load, monkeypatch):
    im34dt05, fake = load(has_diag=True)
    buf = array("h", [0] * 512)
    _collect_clears(monkeypatch, fake, "dominant")
    assert im34dt05.compute_dominant_frequency(buf, 16000) == fake.frequency_value[0]
    assert _calls_of(fake, "dominant") == ["dominant"]
    fake.errors["dominant"] = MemoryError()
    assert im34dt05.compute_dominant_frequency(buf, 16000) == fake.frequency_value[0]
    assert _calls_of(fake, "dominant") == ["dominant", "dominant", "gc.collect", "dominant"]
    assert fake.called("dominant") == [(512, 16000)] * 3


def test_mock_compute_dominant_frequency_memory_error_twice_propagates(load, monkeypatch):
    im34dt05, fake = load(has_diag=True)
    _collect_clears(monkeypatch, fake, "dominant", error_after=MemoryError())
    fake.errors["dominant"] = MemoryError()
    with pytest.raises(MemoryError):
        im34dt05.compute_dominant_frequency(array("h", [0] * 512))
    assert _calls_of(fake, "dominant") == ["dominant", "gc.collect", "dominant"]
