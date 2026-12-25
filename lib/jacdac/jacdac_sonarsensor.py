# Sonar Sensor of the Forward Education Climate Action Kit: `from jacdac import SonarSensor`.
# Written from the specification of the service: not tried on the module yet.
from jacdac import NAN
from jacdac_sensor import SensorModule
from jacdac_ultrasonicsensor import DistanceService


class SonarSensor(SensorModule):
    _SERVICES = (DistanceService,)
    _NAME = "Sonar sensor"

    def distance(self) -> float:
        """Distance in centimetres (the MakeCode extension of the kit gives metres)."""
        return self._services[0].distance() if self._measures() else NAN
