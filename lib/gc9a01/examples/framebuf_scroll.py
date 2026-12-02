"""Scroll lines of text up without end on the STeaMi V1c screen."""

from gc9a01 import GC9A01
from machine import SPI, Pin

# Palette indexes (gc9a01.PALETTE)
BLACK = 0
WHITE = 5
GREEN = 6
YELLOW = 9
CYAN = 10
MAGENTA = 11

LINES = ("STeaMi", "GC9A01", "240x240", "RGB565", "scroll()")
COLORS = (WHITE, CYAN, YELLOW, GREEN, MAGENTA)
LINE_HEIGHT = 12
STEP = 3

spi = SPI(1)
dc = Pin("DATA_COMMAND_DISPLAY")
cs = Pin("CS_DISPLAY")
rst = Pin("RST_DISPLAY")

display = GC9A01(spi, dc, cs, rst)
display.init()

print("GC9A01 scroll example : text scrolling up with scroll()")

next_line = 0
scrolled = 0
try:
    while True:
        # Move the whole frame up, then write the next line in the freed
        # rows at the bottom of the visible circle.
        display.scroll(0, -STEP)
        scrolled += STEP

        if scrolled >= LINE_HEIGHT:
            scrolled = 0
            s = LINES[next_line]
            # Characters of the framebuf font are 8x8 pixels.
            display.text(s, 120 - len(s) * 4, 200, COLORS[next_line])
            next_line = (next_line + 1) % len(LINES)

        display.show()
except KeyboardInterrupt:
    pass
finally:
    display.fill(BLACK)
    display.show()
