# Solar Sensor of the Forward Education Climate Action Kit: `from jacdac import SolarSensor`.
# Written from the specification of the service: not tried on the module yet.
from jacdac import NAN
from jacdac_lightsensor import LightLevelService
from jacdac_sensor import SensorModule


class SolarSensor(SensorModule):
    _SERVICES = (LightLevelService,)
    _NAME = "Solar sensor"

    def light_level(self) -> float:
        """Light level in percent, from 0 (dark) to 100 (bright)."""
        return self._services[0].light_level() if self._measures() else NAN
