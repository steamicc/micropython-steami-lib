"""Draw five nested coloured squares on the STeaMi V1c screen."""

from gc9a01 import GC9A01
from machine import SPI, Pin

# Palette indexes (gc9a01.PALETTE)
BLACK = 0
GREEN = 6
RED = 7
BLUE = 8
YELLOW = 9
ORANGE = 12

spi = SPI(1)
dc = Pin("DATA_COMMAND_DISPLAY")
cs = Pin("CS_DISPLAY")
rst = Pin("RST_DISPLAY")

display = GC9A01(spi, dc, cs, rst)
display.init()

# The largest square fully visible on the round screen is 168x168,
# from (36, 36) to (203, 203).
display.fill(BLACK)
display.fill_rect(36, 36, 168, 168, BLUE)
display.fill_rect(54, 54, 132, 132, GREEN)
display.fill_rect(72, 72, 96, 96, YELLOW)
display.fill_rect(90, 90, 60, 60, ORANGE)
display.fill_rect(108, 108, 24, 24, RED)
display.show()

print("GC9A01 rects example : displaying nested coloured squares")
