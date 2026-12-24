# Run a blue dot along the LED strip of the Jacdac RGB Strip module, then clear it.
# Set LENGTH to the number of LEDs of the strip.
from time import sleep_ms

from jacdac import RgbStrip

LENGTH = 10
strip = RgbStrip(length=LENGTH)

try:
    for i in range(LENGTH):
        strip.set_pixel(i, (0, 0, 255))
        strip.set_pixel(i - 1, (0, 0, 0))
        strip.show()
        sleep_ms(100)
finally:
    strip.clear()
