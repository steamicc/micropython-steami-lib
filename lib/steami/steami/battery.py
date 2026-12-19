from steami.const import Function
from steami.handle import NAN, Handle


def _minutes_left(driver):
    current = driver.current_average()
    if current >= 0:
        return -1
    return driver.capacity_remaining() * 60 // -current


class Battery(Handle):
    """Battery gauge: BQ27441, on every release. It answers only with a battery plugged in.

    Creating it touches no hardware.
    """

    _NOUN = "battery gauge"
    _HINT = "Plug in a battery, then reset the board."
    _FALLBACK = "percent() will return 0."

    def __init__(self) -> None:
        super().__init__(Function.BATTERY)

    def percent(self) -> int:
        """Remaining charge in percent; 0 when unavailable. Calls begin() on first use."""
        return self._read(0, "state_of_charge")

    def capacity(self) -> int:
        """Remaining capacity in mAh; 0 when unavailable."""
        return self._read(0, "capacity_remaining")

    def full_capacity(self) -> int:
        """Capacity at full charge in mAh; 0 when unavailable."""
        return self._read(0, "capacity_full")

    def voltage(self) -> float:
        """Battery voltage in volts; nan when unavailable."""
        mv = self._read(0, "voltage_mv")
        return mv / 1000.0 if mv > 0 else NAN

    def current(self) -> int:
        """Average current in mA, negative when discharging; 0 when unavailable."""
        return self._read(0, "current_average")

    def is_charging(self) -> bool:
        """True when current() is positive."""
        return self.current() > 0

    def health(self) -> int:
        """State of health in percent, the capacity left compared with a new battery.

        0 when unavailable.
        """
        return self._read(0, "state_of_health")

    def temperature(self) -> float:
        """Battery temperature in degrees Celsius, measured by the gauge; nan when unavailable."""
        return self._read(NAN, "temperature")

    def minutes_left(self) -> int:
        """Minutes until empty at the present average current; -1 when not discharging.

        capacity() / |current()| x 60, while the current is negative. -1 also
        when unavailable.
        """
        return self._read(-1, _minutes_left)
