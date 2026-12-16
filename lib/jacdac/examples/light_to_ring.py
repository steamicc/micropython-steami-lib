# The more light on the Light Sensor, the bluer the RGB Ring. Ctrl-C to stop.
from time import sleep_ms

from jacdac import LightSensor, RgbRing

sensor = LightSensor()
ring = RgbRing()

try:
    while True:
        # Without the sensor, light_level() is nan and fill() does nothing.
        ring.fill((0, 0, sensor.light_level() * 255 / 100))
        sleep_ms(100)
finally:
    ring.clear()
