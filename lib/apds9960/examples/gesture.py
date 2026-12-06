from time import sleep

from apds9960 import uAPDS9960 as APDS9960
from apds9960.const import (
    APDS9960_DIR_DOWN,
    APDS9960_DIR_FAR,
    APDS9960_DIR_LEFT,
    APDS9960_DIR_NEAR,
    APDS9960_DIR_NONE,
    APDS9960_DIR_RIGHT,
    APDS9960_DIR_UP,
)
from machine import I2C

i2c = I2C("I2CINT")

apds = APDS9960(i2c)

dirs = {
    APDS9960_DIR_NONE: "none",
    APDS9960_DIR_LEFT: "left",
    APDS9960_DIR_RIGHT: "right",
    APDS9960_DIR_UP: "up",
    APDS9960_DIR_DOWN: "down",
    APDS9960_DIR_NEAR: "near",
    APDS9960_DIR_FAR: "far",
}

apds.set_proximity_int_low_threshold(50)

print("Gesture Test")
print("============")
apds.enable_gesture_sensor()

while True:
    sleep(0.5)
    if apds.is_gesture_available():
        motion = apds.gesture()
        print("Gesture={}".format(dirs.get(motion, "unknown")))
