# RGB Ring of the Jacdac kit: `from jacdac import RgbRing`.
# fill() and clear() light the ring at once; set_pixel() changes a buffer
# that show() sends. The LED current cap is shared between the rings on the bus.
# A ring that restarts is dark: the image shown goes back with its settings.
from jacdac import Module, Service, has_nan

DEFAULT_BRIGHTNESS = 26  # u0.8, about 10 %: the LEDs are blinding at close range
LED_BUDGET_MA = 60  # for all the rings together: the connector gives 100 mA

_rings = {}  # device id -> service of a ring on the bus; its `cap`: max_power last written


def _byte(value):
    return min(255, max(0, round(value)))


def _rgb(color):
    """The 3 bytes of a (red, green, blue) colour, or None if it is not one."""
    if not isinstance(color, (tuple, list)) or len(color) != 3 or has_nan(color):
        return None
    return bytes(_byte(v) for v in color)


class LedService(Service):
    CLASS = 0x1609D4F0
    _AGAIN = (0x2001, 0x2007, None, 0x2002)  # brightness, cap; then the pixels

    def set_pixels(self, data: bytes | bytearray) -> bool:
        return self.set(0x02, data)

    def set_brightness(self, value: int) -> bool:
        return self.set(0x01, bytes((value,)))

    def set_max_power(self, milliamps: int) -> bool:
        return self.set(0x07, bytes((milliamps & 0xFF, milliamps >> 8)))

    def num_pixels(self) -> int:
        reply = self.get(0x182)
        # 64 at most, as in Arduino: one frame holds the image.
        return min(64, reply[0] | reply[1] << 8) if reply and len(reply) >= 2 else 0


class RgbRing(Module):
    _SERVICES = (LedService,)
    _NAME = "RGB ring"

    def __init__(self, number: int = 0) -> None:
        super().__init__(number)
        self._brightness = DEFAULT_BRIGHTNESS
        self._count = 0
        self._buffer = bytearray()

    def _configure(self):
        led = self._services[0]
        count = led.num_pixels()
        if not count:
            return False  # no answer: asked again at the next call
        self._count = count
        if len(self._buffer) != 3 * count:
            self._buffer = bytearray(3 * count)
        # The brightness asked last for this ring, by another object too.
        ok = led.set(1, led._was(0x2001, bytes((self._brightness,))))
        _rings[self._device.id] = led  # a new or restarted ring: write the cap again
        _share()
        ok = ok and hasattr(led, "cap")  # the cap before the pixels: never lit without it
        shown = self._ask()  # not the image of an object that another one replaced
        if ok and shown and len(shown) == 3 * count:
            ok = led.set_pixels(shown)
        return ok

    def _send(self):
        # The image shown: goes back after a restart.
        if not self._services[0].set_pixels(self._ask(bytes(self._buffer))):
            self._configured = False  # not acknowledged: sent again at the next call

    def _ready(self):
        if not self._bind():
            return False
        _share()
        return True

    def num_pixels(self) -> int:
        return self._count if self._ready() else 0

    def fill(self, color: tuple[float, float, float] | list[float]) -> None:
        rgb = _rgb(color)
        if rgb is None:
            return
        self._lose()  # a new image: the old one is not sent first
        if self._ready():
            self._buffer = bytearray(rgb * self._count)
            self._send()

    def clear(self) -> None:
        self.fill((0, 0, 0))

    def set_pixel(self, i: float, color: tuple[float, float, float] | list[float]) -> None:
        rgb = _rgb(color)
        if rgb is None or has_nan(i) or not self._ready():
            return
        i = int(i)  # a float from a computation picks the pixel below
        if 0 <= i < self._count:
            self._buffer[3 * i : 3 * i + 3] = rgb

    def show(self) -> None:
        self._lose()
        if self._ready():
            self._send()

    def set_brightness(self, percent: float) -> None:
        if has_nan(percent):
            return
        self._brightness = _byte(percent * 255 / 100)  # 100 at most
        self._ready()
        for led in self._services:  # without the ring too: kept for its return
            if led._AGAIN:  # but nothing to a ring released, or left by the sharing
                led.set_brightness(self._brightness)


def _share():
    """Give each ring on the bus its part of the budget: one per module, whatever the objects."""
    for gone in list(_rings):
        led = _rings[gone]
        if not led._bus._there((gone, led._index), led.CLASS):  # or another kind now
            # An object that went to another ring leaves nothing behind. And the
            # cap kept for a ring unplugged is stale: not written if it comes back.
            _rings.pop(gone)._lose(True)
    share = LED_BUDGET_MA // (len(_rings) or 1)
    for led in _rings.values():
        if getattr(led, "cap", 0) != share and led.set_max_power(share):
            led.cap = share  # only once acknowledged: written again otherwise
