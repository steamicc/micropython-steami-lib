# Print the forces on the Jacdac Accelerometer, and the gestures made with it.
from time import sleep_ms

from jacdac import Accelerometer

sensor = Accelerometer()

while True:
    x, y, z = sensor.read()
    print("x:", x, "y:", y, "z:", z, "g")
    for gesture in sensor.GESTURES:
        if sensor.was_gesture(gesture):
            print("Gesture:", gesture)
    sleep_ms(500)
