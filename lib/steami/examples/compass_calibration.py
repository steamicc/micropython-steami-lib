"""Calibrate the compass and save the calibration on the board.

WARNING: this script writes to the config zone of the DAPLink chip (the
magnetometer calibration, key "cm"); the other settings of the zone are kept.

Works on every release (V1a, V1b and V1c). Press A, then turn the board slowly
in every direction for 12 seconds. calibrate(12, save=True) keeps the
calibration in the driver and writes it to the config zone: after a reset,
every Compass and Magnetometer apply it again, without a new calibration.
Nothing is written when the board was not turned enough. Then the heading is
printed twice per second.

If the sensor does not answer, begin() returns False and error() says why; the
library also prints one message with its code.
"""

import math
from time import sleep_ms

from steami import Buttons, Compass

compass = Compass()
buttons = Buttons()

if not compass.begin():
    print("No compass:", compass.error())
    raise SystemExit

print("Press A, then turn the board in every direction for 12 s.")
while buttons.wait_for_press() != "A":
    pass

print("Calibrating...")
if compass.calibrate(12, save=True):
    print("Calibration saved: it is applied again after a reset.")
else:
    print("Calibration not saved: turn the board more, or check the config zone.")

while True:
    heading = compass.heading()
    if math.isnan(heading):
        print("no heading")
    else:
        # Round, then wrap: 359.6 prints 0, never 360.
        print(round(heading) % 360, "deg", compass.direction())
    sleep_ms(500)
