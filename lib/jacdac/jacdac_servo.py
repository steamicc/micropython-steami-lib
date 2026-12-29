# Servo of the KittenBot Jacdac kit B: `from jacdac import Servo`.
# The module drives two servos, the Breakout Board of the Climate Action Kit three: one Jacdac
# service and one object per output.
# A module that restarts lets its arms go: the angle goes back, on that module only.
from struct import pack

from jacdac import Module, Service, _say, get_bus, has_nan

OUTPUTS = 3


class ServoService(Service):
    CLASS = 0x12FC9103
    _AGAIN = (None, 0x2002, 0x2001)  # the angle, then the power: never without it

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
            raise ValueError("output must be 1, 2 or 3")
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
            servo = self._services[0]
            servo._index = found[self._output - 1]
            angle = self._ask()  # not the angle of an object that another one replaced
            if angle:
                if angle[0] != self._device.id:
                    self._asked = None  # another module: its arm is not moved unasked
                else:  # the angle first, and no power on an angle that did not arrive
                    self._enabled = servo.set_angle(angle[1]) and servo.set_enabled(True)
                    return self._enabled

    def set_angle(self, degrees: float) -> None:
        if has_nan(degrees):
            return
        self._lose()  # a new angle: the old one is not set first
        if not self._bind() or not self._services:
            # Without the module: the angle another object asked last for this output
            # is dropped too. The module the number holds tells which output it is.
            bus = get_bus()
            last = bus._last
            held = bus._holders.get((type(self), self._number))
            for key in last:
                other = last[key]
                if key[0] == held and getattr(other, "_output", 0) == self._output:
                    for service in other._services:
                        if service._device.id == held:  # not once it went to another module
                            service._lose()
                    last[key] = self  # and the other object forgets its own
            return
        servo = self._services[0]
        self._ask((self._device.id, degrees))  # set again after a restart, there only
        if not servo.set_angle(degrees):
            self._configured = False  # not acknowledged: set again at the next call
        elif not self._enabled:  # after the angle: the arm goes straight to it
            self._enabled = servo.set_enabled(True)
