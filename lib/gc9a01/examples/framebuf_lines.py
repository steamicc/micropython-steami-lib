"""Draw a star pattern of lines on the STeaMi V1c screen."""

from gc9a01 import GC9A01
from machine import SPI, Pin

# Palette indexes (gc9a01.PALETTE)
BLACK = 0
RED = 7
BLUE = 8
CYAN = 10
MAGENTA = 11

# The frame has 16 colours, not RGB565: the red to blue shift goes
# through the palette, red, then magenta, then blue.
SHIFT = (RED, MAGENTA, BLUE)

spi = SPI(1)
dc = Pin("DATA_COMMAND_DISPLAY")
cs = Pin("CS_DISPLAY")
rst = Pin("RST_DISPLAY")

display = GC9A01(spi, dc, cs, rst)
display.init()

display.fill(BLACK)
for i in range(0, 240, 20):
    # colour shifts from red to blue across the pattern
    color = SHIFT[i * len(SHIFT) // 240]
    display.line(0, i, 239, 239 - i, color)
    display.line(i, 0, 239 - i, 239, CYAN)
display.show()

print("GC9A01 lines example : displaying stars pattern")
