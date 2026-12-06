import time

from machine import I2C
from vl53l1x import VL53L1X

i2c = I2C("I2CINT")
distance = VL53L1X(i2c)
while True:
    print("range: %s mm " % distance.read())
    time.sleep_ms(50)
