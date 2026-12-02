"""Draw a white pixel at the centre and four coloured ones on the STeaMi V1c screen."""

from gc9a01 import GC9A01
from machine import SPI, Pin

# Palette indexes (gc9a01.PALETTE)
BLACK = 0
WHITE = 5
GREEN = 6
RED = 7
BLUE = 8
YELLOW = 9

spi = SPI(1)
dc = Pin("DATA_COMMAND_DISPLAY")
cs = Pin("CS_DISPLAY")
rst = Pin("RST_DISPLAY")

display = GC9A01(spi, dc, cs, rst)
display.init()

# The screen is round: points stay inside the 240-pixel circle.
display.fill(BLACK)
display.pixel(120, 120, WHITE)
display.pixel(60, 60, RED)
display.pixel(180, 60, GREEN)
display.pixel(60, 180, BLUE)
display.pixel(180, 180, YELLOW)
display.show()

print("GC9A01 pixels example : displaying center and four coloured pixels")
