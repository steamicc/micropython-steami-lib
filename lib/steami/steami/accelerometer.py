import math
from time import sleep_ms

from steami.const import ACCEL_SETTLE_MS, Function, Status, Vector
from steami.handle import NAN, Handle

_ABSENT = Vector(NAN, NAN, NAN)


class Accelerometer(Handle):
    """Acceleration in g: ISM330DL, on every release. Screen up and flat reads z of about -1.

    Shares the chip with Gyroscope. Creating it touches no hardware.
    """

    _NOUN = "accelerometer"
    _HINT = "Check the board or try another one."
    _FALLBACK = "read() will return NAN."

    def __init__(self) -> None:
        super().__init__(Function.ACCELEROMETER)

    def begin(self) -> bool:
        """Find the chip and set the +-8 g range at 104 Hz on it. True when it answered.

        The range is set on the shared ISM330DL, so is_shaken() can see more
        than 2 g; code that uses Steami.ism330dl() sees that range too.
        """
        if self._status != Status.NOT_STARTED:
            return super().begin()
        ok = super().begin()
        if ok:
            from ism330dl.const import ACCEL_FS_8G, ACCEL_ODR_104HZ

            self._read(None, "configure_accel", ACCEL_ODR_104HZ, ACCEL_FS_8G)
            # The output registers still hold the last +-2 g sample until the
            # next one: read too early, it would come out 4 times too large.
            sleep_ms(ACCEL_SETTLE_MS)
        return ok

    def read(self) -> "Vector":
        """Vector(x, y, z) in g, calibration offset included; all nan when unavailable.

        Calls begin() on first use.
        """
        return self._read(_ABSENT, lambda driver: Vector(*driver.acceleration_g()))

    def x(self) -> float:
        return self.read().x

    def y(self) -> float:
        return self.read().y

    def z(self) -> float:
        return self.read().z

    def strength(self) -> float:
        """Norm of read() in g; nan when unavailable."""
        x, y, z = self.read()
        return math.sqrt(x * x + y * y + z * z)

    def is_shaken(self, threshold_g: float = 2) -> bool:
        """True when strength() is above threshold_g."""
        return self.strength() > threshold_g

    def is_falling(self, threshold_g: float = 0.3) -> bool:
        """True when strength() is below threshold_g: free fall, where it nears 0 g.

        Computed from strength(), as is_shaken(); False when unavailable.
        """
        return self.strength() < threshold_g

    def orientation(self) -> "BoardOrientation":
        """Which face of the board points down, as a text; "" when unavailable.

        "SCREEN_UP", "SCREEN_DOWN", "TOP_EDGE_DOWN", "BOTTOM_EDGE_DOWN",
        "LEFT_EDGE_DOWN" or "RIGHT_EDGE_DOWN" when one axis reads more than
        0.75 g, "MOVING" otherwise: the texts of the ISM330DL driver
        (orientation()). Calls begin() on first use.
        """
        return self._read("", "orientation")
