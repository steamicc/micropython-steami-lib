"""Beep faster as an object gets closer, like a car parking sensor.

Each beep is a short timed tone(): it stops by itself without blocking, so
the sensor keeps being read between two beeps.

The VL53L1X sits on the internal I2C bus of every STeaMi release.
Port of the Arduino ParkingSensor example.
"""

from time import sleep_ms, ticks_add, ticks_diff, ticks_ms

from machine import I2C
from steami import no_tone, tone
from vl53l1x import VL53L1X

MIN_DISTANCE_MM = 10
MAX_DISTANCE_MM = 200
MIN_BEEP_DELAY_MS = 10
MAX_BEEP_DELAY_MS = 700
BEEP_DURATION_MS = 20
BEEP_TONE_HZ = 1600


def beep_delay_ms(distance):
    """Pause between two beeps: the closer the object, the shorter the pause."""
    distance = max(MIN_DISTANCE_MM, min(MAX_DISTANCE_MM, distance))
    return (distance - MIN_DISTANCE_MM) * (MAX_BEEP_DELAY_MS - MIN_BEEP_DELAY_MS) // (
        MAX_DISTANCE_MM - MIN_DISTANCE_MM
    ) + MIN_BEEP_DELAY_MS


no_tone()

# The board's internal I2C bus
i2c = I2C("I2CINT")

try:
    sensor = VL53L1X(i2c)
except OSError:
    sensor = None

if sensor is None:
    print("VL53L1X not detected. Check the internal I2C bus.")
    raise SystemExit

sensor.start_ranging()
print("VL53L1X parking sensor example")

# As if the last beep was long ago: the first beep comes at once.
last_beep_ms = ticks_add(ticks_ms(), -MAX_BEEP_DELAY_MS)

try:
    while True:
        if not sensor.data_ready():
            sleep_ms(20)
            continue

        distance = sensor.distance_mm()
        print("Distance: {} mm".format(distance))

        # Nothing in range: stay silent.
        if distance == 0 or distance > MAX_DISTANCE_MM:
            no_tone()
            sleep_ms(50)
            continue

        if ticks_diff(ticks_ms(), last_beep_ms) >= beep_delay_ms(distance):
            tone(BEEP_TONE_HZ, BEEP_DURATION_MS)
            last_beep_ms = ticks_ms()

except KeyboardInterrupt:
    pass

finally:
    no_tone()
