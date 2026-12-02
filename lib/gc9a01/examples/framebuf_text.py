"""Draw centred words in different colours on the STeaMi V1c screen."""

from gc9a01 import GC9A01
from machine import SPI, Pin

# Palette indexes (gc9a01.PALETTE)
BLACK = 0
WHITE = 5
GREEN = 6
YELLOW = 9
CYAN = 10
MAGENTA = 11

spi = SPI(1)
dc = Pin("DATA_COMMAND_DISPLAY")
cs = Pin("CS_DISPLAY")
rst = Pin("RST_DISPLAY")

display = GC9A01(spi, dc, cs, rst)
display.init()


def centered_text(s, y, color):
    # Characters of the framebuf font are 8x8 pixels.
    display.text(s, 120 - len(s) * 4, y, color)


display.fill(BLACK)
centered_text("GC9A01", 70, WHITE)
centered_text("MicroPython", 90, CYAN)
centered_text("STeaMi", 110, YELLOW)
centered_text("TFT 240x240", 130, GREEN)
centered_text("RGB565", 150, MAGENTA)
display.show()

print("GC9A01 text example : displaying text in different colours")
