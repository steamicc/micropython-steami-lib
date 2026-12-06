# Print the strength of the magnetic field, |B| in uT, every 100 ms. Bring a magnet close to
# the board to watch it rise. The Earth's field alone gives about 25 to 65 uT.
#
# magnitude_ut() works on the raw field, without the min/max calibration: there is no
# calibration step to do first.
from time import sleep_ms

from lis2mdl.device import LIS2MDL
from machine import I2C

i2c = I2C("I2CINT")
mag = LIS2MDL(i2c)

while True:
    field_strength = mag.magnitude_ut()
    print("Magnetic field: {:.2f} uT".format(field_strength))
    sleep_ms(100)
