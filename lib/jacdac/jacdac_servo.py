# Servo of the KittenBot Jacdac kit B: `from jacdac import Servo`.
# The module drives two servos, one Jacdac service each: one object per output.
from struct import pack

from jacdac import Module, Service, _say, has_nan

OUTPUTS = 2


class ServoService(Service):
    CLASS = 0x12FC9103

    def set_angle(self, degrees: float) -> bool:
        degrees = min(360, max(-360, degrees))  # the module applies its own limits
        return self.set(0x02, pack("<i", int(degrees * 65536)))

    def set_enabled(self, enabled: bool) -> bool:
        return self.set(0x01, b"\x01" if enabled else b"\x00")


class Servo(Module):
    _SERVICES = (ServoService,)
    _NAME = "Servo"
    _HUNGRY = True
    _enabled = False

    def __init__(self, number: int = 0, output: int = 1) -> None:
        if not 1 <= output <= OUTPUTS:
            raise ValueError("output must be 1 or 2")
        super().__init__(number)
        self._output = output

    def _configure(self):
        self._enabled = False  # a servo module starts with its outputs off
        services = self._device.services
        found = [i + 1 for i in range(len(services)) if services[i] == ServoService.CLASS]
        if self._output > len(found):
            self._services = []
            _say(self._NAME, "no output {} on this module".format(self._output), "J06")
        else:
            self._services[0]._index = found[self._output - 1]

    def set_angle(self, degrees: float) -> None:
        if has_nan(degrees) or not self._bind() or not self._services:
            return
        servo = self._services[0]
        servo.set_angle(degrees)
        if not self._enabled:  # after the angle: the arm goes straight to it
            self._enabled = servo.set_enabled(True)
