"""Read the CO2 concentration, the temperature and the humidity every 5 seconds.

Plug the SCD40 or SCD41 module into the Qwiic port.
"""

from time import sleep

from machine import I2C
from scd4x import SCD4X

i2c = I2C("I2CEXT")
sensor = SCD4X(i2c)

sensor.set_continuous()
print("Waiting for the first measurement (5 s)...")

while True:
    co2, temperature, humidity = sensor.read()
    print("CO2: {} ppm  T: {:.1f} C  H: {:.1f} %RH".format(co2, temperature, humidity))
    sleep(5)
