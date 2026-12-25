# Moisture Sensor of the Forward Education Climate Action Kit: `from jacdac import MoistureSensor`.
# Written from the specification of the service: not tried on the module yet.
from jacdac import NAN, Service
from jacdac_sensor import SensorModule


class SoilMoistureService(Service):
    CLASS = 0x1D4AA3B3

    def moisture(self) -> float:
        reply = self.get(0x101)  # reading, u0.16: 0 dry, 1 wet
        if reply is None or len(reply) < 2:
            return NAN
        return (reply[0] | reply[1] << 8) * 100 / 65535


class MoistureSensor(SensorModule):
    _SERVICES = (SoilMoistureService,)
    _NAME = "Moisture sensor"

    def moisture(self) -> float:
        """Moisture of the soil in percent, from 0 (dry) to 100 (wet)."""
        return self._services[0].moisture() if self._measures() else NAN
