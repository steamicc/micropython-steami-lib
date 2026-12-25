# Env Sensor of the KittenBot Jacdac kit B: `from jacdac import EnvSensor`.
from struct import unpack

from jacdac import NAN, Service
from jacdac_sensor import SensorModule


class TemperatureService(Service):
    CLASS = 0x1421BAC7

    def temperature(self) -> float:
        reply = self.get(0x101)  # temperature, i22.10 degrees Celsius
        if reply is None or len(reply) < 4:
            return NAN
        return unpack("<i", reply)[0] / 1024


class HumidityService(Service):
    CLASS = 0x16C810B8

    def humidity(self) -> float:
        reply = self.get(0x101)  # relative humidity, u22.10 percent
        if reply is None or len(reply) < 4:
            return NAN
        return unpack("<I", reply)[0] / 1024


class EnvSensor(SensorModule):
    _SERVICES = (TemperatureService, HumidityService)
    _NAME = "Env sensor"

    def temperature(self) -> float:
        return self._services[0].temperature() if self._measures() else NAN

    def humidity(self) -> float:
        return self._services[1].humidity() if self._measures(1) else NAN
