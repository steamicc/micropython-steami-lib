"""Print the battery charge, capacity, voltage, current and health once per second.

Works on every release (V1a, V1b and V1c): the BQ27441 gauge. The capacity is
the remaining one over the one at full charge, in mAh. The current is positive
while the battery charges. The health is the capacity left compared with a new
battery, in %; the temperature is measured by the gauge. While the battery
discharges, minutes_left() estimates the time until it is empty, at the
present current. Without a battery, the gauge does not answer.

If the gauge does not answer, begin() returns False and error() says why; the
library also prints one message with its code.
"""

from time import sleep

from steami import Battery

battery = Battery()

if battery.begin():
    print("Battery gauge:", battery.chip())
else:
    print("No battery gauge:", battery.error())

while True:
    if battery.is_available():
        print(
            "{} %, {}/{} mAh, {:.2f} V, {} mA{}".format(
                battery.percent(),
                battery.capacity(),
                battery.full_capacity(),
                battery.voltage(),
                battery.current(),
                " (charging)" if battery.is_charging() else "",
            )
        )
        minutes = battery.minutes_left()
        print(
            "  health {} %, {:.1f} C, {}".format(
                battery.health(),
                battery.temperature(),
                "{} h {:02d} min left".format(minutes // 60, minutes % 60)
                if minutes >= 0
                else "not discharging",
            )
        )
    sleep(1)
