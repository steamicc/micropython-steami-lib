# Light the Jacdac RGB Ring red, green, then blue, one second each, then switch it off.
from time import sleep_ms

from jacdac import RgbRing

ring = RgbRing()
print("Pixels:", ring.num_pixels())

try:
    for color in ((255, 0, 0), (0, 255, 0), (0, 0, 255)):
        ring.fill(color)
        sleep_ms(1000)
    for i in range(ring.num_pixels()):  # one pixel after the other
        ring.set_pixel(i, (255, 255, 0))
        ring.show()
        sleep_ms(100)
finally:
    ring.clear()
