# Light Sensor of the KittenBot Jacdac kit A: `from jacdac import LightSensor`.
from jacdac import NAN, Module, Service


class LightLevelService(Service):
    CLASS = 0x17DC9A1C

    def light_level(self) -> float:
        reply = self.get(0x101)  # reading, u0.16
        if reply is None or len(reply) < 2:
            return NAN
        return (reply[0] | reply[1] << 8) * 100 / 65535


class LightSensor(Module):
    _SERVICES = (LightLevelService,)
    _NAME = "Light sensor"

    def light_level(self) -> float:
        return self._services[0].light_level() if self._bind() else NAN
