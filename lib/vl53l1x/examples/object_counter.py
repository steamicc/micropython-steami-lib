"""Count the objects passing in front of the sensor, like a break-beam counter.

Keep the field of view clear during the first second: the example measures
the background distance, then counts each passage that comes clearly closer.

During the calibration, distance_mm() raises OSError when no measurement is
ready in time (Arduino distanceMm() returns 0): that reading is skipped.

The VL53L1X sits on the internal I2C bus of every STeaMi release.
Port of the Arduino ObjectCounter example.
"""

from time import sleep_ms

from machine import I2C
from vl53l1x import VL53L1X

CALIBRATION_SAMPLES = 20
ENTER_MARGIN_MM = 50  # an object is this much closer than the background
LEAVE_MARGIN_MM = 30  # smaller margin to leave: avoids double counts


def measure_background(sensor):
    """Average of the valid readings (0 means "no measurement")."""
    total = 0
    valid = 0
    for _ in range(CALIBRATION_SAMPLES):
        try:
            distance = sensor.distance_mm()
        except OSError:
            distance = 0
        if distance > 0:
            total += distance
            valid += 1
        sleep_ms(50)
    return total // valid if valid > 0 else 0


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
background_mm = measure_background(sensor)
if background_mm <= ENTER_MARGIN_MM:
    print("Background too close or not measured: clear the field of view and reset.")
    raise SystemExit

print("Background: {} mm. Counting objects...".format(background_mm))

counter = 0
object_present = False

while True:
    if not sensor.data_ready():
        sleep_ms(20)
        continue

    distance = sensor.distance_mm()
    if distance == 0:
        continue

    if not object_present and distance < background_mm - ENTER_MARGIN_MM:
        object_present = True
        counter += 1
        print("Object detected! Count: {}".format(counter))
    elif object_present and distance > background_mm - LEAVE_MARGIN_MM:
        object_present = False

    sleep_ms(20)
