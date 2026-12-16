# The Jacdac Slider sets the blue of the RGB Ring; the ring goes off without the slider.
from time import sleep_ms

from jacdac import RgbRing, Slider

ring = RgbRing()
slider = Slider()

while True:
    if slider.is_connected():
        ring.fill((0, 0, slider.position() * 255 / 100))
    else:
        ring.clear()
    sleep_ms(50)
