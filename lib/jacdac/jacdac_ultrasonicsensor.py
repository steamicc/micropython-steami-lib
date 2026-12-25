# Ultrasonic Sensor of the KittenBot Jacdac kit B: `from jacdac import UltrasonicSensor`.
from struct import unpack

from jacdac import NAN, Service
from jacdac_sensor import SensorModule


class DistanceService(Service):
    CLASS = 0x141A6B8A

    def distance(self) -> float:
        reply = self.get(0x101)  # distance, u16.16 metres
        if reply is None or len(reply) < 4:
            return NAN
        return unpack("<I", reply)[0] * 100 / 65536


class UltrasonicSensor(SensorModule):
    _SERVICES = (DistanceService,)
    _NAME = "Ultrasonic sensor"

    def distance(self) -> float:
        return self._services[0].distance() if self._measures() else NAN
