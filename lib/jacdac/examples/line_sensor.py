# Print what the three spots of the Jacdac Line Sensor see: # bright, . dark, five times a second.
from time import sleep_ms

from jacdac import LineSensor

sensor = LineSensor()

while True:
    spots = "".join("#" if sensor.is_bright(spot) else "." for spot in (1, 2, 3))
    print(spots, sensor.read())
    sleep_ms(200)
