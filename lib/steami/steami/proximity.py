from steami.const import Function
from steami.distance import _Ranging

_RANGE_MM = 255


class Proximity(_Ranging):
    """Proximity of the nearest object in front of the board: VL53L1X, on every release.

    Uses the time-of-flight sensor of Distance, through the same shared
    driver, so the same program gives the same answer on a V1a, a V1b and a
    V1c. Creating it touches no hardware.
    """

    _NOUN = "distance sensor"
    _FALLBACK = "read() will return 0."

    def __init__(self) -> None:
        super().__init__(Function.PROXIMITY)

    def read(self) -> int:
        """Proximity from 0 to 255: 255 minus the distance in millimetres.

        About 255 at contact, 155 at 100 mm, 0 at 255 mm and beyond. 0 also when no
        target is seen or when the sensor is unavailable. Calls begin() on
        first use.
        """
        mm = self._mm()
        if mm < 0:
            return 0
        return max(0, _RANGE_MM - mm)

    def is_near(self, threshold_mm: float = 100) -> bool:
        """True when a target is seen closer than threshold_mm millimetres.

        False when no target is seen or when the sensor is unavailable.
        """
        mm = self._mm()
        return 0 <= mm < threshold_mm
