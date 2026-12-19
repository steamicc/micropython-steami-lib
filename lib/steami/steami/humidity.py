from math import isnan, log

from steami.const import Function
from steami.handle import NAN, Handle

# Magnus coefficients (Alduchov & Eskridge, 1996), as bme280.dew_point_from().
_MAGNUS_A = 17.625
_MAGNUS_B = 243.04


def _dew_point(temperature_c, humidity_pct):
    # The computation of BME280.dew_point_from(), without loading its driver.
    rh = max(humidity_pct, 0.01)
    sum_b_t = _MAGNUS_B + temperature_c
    if sum_b_t == 0:
        return NAN
    gamma = log(rh / 100.0) + _MAGNUS_A * temperature_c / sum_b_t
    a_minus_gamma = _MAGNUS_A - gamma
    if a_minus_gamma == 0:
        return float("inf")
    return _MAGNUS_B * gamma / a_minus_gamma


class Humidity(Handle):
    """Relative humidity in %: WSEN-HIDS on V1a/V1b, BME280 on V1c.

    Creating it touches no hardware.
    """

    _NOUN = "humidity sensor"

    def __init__(self) -> None:
        super().__init__(Function.HUMIDITY)
        self._temperature = None

    def read(self) -> float:
        """Relative humidity in %; nan when unavailable. Calls begin() on first use."""
        return self._read(NAN, "humidity")

    def dew_point(self) -> float:
        """Dew point in degrees Celsius, from read() and the board temperature.

        nan when either is unavailable. Magnus formula, as
        bme280.dew_point_from(), on every release. The temperature is the one
        of Temperature (its calibration included); a missing temperature
        sensor is reported under the Temperature name.
        """
        humidity = self.read()
        if isnan(humidity):
            return NAN
        if self._temperature is None:
            from steami.temperature import Temperature

            self._temperature = Temperature()
        temperature = self._temperature.read()
        if isnan(temperature):
            return NAN
        return _dew_point(temperature, humidity)
