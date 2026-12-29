import gc
import math

import _im34dt05 as _m
from micropython import const

from im34dt05.const import (
    SAMPLE_RATE,
    SAMPLES_PER_MS,
    SLOT_AUTO,
)

# Volume (digital gain 2 * v of the FIR stage).
_VOLUME_MAX = const(6)

# Level window, in ms.
_LEVEL_WINDOW_MIN_MS = const(1)
_LEVEL_WINDOW_MAX_MS = const(4000)
_LEVEL_WINDOW_DEFAULT_MS = const(100)

# dB conversions (spec section 10).
_FULL_SCALE = const(32768)
_LEVEL_FLOOR_DBFS = const(-120)
_SENSITIVITY_DBFS = const(-26)  # datasheet: -26 dBFS at 94 dB SPL, 1 kHz
_SENSITIVITY_REF_DB_SPL = const(94)

NAN = float("nan")


def compute_rms(buf: "array[int] | memoryview | list[int]") -> float:
    """RMS of the samples of buf (0 when buf is empty)."""
    n = len(buf)
    if n == 0:
        return 0.0
    total = 0
    for x in buf:
        total += x * x
    return math.sqrt(total / n)


def rms_to_dbfs(rms: float) -> float:
    """20 * log10(sqrt(2) * rms / 32768): a full-scale sine reads 0 dBFS.

    Never below -120 (-120 when rms <= 0); nan when rms is nan.
    """
    if math.isnan(rms):
        return NAN
    if rms <= 0:
        return float(_LEVEL_FLOOR_DBFS)
    dbfs = 20 * math.log10(rms * 1.4142135 / _FULL_SCALE)
    return dbfs if dbfs > _LEVEL_FLOOR_DBFS else float(_LEVEL_FLOOR_DBFS)


def db_spl_from_dbfs(dbfs: float, volume: int, offset: float = 0) -> float:
    """Sound pressure level from a dBFS level, the volume and an offset in dB.

    Uses the datasheet sensitivity (-26 dBFS at 94 dB SPL) and the gain
    2 * volume of the filter; nan at volume 0. The only copy of the formula.
    """
    if volume == 0:
        return NAN
    return (
        dbfs - 20 * math.log10(2 * volume) - _SENSITIVITY_DBFS + _SENSITIVITY_REF_DB_SPL + offset
    )


def _collect_on_memory_error(fn, *args):
    # fn(*args), once more after gc.collect() when it raises MemoryError.
    # start() takes the stream buffers, frequency() the FFT arrays when it
    # lacks C stack for them (for the call only), in several heap blocks one
    # after the other. The heap is collected only when a block does not fit,
    # so the first blocks were placed while garbage still filled other holes:
    # they may have taken the only hole the last one fits in. The failed call
    # leaves its blocks free or as garbage; the second call places them all
    # in the collected heap.
    # A second MemoryError propagates.
    try:
        return fn(*args)
    except MemoryError:
        gc.collect()
        return fn(*args)


if hasattr(_m, "dominant"):

    def compute_dominant_frequency(
        buf: "array[int] | memoryview", fs: float = SAMPLE_RATE
    ) -> float:
        """Frequency of the strongest component of buf (array('h'), FFT).

        The 4 KB work array goes on the C stack. Only a call made with too
        little stack left borrows it from the heap; MemoryError when it does
        not fit even after a collect of the heap.
        """
        return _collect_on_memory_error(_m.dominant, buf, fs)


class _Settings:
    # The settings of the one microphone, shared by every IMP34DT05 object as
    # the C module keeps its own (volume, window, slot) until a soft reset,
    # which imports this module again. A second driver, or the one Steami
    # builds after Steami.end(), reads and keeps the same values, as the one
    # static driver of Arduino does.
    slot = SLOT_AUTO
    window = _LEVEL_WINDOW_DEFAULT_MS
    offset = 0.0


class IMP34DT05:
    """IMP34DT05 PDM microphone of the STeaMi board, through SAI1 and its DMA.

    The constructor touches no hardware. A hardware failure never raises:
    the methods return False, nan or 0, as the Arduino driver does.
    MemoryError (not enough RAM for the buffers, or for the FFT arrays of a
    call made with too little C stack left, even after a collect of the
    heap) and TypeError (a buffer that is not array('h')) propagate. The
    driver never restarts itself, after machine.freq() or lightsleep for
    example: see is_alive().

    The board has one microphone: every object shares its settings (volume,
    level window, slot and level offset), kept while it is stopped and
    applied at each start. Each object keeps its own level_ready() flag.
    """

    def __init__(self) -> None:
        self._seq = 0  # seq of the last level window read

    # --- Lifecycle -------------------------------------------------------

    def begin(self, sample_rate: int = SAMPLE_RATE) -> bool:
        """Start the microphone and wait for its output to settle (about 150 ms).

        True when the stream runs. False on another sample rate or when no
        PDM stream comes back. On a running stream: True, nothing restarted.
        When the buffers do not fit, collects the heap and tries once more.
        """
        if sample_rate != SAMPLE_RATE:
            return False
        if not _m.running():
            # The module keeps the window across a stop: give it the one this
            # driver reports, so that both agree whatever happened meanwhile.
            _m.set_window(_Settings.window * SAMPLES_PER_MS)
            try:
                # The module takes its buffers before it touches the hardware.
                _collect_on_memory_error(_m.start, _Settings.slot)
            except OSError:
                return False
            self._seq = 0  # the module restarts its seq at 0
        return True

    def end(self) -> None:
        """Stop the microphone and free SAI1, its DMA channel and the buffers."""
        _m.stop()

    def power_on(self) -> None:
        """Restart the PDM clock after power_off(), keeping the buffers."""
        if not _m.running():
            try:
                _m.power(True)
            except OSError:
                return
            self._seq = 0

    def power_off(self) -> None:
        """Stop the PDM clock (the microphone sleeps), keeping the buffers."""
        _m.power(False)

    def is_running(self) -> bool:
        """True between begin() / power_on() and end() / power_off()."""
        return _m.running()

    def is_alive(self) -> bool:
        """True when a block came in the last 50 ms.

        False while is_running() stays True after machine.freq() or a
        lightsleep: end() then begin() restarts the stream.
        """
        return _m.alive()

    def sample_rate(self) -> int:
        return SAMPLE_RATE

    # --- Samples ---------------------------------------------------------

    def available(self) -> int:
        """Samples waiting to be read (at most 1024, 64 ms)."""
        return _m.available()

    def data_ready(self) -> bool:
        return _m.available() > 0

    def readinto(self, buf: "array[int] | memoryview", block: bool = False) -> int:
        """Copy waiting samples into buf (array('h')), oldest first.

        Returns how many were copied. block=True waits until buf is full.
        """
        try:
            return _m.readinto(buf, block)
        except OSError:
            return 0

    def clear(self) -> None:
        """Drop the waiting samples."""
        _m.clear()

    def overruns(self) -> int:
        """Samples lost because the buffer was full."""
        return _m.overruns()

    def dropped(self) -> int:
        """DMA turns missed because the interrupt came too late (not overruns())."""
        return _m.dropped()

    # --- Volume ----------------------------------------------------------

    def set_volume(self, v: int) -> bool:
        """Digital gain 2 * v, v from 0 (mute) to 6; False when out of range.

        Works stopped too: kept and applied at the next start. While the
        stream runs, a new volume drops the level window in progress (no
        window mixes two gains); the last completed window keeps the volume
        it was measured at, which level() uses for its dB SPL.
        """
        if not 0 <= v <= _VOLUME_MAX:
            return False
        _m.set_volume(v)
        return True

    def volume(self) -> int:
        return _m.volume()

    # --- Sound level -----------------------------------------------------

    def set_level_window_ms(self, ms: float) -> None:
        """Length of the level window, clamped to 1 .. 4000 ms (default 100)."""
        ms = min(max(int(ms), _LEVEL_WINDOW_MIN_MS), _LEVEL_WINDOW_MAX_MS)
        _Settings.window = ms
        _m.set_window(ms * SAMPLES_PER_MS)

    def level_window_ms(self) -> int:
        return _Settings.window

    def level_ready(self) -> bool:
        """True when a window completed since the last level reading."""
        seq = _m.level()[2]
        return seq != 0 and seq != self._seq

    def level(self) -> tuple[float, int, float, float]:
        """(rms, peak, dbfs, db_spl) of the last completed window.

        (nan, 0, nan, nan) before the first one, and once the stream is
        stopped. Clears level_ready(). The dB SPL uses the volume the window
        was measured at, not a volume set since.
        """
        mean_square, peak, seq, volume = _m.level()
        self._seq = seq
        if seq == 0:
            return NAN, 0, NAN, NAN
        rms = math.sqrt(mean_square)
        dbfs = rms_to_dbfs(rms)
        return rms, peak, dbfs, db_spl_from_dbfs(dbfs, volume, _Settings.offset)

    def rms(self) -> float:
        return self.level()[0]

    def peak(self) -> int:
        return self.level()[1]

    def level_dbfs(self) -> float:
        return self.level()[2]

    def level_db_spl(self) -> float:
        """Estimated dB SPL, plus set_level_offset(); nan at volume 0."""
        return self.level()[3]

    def set_level_offset(self, db: float) -> None:
        """dB added by level_db_spl() (calibration against a sound meter)."""
        _Settings.offset = float(db)

    def level_offset(self) -> float:
        return _Settings.offset

    # --- Frequency -------------------------------------------------------

    def dominant_frequency_hz(self) -> float:
        """Frequency of the strongest component of 512 new samples, in Hz.

        Blocks about 35 ms and clears the waiting samples. nan when stopped
        or on silence.
        """
        return self.frequency_level()[0]

    def frequency_level(self) -> tuple[float, float]:
        """(hz, mean_square) of the 512 samples of dominant_frequency_hz().

        The FFT arrays (about 5 KB) go on the C stack. Only a call made with
        too little stack left borrows them from the heap: when they do not
        fit, collects the heap and measures once more; MemoryError when they
        still do not fit (the stream keeps running).
        """
        try:
            # The module takes the arrays before it touches the samples.
            return _collect_on_memory_error(_m.frequency)
        except OSError:
            return NAN, NAN

    # --- Microphone slot -------------------------------------------------

    def set_slot(self, s: "Im34dt05Slot") -> bool:
        """Force the slot (0 or 1) at once, or SLOT_AUTO: found by the next begin().

        False for any other value.
        """
        if s not in (0, 1, SLOT_AUTO):
            return False
        _Settings.slot = s
        return _m.set_slot(s)

    def slot(self) -> int:
        return _m.slot()

    # --- Conversion cost (firmware built with IM34DT05_DIAG) -------------

    if hasattr(_m, "stats"):

        def conversion_stats(self) -> tuple[int, int, int]:
            """(blocks, average cycles, max cycles) of the block handler."""
            return _m.stats()

        def reset_conversion_stats(self) -> None:
            _m.reset_stats()
