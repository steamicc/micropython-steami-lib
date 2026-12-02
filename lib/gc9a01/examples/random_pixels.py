"""Draw random pixels of random colours, 50 per frame, on the STeaMi V1c screen."""

import random
from time import sleep_ms

from gc9a01 import GC9A01
from machine import SPI, Pin

BLACK = 0

spi = SPI(1)
dc = Pin("DATA_COMMAND_DISPLAY")
cs = Pin("CS_DISPLAY")
rst = Pin("RST_DISPLAY")

display = GC9A01(spi, dc, cs, rst)
display.init()

try:
    while True:
        # a batch of random pixels per frame: show() sends the whole screen
        for _ in range(50):
            x = random.randint(0, 239)
            y = random.randint(0, 239)
            # The frame has 16 colours: any palette index but 0 (BLACK).
            display.pixel(x, y, random.randint(1, 15))
        display.show()
        sleep_ms(100)
except KeyboardInterrupt:
    pass
finally:
    display.fill(BLACK)
    display.show()
