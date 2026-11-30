import math
import time

from im34dt05 import db_spl_from_dbfs, rms_to_dbfs
from im34dt05.const import LEVEL_WINDOW_DEFAULT_MS
from micropython import const

from steami.board import Steami
from steami.const import E_NO_MEMORY, Chip, Function, Status
from steami.handle import NAN, Handle

_NO_MEMORY = (
    "not enough RAM for the microphone (about 6900 bytes). "
    "Create the Screen before the microphone in the program."
)

# Longest wait of the first level reading after a start, past the window itself.
_FIRST_WINDOW_MARGIN_MS = const(20)
_VOLUME_DEFAULT = const(5)


class Microphone(Handle):
    """Sound level and samples of the IMP34DT05 PDM microphone, on every release.

    Creating it touches no hardware. begin(), or the first use, starts the
    shared driver (Steami.imp34dt05()): every Microphone object reads the
    same stream, and level_ready() is the flag of that driver. Without the
    microphone (E10) or without RAM for its buffers (E31), read() returns
    nan, peak() 0 and readinto() 0. A stream stopped by Steami.end() or the
    driver power_off() reads the same until the next begin(). After end(),
    the object is not started: its next use starts the stream again, and
    the other objects read nan while it is stopped. A stream that stopped
    delivering (machine.freq(), lightsleep) is restarted once by the next
    read.
    """

    _NOUN = "microphone"
    _FALLBACK = "read() will return NAN."

    def __init__(self):
        super().__init__(Function.MICROPHONE)
        self._mic = None
        self._offset = 0.0
        self._wait_first = False

    def begin(self):
        """Start the microphone (about 46 ms). True when its stream runs.

        Idempotent while it runs; starts it again after end(), Steami.end()
        or the driver power_off(), and tries again after "no memory".
        """
        if self._status == Status.NO_MEMORY or (
            self._status == Status.OK and not self._mic.is_running()
        ):
            self._status = Status.NOT_STARTED
        try:
            if not super().begin():
                return False
            mic = Steami._driver(self._chip)
            if not mic.is_running() and not mic.begin():
                self._status = Status.NOT_RESPONDING
                self._report_not_answering(Steami.release(), (self._chip,))
                return False
        except MemoryError:
            self._status = Status.NO_MEMORY
            self._report(E_NO_MEMORY, _NO_MEMORY)
            return False
        self._mic = mic
        self._wait_first = True
        return True

    def end(self):
        """Stop the microphone and free SAI1, its DMA channel and the buffers.

        The status goes back to NOT_STARTED: the next use starts it again.
        """
        mic = self._mic or Steami._drivers.get(Chip.IMP34DT05)
        if mic is not None:
            mic.end()
        self._status = Status.NOT_STARTED
        self._wait_first = False

    def _driver(self):
        # This object's driver, even when stopped: no new one after Steami.end().
        if self._status == Status.NOT_STARTED:
            self.begin()
        return self._mic if self._status == Status.OK else None

    def _live(self):
        # The running driver, or None. A stream that runs but no longer
        # delivers blocks is restarted once (end() then begin()).
        mic = self._driver()
        if mic is None or not mic.is_running():
            return None
        if not mic.is_alive():
            mic.end()
            self._status = Status.NOT_STARTED
            if not self.begin():
                return None
        return mic

    def _level(self):
        mic = self._live()
        if mic is None:
            return NAN, 0, NAN, NAN
        level = mic.level()
        if self._wait_first and math.isnan(level[0]):
            # No window completed since the start yet: wait for the first one.
            for _ in range(mic.level_window_ms() + _FIRST_WINDOW_MARGIN_MS):
                if mic.level_ready():
                    break
                time.sleep_ms(1)
            level = mic.level()
        self._wait_first = False
        return level

    def read(self):
        """dB SPL of the last completed window, offset included; nan when unavailable.

        The first call after begin() waits for the first window (at most
        window() + 20 ms); later calls never wait.
        """
        return self._level()[3] + self._offset

    def dbfs(self):
        """dBFS of the last completed window (not below -120); nan when unavailable."""
        return self._level()[2]

    def peak(self):
        """Largest absolute sample of the last completed window (0 to 32768); 0 when unavailable."""
        return self._level()[1]

    def is_loud(self, threshold_db=70):
        """True when read() is above threshold_db."""
        return self.read() > threshold_db

    def level_ready(self):
        """True when a window completed since the last level reading, by any object.

        Does not clear the flag: read(), dbfs(), peak() and is_loud() do.
        """
        mic = self._driver()
        return mic is not None and mic.is_running() and mic.level_ready()

    def set_window(self, ms):
        """Length of the level window, 1 to 4000 ms (default 100)."""
        self._read(None, "set_level_window_ms", ms)

    def window(self):
        return self._read(LEVEL_WINDOW_DEFAULT_MS, "level_window_ms")

    def set_offset(self, db):
        """Add db to every read() of this object; the shared driver is not changed."""
        self._offset = float(db)

    def offset(self):
        return self._offset

    def set_volume(self, v):
        """Digital gain 2 * v, v from 0 (mute) to 6 (default 5); False when out of range."""
        return self._read(False, "set_volume", v)

    def volume(self):
        return self._read(_VOLUME_DEFAULT, "volume")

    def frequency(self, min_db=50):
        """Frequency of the strongest component of 512 new samples, in Hz (blocks about 35 ms).

        nan when unavailable, at volume 0, or when the level of these
        samples, in dB SPL with the offset as read() gives it, is below min_db.
        The FFT arrays (about 5 KB) go on the C stack. MemoryError when a
        call made with too little stack left cannot borrow the arrays from
        the heap, even after a collect; the stream keeps running.
        """
        mic = self._live()
        v = 0 if mic is None else mic.volume()
        if v == 0:
            return NAN
        hz, mean_square = mic.frequency_level()
        db = db_spl_from_dbfs(
            rms_to_dbfs(math.sqrt(mean_square)), v, mic.level_offset() + self._offset
        )
        return hz if db >= min_db else NAN

    def readinto(self, buf):
        """Fill buf (array('h')) with new samples, blocking len(buf) / 16 ms.

        Drops the waiting samples first. Returns how many were copied; 0
        when unavailable. TypeError when buf is not array('h').
        """
        mic = self._live()
        if mic is None:
            return 0
        mic.clear()
        return mic.readinto(buf, True)
