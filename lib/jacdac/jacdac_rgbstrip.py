# RGB Strip of the KittenBot Jacdac kit B: `from jacdac import RgbStrip`.
# The methods of RgbRing, on a strip driven by small light programs. The LED
# current cap is shared with the rings.
from jacdac import Service
from jacdac_rgbring import RgbRing

MAX_PIXELS = 75  # a whole strip in one frame: a second one could overwrite the first


class LedStripService(Service):
    CLASS = 0x126F00E0
    _AGAIN = (0x2081, 0x2001, 0x2007, None, 0x81)  # length, brightness, cap; then the image

    def set_pixels(self, data: bytes | bytearray) -> bool:
        # setall with one colour per pixel, then show without a wait. A command (kind 0)
        # acknowledged as a set is: a lost frame is sent again, a strip does not stay lit.
        program = b"\xd0\xc0" + bytes((len(data) // 3,)) + data + b"\xd5\x00"
        return self.set(0x81, program, 0)

    def set_brightness(self, value: int) -> bool:
        return self.set(0x01, bytes((value,)))

    def set_max_power(self, milliamps: int) -> bool:
        return self.set(0x07, bytes((milliamps & 0xFF, milliamps >> 8)))

    def set_num_pixels(self, count: int) -> bool:
        return self.set(0x81, bytes((count & 0xFF, count >> 8)))

    def length(self) -> int:
        """The length the module holds, 0 without an answer."""
        reply = self.get(0x81)
        return reply[0] | reply[1] << 8 if reply and len(reply) >= 2 else 0

    def num_pixels(self) -> int:
        return min(MAX_PIXELS, self.length())


class RgbStrip(RgbRing):
    _SERVICES = (LedStripService,)
    _NAME = "RGB strip"
    _HUNGRY = True

    def __init__(self, number: int = 0, length: int | None = None) -> None:
        super().__init__(number)
        self._length = None if length is None else min(MAX_PIXELS, max(1, length))

    def _configure(self):
        strip = self._services[0]
        wrong = self._length is not None and strip.length() not in (0, self._length)
        if wrong and not strip.set_num_pixels(self._length):
            return False  # not acknowledged: written again at the next call
        return super()._configure()
