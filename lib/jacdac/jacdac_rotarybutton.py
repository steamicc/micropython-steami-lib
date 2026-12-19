# Rotary Button of the KittenBot Jacdac kit A: `from jacdac import RotaryButton`.
# A knob counted in clicks (20 per turn, up clockwise) with a push button.
from jacdac import NAN, Module, Service
from jacdac_keycapbutton import ButtonService, _Presses


class RotaryEncoderService(Service):
    CLASS = 0x10FA29C9

    def position(self) -> float:
        reply = self.get(0x101)  # position, i32 clicks
        if reply is None or len(reply) < 4:
            return NAN
        value = reply[0] | reply[1] << 8 | reply[2] << 16 | reply[3] << 24
        return value - (1 << 32) if value & 0x80000000 else value


class RotaryButton(_Presses, Module):
    _SERVICES = (RotaryEncoderService, ButtonService)
    _BUTTON = 1
    _NAME = "Rotary button"

    def position(self) -> float:
        return self._services[0].position() if self._bind() else NAN
