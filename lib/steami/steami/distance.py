from steami.const import Function, Status
from steami.handle import NAN, Handle


class _Ranging(Handle):
    """Common part of Distance and Proximity: the shared VL53L1X driver of the board.

    begin() starts ranging once; _mm() reads the distance in millimetres, -1
    when unavailable or when no target is seen.
    """

    def begin(self) -> bool:
        """Find the sensor and start ranging. True when it answered."""
        if self._status != Status.NOT_STARTED:
            return super().begin()
        ok = super().begin()
        if ok:
            self._read(None, "start_ranging")
        return ok

    def _mm(self):
        mm = self._read(0, "read")
        return mm if mm > 0 else -1


class Distance(_Ranging):
    """Distance to the nearest object in front of the board: VL53L1X, on every release.

    Shares the chip with Proximity: set_fast() changes both, and each new
    measure goes to the first of the two that reads it. Creating it touches no
    hardware.
    """

    _NOUN = "distance sensor"
    _FALLBACK = "read() will return -1."

    def __init__(self) -> None:
        super().__init__(Function.DISTANCE)

    def read(self) -> int:
        """Distance in millimetres; -1 when unavailable or when no target is seen.

        Calls begin() on first use.
        """
        return self._mm()

    def set_fast(self) -> bool:
        """Measure about 25 times per second, up to about 1.3 m. True when done.

        For a moving object. read() and cm() then wait for the next measure, about
        40 ms: a loop needs no sleep, and each call gives a new one. So call only
        one of them per turn. Lasts until the program ends, for Proximity too.
        Calls begin() on first use.
        """
        return self._read(False, lambda d: d.set_continuous(33, mode="short") is None)

    def cm(self) -> float:
        """Distance in centimetres; nan when read() gives -1."""
        mm = self.read()
        return NAN if mm < 0 else mm / 10.0
