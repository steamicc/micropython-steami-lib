"""Fake _im34dt05 C module (IMP34DT05 PDM microphone), for the mock tests.

The real module (lib/im34dt05/cmod, interface of the spec section 5) runs
SAI1 and its DMA on the board. This fake keeps the same state rules:

- start() allocates the buffers once; on a powered-off stream it is power(True)
  (no new allocation); on a running stream it returns the slot, nothing else;
- start() and power(True) on a stopped stream restart seq at 0;
- stop() frees the buffers: level() then gives (0.0, 0, 0, volume()) and
  readinto() 0, as the real module once its object is gone;
- each published window keeps the volume it was measured at, which level()
  returns with it (a later set_volume() does not change it);
- the setters work before start(): their values are kept and used at start;
- readinto() raises TypeError unless buf is array('h') or a memoryview of one;
- the diag functions (dominant, stats, reset_stats) exist only with has_diag.

Install it with ``sys.modules["_im34dt05"] = FakeIm34dt05()`` before the
driver is imported (the driver looks for the diag functions at import).

Settable state: ``start_error`` (an exception instance raised by start()),
``errors`` (call name -> exception instance raised by that call),
``windows`` (list of (mean_square, peak), one published per publish()),
``alive_value``, ``samples`` (what readinto() copies, oldest first),
``frequency_value``, ``publish_delay_ms`` (the first window after a start
appears only after that many fake ms, see tick()). ``calls`` logs every call
as (name, args).
"""

from array import array

NAN = float("nan")
SLOT_AUTO = 0xFF
DIAG = ("dominant", "stats", "reset_stats")


class FakeIm34dt05:
    def __init__(self, has_diag=False):
        self.has_diag = has_diag
        self.start_error = None
        self.errors = {}
        self.windows = []
        self.alive_value = True
        self.samples = []
        self.frequency_value = (1000.0, 1.0e6)
        self.publish_delay_ms = 0
        self.calls = []
        self.allocations = 0
        self.allocated = False
        self.is_running = False
        self.slot_mode = SLOT_AUTO
        self.slot_value = 0
        self.volume_value = 5
        self.window_value = 1600
        self.seq = 0
        self.mean_square = 0.0
        self.peak = 0
        self.window_volume = 5
        self.overrun_count = 0
        self.dropped_count = 0
        self.now_ms = 0
        self.started_ms = 0
        self.stats_value = (0, 0, 0)

    def __getattr__(self, name):
        # Only reached for missing attributes: the diag functions.
        if name in DIAG and self.__dict__.get("has_diag"):
            return getattr(self, "_diag_" + name)
        raise AttributeError(name)

    def _log(self, name, *args):
        self.calls.append((name, args))
        error = self.errors.get(name)
        if error is not None:
            raise error

    def called(self, name):
        """The argument tuples of every call to name, in order."""
        return [args for call, args in self.calls if call == name]

    # --- Fake clock and level windows -------------------------------------

    def tick(self, ms):
        """Advance the fake clock by ms."""
        self.now_ms += ms

    def publish(self):
        """Publish the next window of windows; False if none can be published.

        Nothing is published while stopped, nor before publish_delay_ms fake
        ms have passed since the start for the first window after it.
        """
        if not self.is_running or not self.windows:
            return False
        if self.seq == 0 and self.now_ms - self.started_ms < self.publish_delay_ms:
            return False
        self.mean_square, self.peak = self.windows.pop(0)
        self.window_volume = self.volume_value
        self.seq += 1
        return True

    def _restart(self):
        self.is_running = True
        self.seq = 0
        self.mean_square = 0.0
        self.peak = 0
        self.overrun_count = 0
        self.dropped_count = 0
        self.started_ms = self.now_ms
        self.slot_value = 0 if self.slot_mode == SLOT_AUTO else self.slot_mode

    # --- Lifecycle -------------------------------------------------------

    def start(self, slot=SLOT_AUTO):
        self._log("start", slot)
        if self.start_error is not None:
            raise self.start_error
        if self.is_running:
            return self.slot_value
        self.slot_mode = slot
        if not self.allocated:
            self.allocated = True
            self.allocations += 1
        self._restart()
        return self.slot_value

    def stop(self):
        self._log("stop")
        self.is_running = False
        self.allocated = False
        # The real stop frees the object: its level and its ring go with it.
        self.seq = 0
        self.mean_square = 0.0
        self.peak = 0
        self.samples = []

    def power(self, on):
        self._log("power", on)
        if not on:
            self.is_running = False
        elif self.allocated and not self.is_running:
            self._restart()

    def running(self):
        self._log("running")
        return self.is_running

    def alive(self):
        self._log("alive")
        return self.is_running and self.alive_value

    # --- Settings --------------------------------------------------------

    def set_slot(self, s):
        self._log("set_slot", s)
        if s not in (0, 1, SLOT_AUTO):
            raise ValueError("slot")
        self.slot_mode = s
        if s != SLOT_AUTO:
            self.slot_value = s
        return True

    def slot(self):
        self._log("slot")
        return self.slot_value

    def set_volume(self, v):
        self._log("set_volume", v)
        if not 0 <= v <= 6:
            raise ValueError("volume")
        self.volume_value = v

    def volume(self):
        self._log("volume")
        return self.volume_value

    def set_window(self, n):
        self._log("set_window", n)
        if not 16 <= n <= 64000:
            raise ValueError("window")
        self.window_value = n

    # --- Level and samples -----------------------------------------------

    def level(self):
        self._log("level")
        if self.seq == 0:
            return (0.0, 0, 0, self.volume_value)
        return (self.mean_square, self.peak, self.seq, self.window_volume)

    def available(self):
        self._log("available")
        return len(self.samples)

    def clear(self):
        self._log("clear")
        self.samples = []

    def overruns(self):
        self._log("overruns")
        return self.overrun_count

    def dropped(self):
        self._log("dropped")
        return self.dropped_count

    def readinto(self, buf, block=False):
        self._log("readinto", len(buf), block)
        if isinstance(buf, memoryview):
            if buf.format != "h":
                raise TypeError("buf must be array('h')")
        elif not (isinstance(buf, array) and buf.typecode == "h"):
            raise TypeError("buf must be array('h')")
        if not self.allocated:
            return 0  # no object: nothing to read, no wait
        # A blocking read waits for the stream: zeros past the given samples.
        n = len(buf) if block and self.is_running else min(len(buf), len(self.samples))
        for i in range(n):
            buf[i] = self.samples.pop(0) if self.samples else 0
        return n

    def frequency(self):
        self._log("frequency")
        if not self.is_running:
            return (NAN, 0.0)
        return self.frequency_value

    # --- Diag (only with has_diag, see __getattr__) ----------------------

    def _diag_dominant(self, buf, fs=16000):
        self._log("dominant", len(buf), fs)
        return self.frequency_value[0]

    def _diag_stats(self):
        self._log("stats")
        return self.stats_value

    def _diag_reset_stats(self):
        self._log("reset_stats")
        self.stats_value = (0, 0, 0)
