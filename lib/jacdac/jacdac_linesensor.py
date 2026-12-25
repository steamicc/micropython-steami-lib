# Line Sensor of the Forward Education Climate Action Kit: `from jacdac import LineSensor`.
# Three spots that tell a bright surface from a dark one, one Jacdac service each.
# Written from the specification of the service: not tried on the module yet.
from jacdac import NAN, Service
from jacdac_sensor import SensorModule

SPOTS = 3
BRIGHT = 50  # percent from which a spot counts as bright


class ReflectedLightService(Service):
    CLASS = 0x126C4CB2

    def brightness(self) -> float:
        reply = self.get(0x101)  # reading, u0.16: 0 dark, 1 bright
        if reply is None or len(reply) < 2:
            return NAN
        return (reply[0] | reply[1] << 8) * 100 / 65535


class LineSensor(SensorModule):
    _SERVICES = (ReflectedLightService,) * SPOTS
    _NAME = "Line sensor"

    def _configure(self):
        # Three services of one class: each object was given the index of the first.
        services = self._device.services
        found = [i + 1 for i in range(len(services)) if services[i] == ReflectedLightService.CLASS]
        self._services = self._services[: len(found)]
        for service, index in zip(self._services, found):
            service._index = index
        return super()._configure()

    def _spot(self, i):
        # Once bound: each call of _bind() may wait for a sensor that is not ready.
        if i >= len(self._services) or i >= self._awake:
            return NAN
        return self._services[i].brightness()

    def read(self) -> tuple[float, float, float]:
        """Light sent back to each spot in percent, in the order of the module: 0 dark, 100 bright."""
        if not self._bind():
            return (NAN, NAN, NAN)
        return (self._spot(0), self._spot(1), self._spot(2))

    def is_bright(self, spot: int) -> bool:
        """True if the surface under this spot (1, 2 or 3) sends back 50 % of the light or more."""
        if spot not in (1, 2, 3):
            raise ValueError("spot must be 1, 2 or 3")
        return self._bind() and self._spot(spot - 1) >= BRIGHT
