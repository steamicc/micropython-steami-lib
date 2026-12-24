# Haptic Output (vibration motor) of the KittenBot Jacdac kit B: `from jacdac import Haptic`.
from jacdac import Module, Service, has_nan

MAX_MS = 10_000


class VibrationMotorService(Service):
    CLASS = 0x183FC4A2

    def vibrate(self, ms: float, intensity: int) -> None:
        """Vibrate for ms milliseconds; an intensity (0 to 255) or a duration of 0 stops."""
        payload = b""
        if ms > 0 and intensity > 0:
            units = max(1, round(min(ms, MAX_MS) / 8))  # a step lasts 255 units of 8 ms at most
            while units > 0:
                payload += bytes((min(units, 255), intensity))
                units -= 255
        self.command(0x80, payload)


class Haptic(Module):
    _SERVICES = (VibrationMotorService,)
    _NAME = "Haptic"

    def vibrate(self, ms: float, percent: float = 100) -> None:
        if has_nan(ms, percent) or not self._bind():
            return
        self._services[0].vibrate(ms, round(min(100, max(0, percent)) * 255 / 100))
