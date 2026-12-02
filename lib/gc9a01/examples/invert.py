"""Switch the colour inversion on and off every second on the STeaMi V1c screen."""

from time import sleep_ms

from gc9a01 import GC9A01
from machine import SPI, Pin

# Palette indexes (gc9a01.PALETTE)
BLACK = 0
WHITE = 5
GREEN = 6
RED = 7
BLUE = 8

spi = SPI(1)
dc = Pin("DATA_COMMAND_DISPLAY")
cs = Pin("CS_DISPLAY")
rst = Pin("RST_DISPLAY")

display = GC9A01(spi, dc, cs, rst)
display.init()

display.fill(BLACK)
display.fill_rect(80, 80, 40, 40, RED)
display.fill_rect(120, 80, 40, 40, GREEN)
display.fill_rect(80, 120, 40, 40, BLUE)
display.fill_rect(120, 120, 40, 40, WHITE)
display.show()

try:
    while True:
        display.invert(False)
        print("Invert false")
        sleep_ms(1000)

        display.invert(True)
        print("Invert true")
        sleep_ms(1000)
except KeyboardInterrupt:
    pass
finally:
    display.invert(False)
    display.fill(BLACK)
    display.show()
