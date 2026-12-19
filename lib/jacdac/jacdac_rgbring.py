# RGB Ring of the Jacdac kit: `from jacdac import RgbRing`.
# fill() and clear() light the ring at once; set_pixel() changes a buffer
# that show() sends. The LED current cap is shared between the bound rings.
from jacdac import Module, Service, get_bus, has_nan

DEFAULT_BRIGHTNESS = 26  # u0.8, about 10 %: the LEDs are blinding at close range
LED_BUDGET_MA = 60  # for all the rings together: the connector gives 100 mA

_rings = []  # RgbRing objects bound to a ring


def _byte(value):
    return min(255, max(0, round(value)))


def _rgb(color):
    """The 3 bytes of a (red, green, blue) colour, or None if it is not one."""
    if not isinstance(color, (tuple, list)) or len(color) != 3 or has_nan(color):
        return None
    return bytes(_byte(v) for v in color)


class LedService(Service):
    CLASS = 0x1609D4F0

    def set_pixels(self, data: bytes | bytearray) -> bool:
        return self.set(0x02, data)

    def set_brightness(self, value: int) -> bool:
        return self.set(0x01, bytes((value,)))

    def set_max_power(self, milliamps: int) -> bool:
        return self.set(0x07, bytes((milliamps & 0xFF, milliamps >> 8)))

    def num_pixels(self) -> int:
        reply = self.get(0x182)
        return reply[0] | reply[1] << 8 if reply and len(reply) >= 2 else 0


class RgbRing(Module):
    _SERVICES = (LedService,)
    _NAME = "RGB ring"

    def __init__(self, number: int = 0) -> None:
        super().__init__(number)
        self._brightness = DEFAULT_BRIGHTNESS
        self._count = 0
        self._buffer = bytearray()
        self._share = None  # max_power last written

    def _configure(self):
        led = self._services[0]
        count = led.num_pixels()
        if not count:
            return False  # no answer: asked again at the next call
        self._count = count
        if len(self._buffer) != 3 * count:
            self._buffer = bytearray(3 * count)
        ok = led.set_brightness(self._brightness)
        self._share = None  # a new or restarted ring: write the cap again
        if self not in _rings:
            _rings.append(self)
        for ring in _live():
            ring._apply_share()
        return ok and self._share is not None

    def _unbound(self):
        if self in _rings:
            _rings.remove(self)

    def _apply_share(self):
        share = LED_BUDGET_MA // max(1, len(_live()))
        if share != self._share and self._services[0].set_max_power(share):
            self._share = share  # only once acknowledged: written again otherwise

    def _ready(self):
        if not self._bind():
            return False
        self._apply_share()
        return True

    def num_pixels(self) -> int:
        return self._count if self._ready() else 0

    def fill(self, color: tuple[float, float, float] | list[float]) -> None:
        rgb = _rgb(color)
        if rgb is None or not self._ready():
            return
        self._buffer = bytearray(rgb * self._count)
        self._services[0].set_pixels(self._buffer)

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
        if self._ready():
            self._services[0].set_pixels(self._buffer)

    def set_brightness(self, percent: float) -> None:
        if has_nan(percent):
            return
        self._brightness = _byte(min(100, max(0, percent)) * 255 / 100)
        if self._ready():
            self._services[0].set_brightness(self._brightness)


def _live():
    """The bound rings whose module is still on the bus."""
    on_bus = {d.id for d in get_bus().devices()}
    return [r for r in _rings if r._device is not None and r._device.id in on_bus]
