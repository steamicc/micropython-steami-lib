import math
import time

from im34dt05 import IMP34DT05, db_spl_from_dbfs, rms_to_dbfs
from micropython import const

from steami.board import Steami
from steami.const import E_NO_MEMORY, Chip, Function, Status
from steami.handle import NAN, Handle

_NO_MEMORY = (
    "not enough RAM for the microphone (about 7300 bytes). "
    "Create the Screen before the microphone in the program."
)

# Longest wait of the first level reading after a start, past the window itself.
_FIRST_WINDOW_MARGIN_MS = const(20)


def _failed():
    # True while the microphone is known not to answer (E10): Steami keeps
    # None as its driver until end(), Steami.end() or an explicit begin().
    drivers = Steami._drivers
    return Chip.IMP34DT05 in drivers and drivers[Chip.IMP34DT05] is None


def _forget_failure():
    if _failed():
        del Steami._drivers[Chip.IMP34DT05]


class Microphone(Handle):
    """Sound level and samples of the IMP34DT05 PDM microphone, on every release.

    Creating it touches no hardware. begin(), or the first reading
    (read(), dbfs(), peak(), is_loud(), level_ready(), frequency(),
    readinto()), starts the shared driver (Steami.imp34dt05()): every
    Microphone object reads the same stream, and level_ready() is the flag
    of that driver. The settings (set_window(), set_volume() and their
    getters) never start it: they are kept and applied at each start.
    Without the microphone (E10) or without RAM for its buffers (E31),
    read() returns nan, peak() 0 and readinto() 0. A microphone that did
    not answer is not tried again by the other objects nor by
    Steami.imp34dt05() until end(), Steami.end() or an explicit begin(). A
    stream stopped by Steami.end() or the driver power_off() reads the same
    until the next begin(). After end(), the object is not started: its
    next reading starts the stream again, and the other objects read nan
    while it is stopped. A stream that stopped delivering (machine.freq(),
    lightsleep) is restarted once by the next read.
    """

    _NOUN = "microphone"
    _FALLBACK = "read() will return NAN."

    def __init__(self) -> None:
        super().__init__(Function.MICROPHONE)
        self._mic = None
        self._offset = 0.0
        self._wait_first = False

    def begin(self) -> bool:
        """Start the microphone (about 150 ms). True when its stream runs.

        Idempotent while it runs; starts it again after end(), Steami.end()
        or the driver power_off(), and tries again after "no memory" or
        "no answer" (the only call that probes a microphone that did not
        answer again).
        """
        if self._status != Status.OK or not self._mic.is_running():
            self._status = Status.NOT_STARTED
            _forget_failure()
        return self._start()

    def _start(self):
        # begin() without a new probe: a microphone that did not answer
        # stays NOT_RESPONDING until end(), Steami.end() or begin().
        try:
            if not super().begin():
                return False
            mic = Steami._driver(self._chip)
            if not mic.is_running() and not mic.begin():
                Steami._drivers[self._chip] = None  # no new probe until end()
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

    def end(self) -> None:
        """Stop the microphone and free SAI1, its DMA channel and the buffers.

        Also after a restart that failed (E10), which keeps the buffers of
        a microphone put to sleep by power_off(). The status goes back to
        NOT_STARTED: the next reading starts it again. Also forgets a
        microphone that did not answer, which the next start probes again.
        """
        # The C module is shared and keeps its buffers after a failed
        # restart, even when the board cached the failure as None: stop it.
        if self._mic is not None or Chip.IMP34DT05 in Steami._drivers:
            self._settings().end()
        _forget_failure()
        self._status = Status.NOT_STARTED
        self._wait_first = False

    def _driver(self):
        # This object's driver, even when stopped: no new one after Steami.end().
        if self._status == Status.NOT_STARTED:
            self._start()
        return self._mic if self._status == Status.OK else None

    def _settings(self):
        # A driver to read or change the settings without starting the
        # microphone: every IMP34DT05 shares them, and the module applies
        # them at each start.
        return self._mic or Steami._drivers.get(Chip.IMP34DT05) or IMP34DT05()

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

    def read(self) -> float:
        """dB SPL of the last completed window, offset included; nan when unavailable.

        The first call after begin() waits for the first window (at most
        window() + 20 ms); later calls never wait.
        """
        return self._level()[3] + self._offset

    def dbfs(self) -> float:
        """dBFS of the last completed window (not below -120); nan when unavailable."""
        return self._level()[2]

    def peak(self) -> int:
        """Largest absolute sample of the last completed window (0 to 32768); 0 when unavailable."""
        return self._level()[1]

    def is_loud(self, threshold_db: float = 70) -> bool:
        """True when read() is above threshold_db."""
        return self.read() > threshold_db

    def level_ready(self) -> bool:
        """True when a window completed since the last level reading, by any object.

        Does not clear the flag: read(), dbfs(), peak() and is_loud() do.
        """
        mic = self._driver()
        return mic is not None and mic.is_running() and mic.level_ready()

    def set_window(self, ms: float) -> None:
        """Length of the level window, 1 to 4000 ms (default 100).

        Does not start the microphone: kept and applied at each start.
        Changes nothing when the microphone did not answer (E10).
        """
        if not _failed():
            self._settings().set_level_window_ms(ms)

    def window(self) -> int:
        """Length of the level window in ms; does not start the microphone."""
        return self._settings().level_window_ms()

    def set_offset(self, db: float) -> None:
        """Add db to every read() of this object; the shared driver is not changed."""
        self._offset = float(db)

    def offset(self) -> float:
        return self._offset

    def set_volume(self, v: int) -> bool:
        """Digital gain 2 * v, v from 0 (mute) to 6 (default 5).

        Does not start the microphone: kept and applied at each start.
        False, changing nothing, when v is out of range or when the
        microphone did not answer (E10). While it runs, the new volume
        applies from the next level window: the window in progress is
        dropped, and the last completed one keeps the volume it was
        measured at.
        """
        if _failed():
            return False
        return self._settings().set_volume(v)

    def volume(self) -> int:
        """Digital gain setting (0 to 6); does not start the microphone."""
        return self._settings().volume()

    def frequency(self, min_db: float = 50) -> float:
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

    def readinto(self, buf: "array[int]") -> int:
        """Fill buf (array('h')) with new samples, blocking len(buf) / 16 ms.

        Drops the waiting samples first. Returns how many were copied; 0
        when unavailable. TypeError when buf is not array('h').
        """
        mic = self._live()
        if mic is None:
            return 0
        mic.clear()
        return mic.readinto(buf, True)
