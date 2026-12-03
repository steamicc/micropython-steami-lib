from steami.const import Function
from steami.handle import Handle


class Proximity(Handle):
    """Proximity: APDS-9960, on V1a and V1b only. A V1c reports E20.

    Shares the chip with Light, Color and Gesture; reading it turns the
    proximity engine on, without interrupts, and leaves the other engines as
    they are. Creating it touches no hardware.
    """

    _NOUN = "proximity sensor"
    _FALLBACK = "read() will return 0."

    def __init__(self):
        super().__init__(Function.PROXIMITY)

    def read(self):
        """Raw proximity count, 0 to 255, higher as an object comes closer; 0 when unavailable.

        Not a distance: the count depends on the object and on its colour.
        Calls begin() on first use.
        """
        return self._read(0, "proximity")
