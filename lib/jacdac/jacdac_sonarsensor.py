# Sonar Sensor of the Forward Education Climate Action Kit: `from jacdac import SonarSensor`.
# The distance jumps from one reading to the next: keep the middle of several.
from jacdac_sensor import SensorModule
from jacdac_ultrasonicsensor import DistanceService


class SonarSensor(SensorModule):
    _SERVICES = (DistanceService,)
    _NAME = "Sonar sensor"

    def distance(self) -> float:
        """Distance in centimetres (the MakeCode extension of the kit gives metres)."""
        return self._reading("distance")
