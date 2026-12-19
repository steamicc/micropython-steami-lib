# Slider of the KittenBot Jacdac kit A: `from jacdac import Slider`.
from jacdac import NAN, Module, Service


class PotentiometerService(Service):
    CLASS = 0x1F274746

    def position(self) -> float:
        reply = self.get(0x101)  # position, u0.16 (8-bit resolution on the kit slider)
        if reply is None or len(reply) < 2:
            return NAN
        return (reply[0] | reply[1] << 8) * 100 / 65535


class Slider(Module):
    _SERVICES = (PotentiometerService,)
    _NAME = "Slider"

    @classmethod
    def choose(cls, text: str, timeout_ms: int | None = None) -> "Slider":
        """Wait for a gesture on a free module of the kind, and bind to it."""
        from jacdac_choose import choose

        return choose(cls, text, timeout_ms)

    def position(self) -> float:
        return self._services[0].position() if self._bind() else NAN
