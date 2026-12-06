# Minimal console compass: a 3D min/max calibration, then the heading and its direction label
# (N, NE, E, ...) every 100 ms. Keep the board flat while reading the heading.
from time import sleep_ms

from lis2mdl.device import LIS2MDL
from machine import I2C

i2c = I2C("I2CINT")
mag = LIS2MDL(i2c)

print("Calibrate the magnetometer by moving it in a figure-eight pattern.")
try:
    mag.calibrate_minmax_3d()
except OSError:
    print("Read error: calibration not changed.")
else:
    if mag.unturned_axis():
        print("An axis was not turned enough: reset the board and try again.")
    else:
        print("Calibration complete.")

while True:
    angle = mag.heading_flat_only()

    direction = mag.direction_label(angle)
    print("Heading: {:.1f} deg - {}".format(angle, direction))
    sleep_ms(100)
