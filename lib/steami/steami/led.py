from machine import Pin

# Pin of each colour, on the MCU. Lit at 1.
_PINS = {"RED": "LED_RED", "GREEN": "LED_GREEN", "BLUE": "LED_BLUE"}
_COLORS = ("RED", "GREEN", "BLUE")


class Led(object):
    """The RGB LED of the board: LED_RED, LED_GREEN and LED_BLUE, on every release.

    Each colour is a pin of the MCU, on or off (no PWM, so no brightness);
    two or three colours lit together mix (red and green give yellow, the
    three give white). Colours are named Led.RED, Led.GREEN and Led.BLUE (the
    texts "RED", "GREEN" and "BLUE"); any other name raises ValueError.
    Creating it touches no hardware: the first call on a colour sets its pin
    as an output. Every Led object drives the same three pins.
    """

    RED = "RED"
    GREEN = "GREEN"
    BLUE = "BLUE"

    def __init__(self) -> None:
        self._pins = {}

    def on(self, color: "LedColor") -> None:
        """Light one colour."""
        self._pin(color).value(1)

    def off(self, color: "LedColor | None" = None) -> None:
        """Turn one colour off, or the three with None."""
        for c in _COLORS if color is None else (color,):
            self._pin(c).value(0)

    def toggle(self, color: "LedColor") -> None:
        """Turn one colour on when it is off, off when it is on."""
        pin = self._pin(color)
        pin.value(0 if pin.value() else 1)

    def _pin(self, color):
        if color not in _PINS:
            raise ValueError("unknown colour {!r}".format(color))
        pin = self._pins.get(color)
        if pin is None:
            pin = self._pins[color] = Pin(_PINS[color], Pin.OUT)
        return pin
