# Turn the servo plugged on output 1 of the Jacdac Servo module, back and forth.
# Plug in the Power module of the kit: a servo needs more current than the board gives.
from time import sleep_ms

from jacdac import Servo

servo = Servo(output=1)

for _ in range(3):
    for angle in (0, 90, 180, 90):
        print("Angle:", angle)
        servo.set_angle(angle)
        sleep_ms(1000)
